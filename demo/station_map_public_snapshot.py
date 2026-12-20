"""Aggregate the public forecast by ward without exporting station records."""

from datetime import datetime, timedelta, timezone
import json
import logging
import math
from threading import Lock

from demo.station_map_forecast import PERIODS, station_forecasts
from demo.station_map_live import VIETNAM, timestamp
from demo.station_map_rain_history import rain_history
from scripts.prepare_station_map_areas import OUTPUT as WARD_BOUNDARIES
from src.gfs_window import write_json


def ward_members(roster, stations, boundaries):
    from shapely.geometry import Point, shape
    from shapely.prepared import prep

    areas = [(str(item["properties"]["code"]), prep(shape(item["geometry"])))
             for item in boundaries["features"]]
    members = {code: [] for code, _ in areas}
    if len(members) != len(areas) or not members:
        raise ValueError("Invalid ward roster")
    for station in stations:
        sid = station["station_id"]
        if sid not in roster:
            continue
        location = Point(station["longitude"], station["latitude"])
        matches = [code for code, area in areas if area.covers(location)]
        if len(matches) == 1:
            members[matches[0]].append(sid)
    return members


def aggregate(members, points, field):
    values = {point["station_id"]: point[field] for point in points
              if type(point.get(field)) in (float, int) and math.isfinite(point[field]) and point[field] >= 0}
    rows = []
    for code, stations in members.items():
        measured = [values[sid] for sid in stations if sid in values]
        rows.append(dict(code=code, rainfall_mm=round(max(measured), 3) if measured else None,
                         available=len(measured), expected=len(stations)))
    return rows, sum(row["available"] for row in rows), sum(row["available"] > 0 for row in rows)


def future_windows(snapshots, now, *, prefer_current_m5=True):
    selected = {}
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    priority = {"prospective": 2, "supplemental": 1}
    for issue in snapshots:
        origin = timestamp(issue["issue_utc"])
        if origin > now:
            continue
        for window in issue["windows"]:
            score = priority.get(window["mode"])
            end = timestamp(window["end_utc"])
            if score is None or end <= now:
                continue
            recorded = timestamp(window["recorded_utc"])
            timely = (recorded <= now and
                      (window["mode"] == "prospective" or origin < recorded < timestamp(window["start_utc"])))
            if not timely:
                continue
            # Show both models at the same horizon when the alternative is an
            # older, longer lead. A scheduled issue still wins at the same origin.
            if (prefer_current_m5 and origin == current_hour and window["hours"] == 1
                    and window.get("m5_recorded_utc") and window.get("lead") in ("h3", "h6")):
                score += 1
            key = window["hours"], end
            ranked = (score, origin)
            if key not in selected or ranked > selected[key][0]:
                selected[key] = ranked, issue, window
    return selected


def saved_m5(snapshots, members, now):
    """Keep one public ward-only M5 issue available for inspection."""
    for issue in snapshots:
        if timestamp(issue["issue_utc"]) > now:
            continue
        windows = []
        for window in issue["windows"]:
            recorded = window.get("m5_recorded_utc")
            if not recorded or timestamp(recorded) > now or window["mode"] != "prospective":
                continue
            rows, count, areas = aggregate(members, window["points"], "m5_vrain_mm")
            if not count:
                continue
            baseline, coverage, covered = aggregate(members, window["points"], "predicted_mm")
            windows.append(dict(key=window["lead"], hours=1, mode="prospective", model="LightGBM R",
                                start_utc=window["start_utc"], end_utc=window["end_utc"],
                                recorded_utc=window["recorded_utc"], rows=baseline,
                                stations_with_forecast=coverage, covered_areas=covered,
                                alternative=dict(model="M5-Vrain", recorded_utc=recorded, rows=rows,
                                                 stations_with_forecast=count, covered_areas=areas)))
        if windows:
            return dict(issue_utc=issue["issue_utc"], windows=windows)
    return None


