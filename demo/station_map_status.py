"""Status and verification data for the local station dashboard."""

import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import logging
import math
import sqlite3
from statistics import fmean
from threading import Lock, Thread
from urllib.error import HTTPError
from urllib.request import urlopen

from demo.station_map_live import LIVE, ROOT, VIETNAM, read_optional, recent_snapshots, timestamp
from demo.station_map_alerts import AdminAlerts
from demo.station_map_nowcast import HOURLY, ISSUE_DELAY, hourly_status
from demo.station_map_operations import daily_status, missing_stations

OPERATIONAL = ROOT / 'data' / 'operational'
REPLAY_DIR = OPERATIONAL / 'gfs_short_range_closeout_2026_11_24'
WINDOW_STUDY = 'gfs_training_window_2026_11_18'
RESULTS = ROOT / 'reports' / WINDOW_STUDY
REFERENCE = ROOT / 'reports' / 'gfs_short_range_closeout_2026_11_24'
GFS_LEADS = (12, 24, 36, 48, 60, 72, 84)


def read_csv(path):
    with path.open(encoding='utf-8', newline='') as source:
        return list(csv.DictReader(source))


def replay():
    return json.loads((REPLAY_DIR / 'station_map_private.json').read_bytes())


def available_forecasts(include_research=False):
    data = replay()
    historical = data['snapshots']
    archive = read_optional(REPLAY_DIR / 'past_week_private.json')
    if (archive and archive.get('schema_version') == 1 and isinstance(archive.get('snapshots'), list)
            and archive.get('anchor_utc') == historical[0]['issue_utc']
            and archive.get('model_freeze_sha256') == data['model_freeze_sha256']
            and archive.get('replay_sha256') == hashlib.sha256((REPLAY_DIR / 'station_map_private.json').read_bytes()).hexdigest()):
        combined = {issue['issue_utc']: issue for issue in archive['snapshots'] + historical}
        historical = sorted(combined.values(), key=lambda issue: issue['issue_utc'], reverse=True)
        data['snapshots'] = historical
    for issue in historical:
        issue.update(mode='historical_replay', has_truth=True)
    if not (any((LIVE / 'issuances').glob('*/issuance.json')) or
            any((LIVE / 'supplemental').glob('*/computation.json'))):
        return data
    cutoffs = {int(row['horizon']): float(row['cutoff']) for row in read_csv(RESULTS / 'cutoffs.csv')
               if row['model'] == 'B'}
    roster = {row['station_id'] for row in data['stations']}
    actual = recent_snapshots(roster, cutoffs, live=LIVE, include_research=include_research)
    late = recent_snapshots(roster, cutoffs, live=LIVE, supplemental=True)
    if actual or late:
        data.update(mode='prospective' if actual else 'supplemental', snapshots=actual + late + historical)
    return data


def forecast_payload(data, signed_in):
    data['viewer'] = 'member' if signed_in else 'guest'
    if not signed_in:
        for issue in data['snapshots']:
            for window in issue['windows']:
                for point in window['points']:
                    for field in ('observed_mm', 'mos_mm'):
                        point.pop(field, None)
    return data


DAY_MODELS = (('LightGBM B', 'predicted_mm'), ('GFS', 'gfs_mm'), ('MOS', 'mos_mm'))
HOUR_MODELS = (('M5-Vrain', 'm5_vrain_mm'), ('LightGBM R', 'predicted_mm'), ('Giữ mưa', 'persistence_mm'))


def complete(point, fields):
    return all(type(point.get(f)) in (float, int) and math.isfinite(point[f]) for f in fields)


