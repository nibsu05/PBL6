"""Completed Vrain reporting days and today's hourly readings for the map."""

from datetime import datetime, time, timedelta, timezone
import hashlib
import io

from demo.station_map_live import ROOT, VIETNAM, timestamp
from demo.station_map_nowcast import recent_hourly


RECENT = (ROOT / 'data/operational/vrain_recent_danang_2026_11_24'
          / 'PBL6_MUA_TRAM_GIO_BO_SUNG_2026_11_16_24.parquet')
UPDATED_OBSERVATIONS = 'observations_private.parquet'
COLUMNS = ['station_id', 'period_end_utc', 'rain_mm']
DAY = timedelta(days=1)


def _aligned_depths(hourly_state, now, recent, lower, upper):
    updated = hourly_state / UPDATED_OBSERVATIONS
    issues = recent_hourly(hourly_state, now)
    # A replay-only installation has no Parquet inputs or live issuances.
    if not issues and not recent.is_file() and not updated.is_file():
        return None

    import numpy as np
    import pandas as pd

    samples = []
    conflicted = None
    try:
        archive = pd.read_parquet(recent, columns=COLUMNS + ['gauge_source_code', 'cross_channel_conflict'])
    except (OSError, ValueError):
        pass
    else:
        modern = archive.gauge_source_code.eq(1) & ~archive.cross_channel_conflict
        samples.append(archive.loc[modern, COLUMNS])
        conflicted = pd.MultiIndex.from_frame(archive.loc[archive.cross_channel_conflict, COLUMNS[:2]])

    try:
        samples.append(pd.read_parquet(updated, columns=COLUMNS))
    except (OSError, ValueError):
        pass

    for folder, index in issues:
        at = timestamp(index['issue_utc'])
        if index.get('source') != 'modern' or not lower < at < upper + DAY:
            continue
        try:
            body = (folder / 'inputs_private.parquet').read_bytes()
            if hashlib.sha256(body).hexdigest() == index.get('input_sha256'):
                samples.append(pd.read_parquet(io.BytesIO(body), columns=COLUMNS))
        except (OSError, ValueError):
            continue

    if samples:
        frame = pd.concat(samples, ignore_index=True)
        clocks = frame.period_end_utc
        valid = (clocks.gt(lower) & clocks.le(upper) & clocks.eq(clocks.dt.floor('h'))
                 & np.isfinite(frame.rain_mm) & frame.rain_mm.ge(0))
        depths = (frame.loc[valid].groupby(COLUMNS[:2]).rain_mm.agg(['min', 'max']))
        if conflicted is not None:
            depths = depths.loc[~depths.index.isin(conflicted)]
        return depths.loc[(depths['max'] - depths['min']).le(1e-6), 'min'].reset_index(name='rain_mm')
    return None


def rain_history(hourly_state, now=None, recent=RECENT):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(VIETNAM).date()
    midnight = datetime.combine(today, time(), VIETNAM).astimezone(timezone.utc)
    ends = [datetime.combine(today - offset * DAY, time(19), VIETNAM).astimezone(timezone.utc)
            for offset in range(7, 0, -1)]
    upper = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    aligned = _aligned_depths(hourly_state, now, recent, ends[0] - DAY, upper)

    days = []
    for end in ends:
        start = end - DAY
        points = []
        if aligned is not None:
            measured = aligned.loc[aligned.period_end_utc.gt(start) & aligned.period_end_utc.le(end)]
            totals = measured.groupby('station_id').rain_mm.agg(['count', 'sum'])
            points = [dict(station_id=sid, observed_mm=round(float(total), 3))
                      for sid, total in totals.loc[totals['count'].eq(24), 'sum'].items()]
        days.append(dict(date=end.astimezone(VIETNAM).date().isoformat(),
                         start_utc=start.isoformat(), end_utc=end.isoformat(), points=points))
    hours = []
    if aligned is not None:
        measured_today = aligned.loc[aligned.period_end_utc.gt(midnight)]
        for end, values in measured_today.groupby('period_end_utc'):
            points = [dict(station_id=row.station_id, observed_mm=round(float(row.rain_mm), 3))
                      for row in values.itertuples(index=False)]
            hours.append(dict(start_utc=(end - timedelta(hours=1)).isoformat(),
                              end_utc=end.isoformat(), points=points))
    return dict(days=days, hours=hours)