def build_snapshot(hourly_state, now, boundary_path=WARD_BOUNDARIES, *, prefer_current_m5=True):
    data = station_forecasts(False, hourly_state)
    roster = set(data["shared_stations"])
    members = ward_members(roster, data["stations"], json.loads(boundary_path.read_bytes()))
    if not any(members.values()):
        raise ValueError("No stations in public ward roster")
    windows = future_windows(data["snapshots"], now, prefer_current_m5=prefer_current_m5)
    hour = now.replace(minute=0, second=0, microsecond=0)
    local_issue = now.astimezone(VIETNAM).replace(hour=19, minute=0, second=0, microsecond=0)
    daily_issue = local_issue.astimezone(timezone.utc)
    # Before 19:00, include the 24-hour period ending today if a saved
    # forecast covers it. Once it ends, advance to tonight's first period.
    daily_start = daily_issue
    if now < daily_issue and (24, daily_issue) in windows:
        daily_start -= timedelta(days=1)
    periods = []
    for key, horizon, hours in PERIODS:
        step = timedelta(hours=hours)
        current_issue = hour if hours == 1 else daily_issue
        start = (hour if hours == 1 else daily_start) + (horizon - 1) * step
        end = start + step
        _, issue, forecast = windows.get((hours, end), (None, {}, {}))
        rows, coverage, covered = aggregate(members, forecast.get("points", ()), "predicted_mm")
        periods.append(dict(key=key, hours=hours, start_utc=start.isoformat(), end_utc=end.isoformat(),
                            issue_utc=issue.get("issue_utc"), recorded_utc=forecast.get("recorded_utc"),
                            source_lead=forecast.get("lead"),
                            fallback=bool(coverage and timestamp(issue["issue_utc"]) < current_issue),
                            mode=forecast.get("mode", "missing"), model="LightGBM R" if hours == 1 else "LightGBM B",
                            scope=len(roster), stations_with_forecast=coverage, covered_areas=covered, rows=rows))
        # Keep the original rows for the six-lead notification contract. Public
        # model choices also contain ward aggregates only, never station records.
        if hours == 24 or (key in ("h1", "h3", "h6") and forecast.get("lead") == key):
            field = "gfs_mm" if hours == 24 else "m5_vrain_mm"
            alternative, count, areas = aggregate(members, forecast.get("points", ()), field)
            if count:
                periods[-1]["alternative"] = dict(model="GFS" if hours == 24 else "M5-Vrain",
                                                    rows=alternative, stations_with_forecast=count,
                                                    recorded_utc=forecast.get("m5_recorded_utc" if hours == 1 else "recorded_utc"),
                                                    covered_areas=areas)
    observed_days = []
    for day in rain_history(hourly_state, now)["days"]:
        rows, coverage, covered = aggregate(members, day["points"], "observed_mm")
        if coverage:
            observed_days.append(dict(start_utc=day["start_utc"], end_utc=day["end_utc"], scope=len(roster),
                                      stations_with_measurement=coverage, covered_areas=covered, rows=rows))
    if not observed_days and not any(item["stations_with_forecast"] for item in periods):
        raise ValueError("No current data to export")
    return dict(schema_version=1, product="pbl6_ward_forecast", captured_utc=now.isoformat(),
                total_areas=len(members), aggregation="maximum_among_reporting_stations",
                periods=periods, observed_days=observed_days, latest_m5=saved_m5(data["snapshots"], members, now))


class PublicForecast:
    """Build current ward periods once a minute for concurrent viewers."""

    def __init__(self, state):
        self.state = state
        self.lock = Lock()
        self.minute = None
        self.body = None

    def read(self):
        with self.lock:
            now = datetime.now(timezone.utc)
            minute = now.replace(second=0, microsecond=0)
            if minute != self.minute:
                try:
                    snapshot = build_snapshot(self.state / "hourly", now)
                    self.body = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode("utf-8")
                except (OSError, ValueError, KeyError) as error:
                    logging.warning("Could not refresh the public forecast (%s)", type(error).__name__)
                    # The browser still checks the validity of periods from this file.
                    self.body = (self.state / "public_update" / "pbl6-forecast.json").read_bytes()
                self.minute = minute
            return self.body


def export_snapshot(state):
    snapshot = build_snapshot(state / "hourly", datetime.now(timezone.utc))
    output = state / "public_update"
    output.mkdir(exist_ok=True)
    write_json(output / "pbl6-forecast.json", snapshot)
    return dict(days=len(snapshot["observed_days"]),
                fallback=sum(item["fallback"] and item["key"] in ("h1", "h3", "h6", "d1", "d2", "d3")
                             for item in snapshot["periods"]),
                periods=sum(bool(item["stations_with_forecast"]) for item in snapshot["periods"]))