def compare_window(window, *, hourly=False):
    points = window['points']
    models = HOUR_MODELS if hourly else DAY_MODELS
    fields = ['observed_mm', *(field for _, field in models)]
    if not hourly:
        fields.append('probability_ge50')
    completed = [point for point in points if complete(point, fields)]
    scores = []
    for name, field in models:
        errors = [point[field] - point['observed_mm'] for point in completed]
        n = len(errors)
        scores.append(dict(
            model=name, mae=sum(map(abs, errors)) / n if n else None,
            rmse=math.sqrt(sum(error ** 2 for error in errors) / n) if n else None,
            bias=sum(errors) / n if n else None,
            over_20=sum(abs(error) > 20 for error in errors),
        ))
    cutoff = None if hourly else window['cutoff_ge50_probability']
    threshold = 5 if hourly else 50
    details = []
    for point in completed:
        predicted = point[models[0][1]]
        actual = point['observed_mm']
        alarm = predicted >= threshold if hourly else point['probability_ge50'] >= cutoff
        if actual >= threshold:
            event = 'hit' if alarm else 'miss'
        else:
            event = 'false_alarm' if alarm else 'none'
        details.append(dict(station_id=point['station_id'], predicted_mm=predicted, observed_mm=actual,
                            error=predicted - actual, event=event, probability=point.get('probability_ge50')))
    details.sort(key=lambda p: abs(p['error']), reverse=True)
    hits, misses, false_alarms = (sum(p['event'] == event for p in details)
                                  for event in ('hit', 'miss', 'false_alarm'))
    return dict(horizon=window['horizon'], start_utc=window['start_utc'], end_utc=window['end_utc'],
                stations=len(completed), scores=scores, heavy_events=hits + misses, hits=hits, misses=misses,
                false_alarms=false_alarms, cutoff=cutoff, threshold=threshold,
                largest_errors=details[:5], station_errors=details)


def prospective_comparison(snapshots, *, hourly=False):
    live = [case for case in snapshots if case['mode'] == 'prospective']
    models = HOUR_MODELS if hourly else DAY_MODELS
    horizons = (1, 3, 6) if hourly else (1, 2, 3)
    groups = [('operations', tuple(field for _, field in models))]
    if not hourly:
        groups.append(('features', ('n0_mm', 'n1_mm')))
    results, paired_counts = [], {}
    for group, fields in groups:
        rows = {h: [] for h in horizons}
        paired_issues = 0
        for case in live:
            paired = []
            for window in case['windows']:
                paired.append({p['station_id']: p for p in window['points']
                               if complete(p, ('observed_mm', *fields))})
            if len(paired) != 3 or {w['horizon'] for w in case['windows']} != set(horizons):
                continue
            shared = set(paired[0]).intersection(*paired[1:])
            if not shared:
                continue
            paired_issues += 1
            for window, records in zip(case['windows'], paired):
                rows[window['horizon']].extend(records[sid] for sid in sorted(shared))
        for h, entries in rows.items():
            if not entries:
                continue
            by_station = {}
            for point in entries:
                by_station.setdefault(point['station_id'], []).append(point)
            rmse = {field: fmean(math.sqrt(fmean((p[field] - p['observed_mm']) ** 2 for p in points))
                                 for points in by_station.values()) for field in fields}
            results.append(dict(group=group, horizon=h, stations=len(by_station), pairs=len(entries), rmse=rmse))
        paired_counts[group] = paired_issues
    return dict(recorded_issues=len(live), paired_issues=paired_counts, rows=results,
                models=[dict(name=name, field=field) for name, field in models])


def verification_payload(hourly_state=HOURLY):
    from demo.station_map_forecast import collect_hourly, combine_forecasts

    data = available_forecasts(include_research=True)
    hourly = collect_hourly(True, hourly_state)
    names = {s['id']: s['name'] for s in hourly['stations']}
    # Reuse the map's issue IDs, including when the two branches share an issue time.
    hourly['issues'] = [i for i in hourly['issues'] if i.get('mode') == 'prospective' and i.get('m5_recorded_utc')]
    hourly_cases, hourly_issues = [], []
    for case in combine_forecasts(data, hourly, True)['snapshots']:
        windows = [w for w in case['windows'] if w['hours'] == 1 and w['mode'] == 'prospective'
                   and w['horizon'] in (1, 3, 6)]
        if not windows:
            continue
        hourly_cases.append(dict(mode='prospective', windows=windows))
        checked = [compare_window(w, hourly=True) for w in windows]
        if any(w['stations'] for w in checked):
            hourly_issues.append(dict(id=case['id'], issue_utc=case['issue_utc'], mode='prospective', windows=checked))
    issues = [dict(id=case['id'], label=case['label'], issue_utc=case['issue_utc'], mode=case['mode'],
                   windows=[compare_window(window) for window in case['windows']])
              for case in data['snapshots'] if case['has_truth']]
    aggregate = [
        dict(horizon=int(row['horizon']), model=row['model'], rmse=float(row['macro_rmse']))
        for row in read_csv(RESULTS / 'point_metrics.csv')
        if row['evaluation_set'] == 'retrospective2026_modern' and row['functional'] == 'mean'
        and row['model'] in ('B', 'GFS', 'MOS_LONG')
    ]
    holdout = [
        dict(horizon=int(row['horizon']), reference=float(row['reference_score']),
             model=float(row['model_score']), difference=float(row['difference']))
        for row in read_csv(REFERENCE / 'doi_chieu_kiem_dinh_2025.csv')
        if row['model'] == 'LGB_N1' and row['reference'] == 'LGB_N0'
    ]
    heavy_cases = [
        dict(horizon=int(row['horizon']), cases=int(row['events']), baseline=float(row['reference']),
             adjusted=float(row['model']), change=float(row['difference']))
        for row in read_csv(ROOT / 'reports/gfs_gated_amount_2026_11_24/tail_mae_paired.csv')
    ]
    return dict(roster=len(data['stations']), replay_issues=issues, retrospective_rmse=aggregate,
                station_names=names, hourly=dict(roster=56, replay_issues=hourly_issues,
                    prospective_comparison=prospective_comparison(hourly_cases, hourly=True)),
                prospective_comparison=prospective_comparison(data['snapshots']),
                feature_holdout=holdout, heavy_amount_variant=heavy_cases)


