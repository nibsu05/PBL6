"""Serve hourly replay and recorded forecasts, with observations for members."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

from demo.station_map_live import read_optional, timestamp


REPLAY = (Path(__file__).resolve().parents[1] / "data/operational/station_nowcast_2026_11_24"
          / "station_nowcast_replay_private.json")
HOURLY = REPLAY.parents[1] / "station_map_web/hourly"
M5_RELEASE = REPLAY.parents[1] / "m5_vrain_2026_12_19"
ISSUE_DELAY = timedelta(minutes=15)
HOURLY_RUN_DELAY = timedelta(minutes=5)
HOUR = timedelta(hours=1)


def m5_station_ids(release=M5_RELEASE):
    """Read the fixed station list from the enabled, evaluated bundle."""
    enabled = read_optional(release / "enabled.json")
    if not enabled:
        return set()
    try:
        raw = (release / "bundle/manifest.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != enabled.get("bundle"):
            return set()
        bundle = json.loads(raw)
        stations = [sid for group in bundle["groups"].values() for sid in group["stations"]]
        if bundle["name"] == "M5-Vrain" and len(stations) == len(set(stations)) == 56:
            return set(stations)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return set()


def hourly_display(state):
    return (read_optional(state / "display.json") or {}).get("enabled") is True


def hourly_index(folder, now):
    index = read_optional(folder / "issuance.json")
    if not index or index.get("schema_version") != 1 or index.get("status") != "recorded":
        return None
    try:
        origin = timestamp(index["issue_utc"])
        recorded = timestamp(index["recorded_utc"])
        received = timestamp(index["received_utc"])
        expected, available = index["stations_expected"], index["stations"]
        if type(expected) is not int or type(available) is not int or not 0 < available <= expected:
            return None
        if not origin <= received <= recorded <= now or recorded >= origin + ISSUE_DELAY:
            return None
        if (origin.minute or origin.second or origin.microsecond
                or timestamp(index["truth_due_utc"]) != origin + timedelta(hours=6)
                or folder.name != origin.strftime("%Y%m%dT%H%M%SZ")):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return index


def hourly_truth(folder, index, now):
    data = read_optional(folder / "verification_private.json")
    if data and data.get("forecast_sha256") == index.get("forecast_sha256"):
        try:
            if (data["issue_utc"] == index["issue_utc"]
                    and timestamp(index["truth_due_utc"]) <= timestamp(data["verified_utc"]) <= now
                    and type(data.get("observed_cells")) is int
                    and isinstance(data["by_station"], dict)):
                return data
        except (KeyError, TypeError, ValueError):
            pass
    return None


def recent_hourly(state, now=None, *, include_previous=False):
    now = now or datetime.now(timezone.utc)
    first = (now - timedelta(days=8)).strftime("%Y%m%dT%H%M%SZ")
    records = []
    for folder in sorted((state / "issuances").glob("*"), reverse=True):
        older = folder.name < first
        if older and not include_previous:
            break
        if index := hourly_index(folder, now):
            if include_previous and read_hourly_forecast(folder, index) is None:
                continue
            records.append((folder, index))
            if older:
                break
    return records


def hourly_slots(state, now, schedule, records):
    if not schedule or not schedule.get("registered_at"):
        return []
    registered = timestamp(schedule["registered_at"])
    latest_hour = now.replace(minute=0, second=0, microsecond=0)
    first = latest_hour - timedelta(hours=23)
    lower = first.strftime("%Y%m%dT%H%M%S")
    attempts = {}
    for path in sorted((state / "history").glob("*.json")):
        if path.name < lower:
            continue
        report = read_optional(path)
        if report and report.get("issue_utc"):
            attempts[report["issue_utc"]] = report
    latest = read_optional(state / "latest.json") or {}
    if latest.get("issue_utc"):
        attempts[latest["issue_utc"]] = latest
    by_hour = {index["issue_utc"]: (folder, index) for folder, index in records}
    slots = []
    for offset in range(24):
        issue = first + timedelta(hours=offset)
        deadline = issue + ISSUE_DELAY
        key = issue.isoformat()
        slot = dict(issue_utc=key, status="unscheduled", due=False,
                    run_at_utc=(issue + HOURLY_RUN_DELAY).isoformat(), deadline_utc=deadline.isoformat())
        attempt = attempts.get(key, {})
        slot.update({name: attempt[name] for name in ("started_utc", "finished_utc", "reason", "error_type")
                     if attempt.get(name)})
        if key in by_hour:
            folder, index = by_hour[key]
            checked = hourly_truth(folder, index, now)
            slot.update(status="recorded", due=now >= deadline, recorded_utc=index["recorded_utc"],
                        available=index["stations"], expected=index["stations_expected"], received_utc=index["received_utc"],
                        verified=bool(checked), truth_due_utc=index["truth_due_utc"])
        elif registered < deadline and schedule.get("task_state") != "Disabled":
            status = "pending" if now < deadline else "missed"
            if attempt.get("status") in ("failed", "blocked", "skipped"):
                status = attempt["status"]
            slot.update(status=status, due=now >= deadline)
        slots.append(slot)
    return slots


def hourly_gaps(records, now, schedule):
    if not schedule or not schedule.get("registered_at") or schedule.get("task_state") == "Disabled":
        return []
    registered = timestamp(schedule["registered_at"])
    start = (registered - ISSUE_DELAY).replace(minute=0, second=0, microsecond=0) + HOUR
    due = (now - ISSUE_DELAY).replace(minute=0, second=0, microsecond=0)
    horizon = now.replace(minute=0, second=0, microsecond=0) - 23 * HOUR
    issued = {timestamp(index["issue_utc"]): index["recorded_utc"] for _, index in records}
    gaps = []
    for next_issue in [*sorted(issued), due + HOUR]:
        if next_issue < start:
            continue
        last = min(next_issue - HOUR, due)
        count = (last - start) // HOUR + 1
        if count >= 2 and last >= horizon:
            gaps.append(dict(first_issue_utc=start.isoformat(), last_issue_utc=last.isoformat(),
                             count=count, recovered_utc=issued.get(next_issue)))
        start = next_issue + HOUR
    return gaps


def hourly_status(state, now):
    records = recent_hourly(state, now, include_previous=True)
    recent = [(folder, index) for folder, index in records if timestamp(index["issue_utc"]) >= now - timedelta(days=8)]
    verified = next((truth for folder, index in recent if (truth := hourly_truth(folder, index, now))), None)
    last = recent[0][1] if recent else None
    fields = ("issue_utc", "recorded_utc", "received_utc", "stations", "stations_expected", "truth_due_utc")
    schedule = read_optional(state / "schedule.json")
    next_run = now.replace(minute=0, second=0, microsecond=0) + HOURLY_RUN_DELAY
    if next_run <= now:
        next_run += HOUR
    scheduled = schedule and schedule.get("registered_at") and schedule.get("task_state") != "Disabled"
    return dict(schedule=schedule, latest=read_optional(state / "latest.json"),
                display_enabled=hourly_display(state), recent_issues=len(recent),
                next_run_utc=next_run.isoformat() if scheduled else None,
                slots=hourly_slots(state, now, schedule, recent), gaps=hourly_gaps(records, now, schedule),
                last_recorded={field: last.get(field) for field in (*fields, "alert_research")} if last else None,
                last_verified={k: verified[k] for k in ("issue_utc", "verified_utc", "observed_cells")} if verified else None)


def read_hourly_forecast(folder, index):
    try:
        raw = (folder / "forecast_private.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != index.get("forecast_sha256"):
            return None
        data = json.loads(raw)
        if (data["schema_version"] != 1 or data["issue_time"] != index["issue_utc"]
                or data["valid_until"] != index["truth_due_utc"]):
            return None
        roster = {s["id"] for s in data["stations"]}
        if len(roster) != len(data["stations"]) or not set(data["by_station"]) <= roster:
            return None
        return data if data["by_station"] and len(data["by_station"]) == index["stations"] else None
    except (OSError, KeyError, TypeError, ValueError):
        return None


def merge_m5_rows(rows, roster, predictions, leads):
    """Allow gauges with 13 valid hours even when the 24-hour model has no row."""
    if not isinstance(predictions, dict) or not predictions or not predictions.keys() <= set(roster):
        return False
    extra = {}
    for sid, values in predictions.items():
        if (not isinstance(values, list) or len(values) != len(leads) or
                any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values)):
            return False
        series = [None] * 6
        for lead, value in zip(leads, values):
            series[lead - 1] = value
        extra[sid] = series
    for sid, series in extra.items():
        rows.setdefault(sid, {"forecasts": {}})["forecasts"]["M5_Vrain"] = series
    return True


def attach_m5(folder, index, rows, now, roster=None):
    """Read the separate M5 issue only when it used the same timely input."""
    path = folder.parents[1] / "m5_vrain" / (folder.name + ".json")
    data = read_optional(path)
    if not isinstance(data, dict):
        return None
    try:
        recorded, origin = timestamp(data["recorded_utc"]), timestamp(index["issue_utc"])
        if (data["name"] != "M5-Vrain" or data["leads"] != [1, 3, 6]
                or index["issue_utc"] != data["issue_utc"]
                or data["input_sha256"] != index["input_sha256"]
                or data["forecast_sha256"] != index["forecast_sha256"]
                or not timestamp(index["recorded_utc"]) <= recorded <= now
                or recorded >= origin + ISSUE_DELAY):
            return None
        if merge_m5_rows(rows, rows if roster is None else roster, data["by_station"], (1, 3, 6)):
            return data["recorded_utc"]
    except (KeyError, ValueError, TypeError):
        return None


def attach_supplemental_m5(candidate, roster, now):
    """Show only future M5 windows calculated from this same saved Vrain input."""
    try:
        m5 = candidate["m5"]
        origin = timestamp(candidate["issue_time"])
        recorded = timestamp(m5["recorded_utc"])
        leads = [h for h in (3, 6) if recorded < origin + (h - 1) * HOUR]
        if (not leads or m5["leads"] != leads or m5["input_sha256"] != candidate["input_sha256"]
                or not timestamp(candidate["recorded_utc"]) <= recorded <= now):
            return None
        if merge_m5_rows(candidate["by_station"], roster, m5["by_station"], leads):
            return m5["recorded_utc"]
    except (KeyError, ValueError, TypeError):
        return None


def live_hourly(state, authenticated, now=None):
    if not hourly_display(state):
        return {"stations": [], "issues": []}
    now = now or datetime.now(timezone.utc)
    stations, issues = {}, []
    for folder, index in recent_hourly(state, now):
        data = read_hourly_forecast(folder, index)
        if data is None:
            continue
        try:
            roster = {s["id"]: s for s in data["stations"]}
            truth = hourly_truth(folder, index, now) if authenticated else None
            observed = (truth or {}).get("by_station", {})
            rows = {sid: dict(forecasts=row["forecasts"]) for sid, row in data["by_station"].items()}
        except (OSError, KeyError, TypeError, ValueError):
            continue
        for sid, station in roster.items():
            stations.setdefault(sid, station)
        m5_time = attach_m5(folder, index, rows, now, roster)
        if authenticated:
            for sid, row in rows.items():
                row["observed"] = observed.get(sid)
        issues.append(dict(issue_time=data["issue_time"], valid_until=data["valid_until"], by_station=rows,
                           **({"m5_recorded_utc": m5_time} if m5_time else {}),
                           recorded_utc=index["recorded_utc"], mode="prospective"))
    issued = {case["issue_time"] for case in issues}
    current = now.replace(minute=0, second=0, microsecond=0)
    for delta in range(6):
        origin = current - delta * HOUR
        if origin.isoformat() in issued:
            continue
        candidate = read_optional(state / "supplemental" / origin.strftime("%Y%m%dT%H%M%SZ.json"))
        if not candidate:
            continue
        try:
            recorded = timestamp(candidate["recorded_utc"])
            if (candidate["schema_version"] != 1 or timestamp(candidate["issue_time"]) != origin
                    or timestamp(candidate["valid_until"]) != origin + 6 * HOUR
                    or not origin < recorded <= now):
                continue
            leads = [h for h in range(1, 7) if recorded < origin + (h - 1) * HOUR]
            roster = {s["id"]: s for s in candidate["stations"]}
            if not leads or leads != candidate["leads"] or not (0 < len(candidate["by_station"]) <= len(roster)):
                continue
            if not set(candidate["by_station"]) <= roster.keys():
                continue
        except (TypeError, ValueError, KeyError):
            continue
        for sid, station in roster.items():
            stations.setdefault(sid, station)
        m5_time = attach_supplemental_m5(candidate, roster, now)
        issues.append(dict(issue_time=candidate["issue_time"], valid_until=candidate["valid_until"],
                           by_station=candidate["by_station"], available_leads=leads,
                           **({"m5_recorded_utc": m5_time} if m5_time else {}),
                           recorded_utc=candidate["recorded_utc"], mode="supplemental"))
    return dict(stations=list(stations.values()), issues=issues)


def nowcast_replay(path: Path, authenticated: bool) -> dict:
    archive = json.loads(path.read_text(encoding="utf-8"))
    if (archive.get("schema_version"), archive.get("mode"), archive.get("lead_hours")) != (
        1, "historical_replay", [1, 2, 3, 4, 5, 6]
    ):
        raise ValueError("Unknown hourly replay format")
    result = {name: archive[name] for name in ("mode", "time_zone", "unit", "lead_hours", "source",
                                               "default_method", "methods", "stations")}
    result["issues"] = [
        dict(issue_time=issue["issue_time"], valid_until=issue["valid_until"],
             by_station={
                 sid: ({"forecasts": row["forecasts"], "observed": row["observed"]} if authenticated
                       else {"forecasts": row["forecasts"]})
                 for sid, row in issue["by_station"].items()})
        for issue in archive["issues"]
    ]
    return result
