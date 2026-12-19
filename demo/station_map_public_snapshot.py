"""Aggregate the public forecast by ward without exporting station records."""

from datetime import datetime, timedelta, timezone
import json
import math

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


def future_windows(snapshots, now):
    selected = {}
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
            key = window["hours"], end
            ranked = (score, origin)
            if key not in selected or ranked > selected[key][0]:
                selected[key] = ranked, issue, window
    return selected


def build_snapshot(hourly_state, now, boundary_path=WARD_BOUNDARIES):
    data = station_forecasts(False, hourly_state)
    roster = set(data["shared_stations"])
    members = ward_members(roster, data["stations"], json.loads(boundary_path.read_bytes()))
    if not any(members.values()):
        raise ValueError("No stations in public ward roster")
    windows = future_windows(data["snapshots"], now)
    hour = now.replace(minute=0, second=0, microsecond=0)
    local_issue = now.astimezone(VIETNAM).replace(hour=19, minute=0, second=0, microsecond=0)
    daily_issue = local_issue.astimezone(timezone.utc)
    periods = []
    for key, horizon, hours in PERIODS:
        step = timedelta(hours=hours)
        start = (hour if hours == 1 else daily_issue) + (horizon - 1) * step
        end = start + step
        _, issue, forecast = windows.get((hours, end), (None, {}, {}))
        rows, coverage, covered = aggregate(members, forecast.get("points", ()), "predicted_mm")
        periods.append(dict(key=key, hours=hours, start_utc=start.isoformat(), end_utc=end.isoformat(),
                            issue_utc=issue.get("issue_utc"), recorded_utc=forecast.get("recorded_utc"),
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
                periods=periods, observed_days=observed_days)


def export_snapshot(state):
    snapshot = build_snapshot(state / "hourly", datetime.now(timezone.utc))
    output = state / "public_update"
    output.mkdir(exist_ok=True)
    write_json(output / "pbl6-forecast.json", snapshot)
    return dict(days=len(snapshot["observed_days"]),
                periods=sum(bool(item["stations_with_forecast"]) for item in snapshot["periods"]))