def export_csv(issue_id, horizon):
    data = available_forecasts()
    issue = next((case for case in data['snapshots'] if case['id'] == issue_id), None)
    if not issue:
        raise ValueError('unknown_issue')
    window = next((item for item in issue['windows'] if item['horizon'] == horizon), None)
    if not window:
        raise ValueError('unknown_horizon')
    fields = ('station_id', 'predicted_mm', 'gfs_mm', 'mos_mm', 'observed_mm', 'probability_ge50')
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    supplemental = issue['mode'] == 'supplemental'
    provenance = ('mode', 'recorded_utc') if supplemental else ()
    source = (issue['mode'], issue['recorded_utc']) if supplemental else ()
    writer.writerow(('issue_utc', 'start_utc', 'end_utc', *fields, 'lightgbm_minus_vrain_mm', *provenance))
    for point in window['points']:
        measured = point.get('observed_mm')
        difference = round(point['predicted_mm'] - measured, 6) if measured is not None else None
        writer.writerow((issue['issue_utc'], window['start_utc'], window['end_utc'],
                         *(point.get(field) for field in fields), difference, *source))
    return output.getvalue().encode('utf-8-sig'), f'pbl6-{issue_id}-ngay-{horizon}.csv'


def saved_sources():
    sources = {}
    decode = None
    for path in sorted((REPLAY_DIR / 'daily_rehearsals').glob('*/report.json')):
        report = read_optional(path)
        if not report or not report.get('checked_vietnam'):
            continue
        checked = report['checked_vietnam']
        if report.get('decoded_fields'):
            decode = dict(status='ok', checked_at=checked, kind='decode', fields=report['decoded_fields'],
                          stations=report['stations'], cycle=report['cycle'])
            sources['gfs'] = decode
        attempts = report.get('attempts', [])
        modern = next((row for row in attempts if row.get('channel') == 'modern'), None)
        if modern:
            status = 'error'
            if modern.get('http_status') == 200:
                status = 'ok' if modern.get('stations_with_values') else 'waiting'
            sources['vrain'] = dict(status=status,
                                    checked_at=checked, kind='station_hours', http_status=modern.get('http_status'),
                                    day=modern['day'], stations=modern.get('stations_with_values'),
                                    last_hour=modern.get('latest_valid_hour'))
    return sources, decode


def recorded_issue(snapshots):
    latest = next((case for case in snapshots if case['mode'] == 'prospective'), None)
    if latest is None:
        return None
    fields = ('id', 'issue_utc', 'recorded_utc', 'station_count', 'truth_due_utc')
    return dict(**{key: latest[key] for key in fields}, verified=latest['has_truth'])


