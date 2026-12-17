"""The local runs that should exist and the daily periods available on the map."""

from datetime import timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path

from demo.station_map_live import LIVE, VIETNAM, read_optional, timestamp
from demo.station_map_nowcast import hourly_index, read_hourly_forecast
from demo.station_map_rain_history import RECENT


DAY = timedelta(days=1)
DAILY_RUN_LEAD = timedelta(minutes=20)
DAILY_MISSING_DELAY = timedelta(minutes=10)


def daily_status(state, now, schedule, latest, forecasts):
    today = now.astimezone(VIETNAM).replace(hour=19, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    registered = timestamp(schedule['registered_at']) if schedule and schedule.get('registered_at') and (
        schedule.get('task_state') != 'Disabled') else None
    first = today - 6 * DAY
    lower = first.astimezone(VIETNAM).strftime('%Y%m%d')
    attempts = {}
    for path in sorted((state / 'history').glob('*_forecast.json')):
        if path.name >= lower and (report := read_optional(path)):
            attempts[timestamp(report.get('issue_utc') or report['started_utc']).astimezone(VIETNAM).date()] = report
    if latest:
        attempts[timestamp(latest.get('issue_utc') or latest['started_utc']).astimezone(VIETNAM).date()] = latest

    live = [case for case in forecasts['snapshots'] if case['mode'] == 'prospective']
    supplemental = [case for case in forecasts['snapshots'] if case['mode'] == 'supplemental']
    saved = {timestamp(case['issue_utc']): case for case in live}
    late = {timestamp(case['issue_utc']): case for case in supplemental}
    expected = len(forecasts.get('stations', []))
    slots = []
    for offset in range(7):
        issue = first + offset * DAY
        run_at = issue - DAILY_RUN_LEAD
        detection = issue + DAILY_MISSING_DELAY
        day = issue.astimezone(VIETNAM).date()
        attempt = attempts.get(day, {})
        record = saved.get(issue)
        scheduled = registered is not None and registered <= run_at
        due = (scheduled or record is not None) and now >= detection
        status = 'missed' if due else 'pending' if scheduled else 'unscheduled'
        if scheduled and attempt.get('status') in ('running', 'blocked', 'failed', 'skipped', 'interrupted'):
            status = attempt['status']
            if status == 'running' and due:
                status = 'interrupted'
        slot = dict(issue_utc=issue.isoformat(), run_at_utc=run_at.isoformat(), deadline_utc=issue.isoformat(),
                    detected_at_utc=detection.isoformat(), status=status, due=due, expected=expected)
        slot.update({field: attempt[field] for field in ('started_utc', 'finished_utc', 'reason', 'error_type')
                     if attempt.get(field)})
        if record:
            slot.update(status='recorded', available=record['station_count'], recorded_utc=record['recorded_utc'],
                        id=record['id'], verified=record['has_truth'], truth_due_utc=record['truth_due_utc'])
        if issue in late:
            case = late[issue]
            slot['supplemental'] = dict(id=case['id'], recorded_utc=case['recorded_utc'],
                                        available=case['station_count'],
                                        end_times=[window['end_utc'] for window in case['windows']])
        slots.append(slot)

    # Match the map's three current 19:00-to-19:00 periods and its precedence.
    windows = {}
    for case in live + supplemental:
        for window in case['windows']:
            windows.setdefault(timestamp(window['end_utc']), case)
    periods = []
    for lead in (1, 2, 3):
        end = today + lead * DAY
        record = windows.get(end)
        periods.append(dict(end_utc=end.isoformat(), mode=record['mode'] if record else 'missing'))

    next_issue = today + DAY if now >= today else today
    next_run = today - DAILY_RUN_LEAD
    if now >= next_run:
        next_run += DAY
    return dict(slots=slots, map_periods=periods,
                next_issue_utc=next_issue.isoformat() if registered else None,
                next_run_utc=next_run.isoformat() if registered else None,
                expected_gfs_cycle_utc=next_issue.replace(hour=0).isoformat(),
                expected_vrain_cutoff_utc=(next_issue - timedelta(hours=1)).isoformat())


def last_gauge_hours(folder, report, cutoff, missing, *, supplemental=False):
    """Read archived responses with the same Vrain QC as the production input."""
    from src.gfs_window_live import parse_live_day, source_context

    registry, aliases, _ = source_context()
    station_ids = registry.canonical_id.tolist()
    positions = {sid: position for position, sid in enumerate(station_ids)}
    archive = read_optional(RECENT.parent / 'station_aliases_private.json') or {}
    result = {}
    for item in report.get('gauge_sources', []):
        filename = item.get('file')
        if not isinstance(filename, str) or Path(filename).name != filename or Path(filename).anchor:
            continue
        path = (RECENT.parent / 'responses' if supplemental else folder) / filename
        try:
            body = path.read_bytes()
            if hashlib.sha256(body).hexdigest() != item['sha256']:
                continue
            retrieved = timestamp(item['retrieved_utc'])
            channel = item['channel']
            mapping = {**archive.get(channel, {}), **aliases[channel]}
            source = parse_live_day(json.loads(gzip.decompress(body)), item['day'], mapping, station_ids)
        except (OSError, KeyError, TypeError, ValueError):
            continue
        for clock, valid in zip(source['times'], source['valid']):
            end = clock.to_pydatetime().replace(tzinfo=VIETNAM).astimezone(timezone.utc)
            if end <= min(cutoff, retrieved):
                for sid in missing:
                    if sid in positions and valid[positions[sid]] and (sid not in result or end > result[sid]):
                        result[sid] = end
    return result, dict(zip(station_ids, registry.modern_name.fillna(registry.canonical_id)))


def missing_stations(hourly, branch, issue, now, forecasts=None):
    issue_id = issue.strftime('%Y%m%dT%H%M%SZ')
    if branch == 'hourly':
        folder = hourly / 'issuances' / issue_id
        record = hourly_index(folder, now)
        forecast = read_hourly_forecast(folder, record) if record else None
        if not forecast:
            return []
        names = {row['id']: row['name'] for row in forecast['stations']}
        missing = sorted(names.keys() - forecast['by_station'].keys())
        cutoff = issue
        supplemental = False
    else:
        case = next((item for item in forecasts['snapshots'] if timestamp(item['issue_utc']) == issue
                     and item['mode'] in ('prospective', 'supplemental')), None)
        if not case:
            return []
        supplemental = case['mode'] == 'supplemental'
        folder = LIVE / ('supplemental' if supplemental else 'issuances') / issue_id
        record = read_optional(folder / ('computation.json' if supplemental else 'issuance.json')) or {}
        names = {row['station_id']: row['station_id'] for row in forecasts['stations']}
        missing = sorted(names.keys() - {point['station_id'] for point in case['windows'][0]['points']})
        cutoff = issue - timedelta(hours=1)
    if not missing:
        return []
    try:
        clocks, registry = last_gauge_hours(folder, record, cutoff, missing, supplemental=supplemental)
    except (OSError, ValueError, KeyError, ImportError):
        clocks, registry = {}, {}
    return [dict(id=sid, name=registry.get(sid, names[sid]),
                 last_hour=clocks[sid].isoformat() if sid in clocks else None) for sid in missing]