def check_gfs(now):
    from src.gfs_station import choose_records, parse_index

    cycle_day = now.date()
    if now.hour < 7:
        cycle_day -= timedelta(days=1)
    day = cycle_day.strftime('%Y%m%d')
    fields = 0
    for lead in GFS_LEADS:
        url = f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{day}/00/atmos/gfs.t00z.pgrb2.0p25.f{lead:03}.idx'
        try:
            with urlopen(url, timeout=6) as response:
                index = response.read(500_000).decode('utf-8')
            fields += len(choose_records(parse_index(index), lead))
        except (OSError, ValueError) as error:
            return dict(status='error', kind='index', fields=fields,
                        http_status=error.code if isinstance(error, HTTPError) else None)
    return dict(status='ok' if fields == 19 else 'error', fields=fields, kind='index',
                cycle=cycle_day.isoformat() + 'T00:00:00Z')


def check_vrain(now):
    import requests
    from src.gfs_window import VRAIN
    from src.gfs_window_live import parse_live_day, source_context
    from src.vrain_download import load_session
    from src.vrain_station_hours import fetch_station_hours, fetch_station_inventory

    day = now.date().isoformat()
    channels = {}
    access = dict(kind='station_hours', day=day, route='paged_web', channels=channels)
    with load_session(VRAIN / 'session.dpapi') as session:
        try:
            inventory = fetch_station_inventory(session)
            access['inventory_http_status'] = 200
            registry, aliases, organization = source_context(inventory)
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else None
            return dict(**access, status='error', inventory_http_status=status, authorized_group=False)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            return dict(**access, status='error', authorized_group=False, error_type=type(error).__name__)
        access['authorized_group'] = True
        stations = registry.canonical_id.tolist()
        for channel in ('modern', 'legacy'):
            try:
                payload, _ = fetch_station_hours(session, day, channel, organization)
                parsed = parse_live_day(payload, day, aliases[channel], stations)
                clocks = parsed['times'].tz_localize(VIETNAM)
                released = (clocks <= datetime.now(VIETNAM)) & parsed['valid'].any(axis=1)
                channels[channel] = dict(status='ok' if released.any() else 'waiting', http_status=200,
                                         stations=int(parsed['valid'][released].any(axis=0).sum()),
                                         last_hour=clocks[released].max().isoformat() if released.any() else None)
            except requests.HTTPError as error:
                status = error.response.status_code if error.response is not None else None
                channels[channel] = dict(status='error', http_status=status)
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                channels[channel] = dict(status='error', error_type=type(error).__name__)
    representative = max(channels.values(),
                         key=lambda item: (item.get('last_hour') or '', item['status'] == 'waiting'))
    return dict(**access, **representative)


def probe_sources(started):
    sources = {}
    for key, check in [('gfs', check_gfs), ('vrain', check_vrain)]:
        try:
            result = check(started.astimezone(VIETNAM))
        except (OSError, ImportError, ValueError, RuntimeError, KeyError, TypeError) as error:
            result = dict(status='error', error_type=type(error).__name__,
                          kind='index' if key == 'gfs' else 'station_hours')
        sources[key] = dict(checked_at=datetime.now(timezone.utc).isoformat(), **result)
    return dict(started_at=started.isoformat(), sources=sources)


class SourceMonitor:
    def __init__(self, state_dir):
        self.path = state_dir / 'source_status.json'
        self.daily = state_dir / 'daily'
        self.hourly = state_dir / 'hourly'
        self.alerts = AdminAlerts(state_dir / 'admin_alerts.sqlite')
        self.lock = Lock()
        self.started = None
        self.running = False
        try:
            for path in (self.daily / 'source_status.json', self.path):
                report = read_optional(path)
                if report:
                    self.alerts.sources(report)
            for job in ('forecast', 'verify'):
                report = read_optional(self.daily / (job + '.json'))
                if report:
                    self.alerts.job(report)
        except (ValueError, KeyError, TypeError, sqlite3.Error) as error:
            logging.warning('Cannot import previous admin notifications: %s', type(error).__name__)

    def start_check(self):
        now = datetime.now(timezone.utc)
        with self.lock:
            last = self.started
            saved = read_optional(self.path)
            if last is None and saved and saved.get('started_at'):
                last = timestamp(saved['started_at'])
            if self.running or (last and now - last < timedelta(minutes=5)):
                return False
            self.started = now
            self.running = True
            Thread(target=self.run_check, args=(now,), daemon=True).start()
        return True

    def run_check(self, started):
        try:
            from src.gfs_window import write_json

            report = probe_sources(started)
            write_json(self.path, report)
            try:
                self.alerts.sources(report)
            except sqlite3.Error as error:
                logging.warning('Cannot save admin notification: %s', type(error).__name__)
        finally:
            with self.lock:
                self.running = False

    def alert_inbox(self, summary=False):
        return self.alerts.inbox(summary=summary)

    def reconcile(self, daily, hourly, latest, sources):
        for slot in daily['slots']:
            if slot['due'] and slot['status'] in ('missed', 'interrupted'):
                at = timestamp(slot['detected_at_utc'])
                day = at.astimezone(VIETNAM).strftime('%d/%m')
                self.alerts.add('forecast', at, 'Thiếu lượt phát theo lịch',
                                f'Chưa có dự báo hợp lệ cho mốc 19:00 ngày {day}.',
                                'Mở mốc tương ứng trong lịch 1–3 ngày để kiểm tra lần chạy và nguồn.')
        for gap in hourly['gaps']:
            first = timestamp(gap['first_issue_utc'])
            last = timestamp(gap['last_issue_utc'])
            span = ' → '.join(at.astimezone(VIETNAM).strftime('%H:%M %d/%m') for at in (first, last))
            self.alerts.add('hourly-gap', last + ISSUE_DELAY, 'Gián đoạn dự báo 1–6 giờ',
                            f'{gap["count"]} mốc liên tiếp chưa có bản đúng hạn, {span}.',
                            'Mở lịch dự báo giờ để xem mốc vắng lượt, thiếu dữ liệu hoặc chạy quá hạn.',
                            day=gap['first_issue_utc'])
            if gap['recovered_utc']:
                self.alerts.resolve('hourly-gap', timestamp(gap['recovered_utc']))
        if hourly['last_recorded']:
            at = timestamp(hourly['last_recorded']['recorded_utc'])
            self.alerts.resolve('hourly-gap', at)
            self.alerts.resolve('hourly_nowcast', at)
        if latest:
            self.alerts.resolve('forecast', timestamp(latest['recorded_utc']))
        for key, source in sources.items():
            if source.get('status') == 'ok' and not any(
                channel.get('status') == 'error' for channel in source.get('channels', {}).values()
            ):
                self.alerts.resolve(key, timestamp(source['checked_at']))

    def watch(self, stop):
        while not stop.is_set():
            try:
                self.status()
            except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as error:
                logging.warning('Cannot check forecast deadlines: %s', type(error).__name__)
            stop.wait(60)

    def run_stations(self, branch, issue, now):
        forecasts = available_forecasts() if branch == 'daily' else None
        return missing_stations(self.hourly, branch, issue, now, forecasts)

    def status(self, now=None):
        checked_at = now or datetime.now(timezone.utc)
        sources, decode = saved_sources()
        for saved in (read_optional(self.daily / 'source_status.json'), read_optional(self.path)):
            for key, record in (saved or {}).get('sources', {}).items():
                if key not in sources or timestamp(record['checked_at']) >= timestamp(sources[key]['checked_at']):
                    sources[key] = record
        daily = {key: read_optional(self.daily / (key + '.json'))
                 for key in ('schedule', 'forecast', 'verify', 'probe')}
        for job in ('forecast', 'verify'):
            last = daily[job]
            if last and last.get('status') == 'running' and checked_at - timestamp(last['started_utc']) > timedelta(minutes=25):
                daily[job] = dict(last, status='interrupted', reason='job_timeout')
        try:
            forecasts = available_forecasts()
        except FileNotFoundError:
            forecasts = {'snapshots': [], 'stations': []}
        daily.update(daily_status(self.daily, checked_at, daily['schedule'], daily['forecast'], forecasts))
        hourly = hourly_status(self.hourly, checked_at)
        latest = recorded_issue(forecasts['snapshots'])
        last_hours = [sources.get('vrain', {}).get('last_hour'), (hourly['last_recorded'] or {}).get('issue_utc')]
        last_vrain_hour = max((timestamp(value) for value in last_hours if value), default=None)
        try:
            self.reconcile(daily, hourly, latest, sources)
        except sqlite3.Error as error:
            logging.warning('Cannot save forecast deadline alerts: %s', type(error).__name__)
        return dict(
            checked_at=checked_at.isoformat(), sources=sources, last_gfs_decode=decode,
            last_vrain_hour=last_vrain_hour.isoformat() if last_vrain_hour else None,
            source_probe_running=self.running, last_recorded_issue=latest,
            planned_issue_local='19:00', daily=daily, hourly=hourly,
        )
