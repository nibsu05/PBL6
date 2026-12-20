"""Web push for the public map: subscribers and rain alerts by ward.

A subscriber keeps one browser push address, the ward where they live and, if they allow it, the
ward the phone reported the last time the app was opened. The phone works out that ward itself, so
the server never receives coordinates. Alerts reuse the public ward snapshot: the highest forecast
among the stations inside each ward.
"""

import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
from threading import Lock, Thread
import time
from urllib.parse import urlencode, urlsplit

from demo.station_map_live import VIETNAM


# Rain levels follow the map legend: day 25 mm = "Mưa khá to", hour 5 mm = "Mưa to".
LEVELS = {"strong": {"daily": 25.0, "hourly": 5.0}, "moderate": {"daily": 10.0, "hourly": 1.0}}
RAIN_TITLES = {"rain": "Thông báo có mưa", "heavy": "Thông báo mưa lớn"}
# The app reports the current ward only while it is open; older reports no longer describe where the person is.
HERE_FRESH = {"daily": timedelta(hours=24), "hourly": timedelta(hours=6)}
HOURLY_GAP = timedelta(hours=3)
QUIET_HOURS = (22, 6)
TTL = {"daily": 6 * 3600, "hourly": 3600, "broadcast": 24 * 3600, "test": 600}
MAX_SUBSCRIBERS = 5000
WRITES_PER_MINUTE = 120
TEST_COOLDOWN = 60
DISPATCH_EVERY = 300
TITLE_LIMIT, BODY_LIMIT = 60, 180


def utcnow():
    return datetime.now(timezone.utc)


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def unb64url(text):
    if not isinstance(text, str) or not text or len(text) > 200:
        raise ValueError("invalid_key")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def push_host_allowed(endpoint):
    """Only the browser vendors' push services, so a subscriber cannot make the server call other hosts."""
    if not isinstance(endpoint, str) or len(endpoint) > 1024:
        return False
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        return False
    return (host in ("fcm.googleapis.com", "android.googleapis.com", "web.push.apple.com")
            or host.endswith(".push.services.mozilla.com") or host.endswith(".notify.windows.com"))


def decimal(value, digits):
    return f"{value:.{digits}f}".replace(".", ",")


def rain_title(amount, branch):
    return RAIN_TITLES["heavy" if amount >= LEVELS["strong"][branch] else "rain"]


def quiet(now):
    hour = now.astimezone(VIETNAM).hour
    start, end = QUIET_HOURS
    return hour >= start or hour < end


def forecast_interval(period):
    start = datetime.fromisoformat(period["start_utc"]).astimezone(VIETNAM)
    end = datetime.fromisoformat(period["end_utc"]).astimezone(VIETNAM)
    if start.date() == end.date():
        return f"{start:%H:%M}–{end:%H:%M} ngày {end:%d/%m}"
    return f"từ {start:%H:%M %d/%m} đến {end:%H:%M %d/%m}"


def ward_values(period):
    if period.get("mode", "missing") == "missing":
        return {}
    return {row["code"]: row["rainfall_mm"] for row in period.get("rows", ())
            if isinstance(row.get("rainfall_mm"), (int, float))}


def places(record, now, branch):
    """Home first, then the current ward when it is recent and different."""
    chosen = [("home", record["home"])] if record.get("home") else []
    seen = record.get("here_utc")
    if (record.get("here") and record["here"] != record.get("home") and seen
            and now - datetime.fromisoformat(seen) <= HERE_FRESH[branch]):
        chosen.append(("here", record["here"]))
    return chosen


def plan_alerts(snapshot, record, names, now):
    """Return the rain alerts this subscriber should receive for the snapshot, newest data only."""
    if quiet(now):
        return []
    limits = LEVELS.get(record.get("level"), LEVELS["strong"])
    periods = {period["key"]: period for period in snapshot.get("periods", ())}
    alerts = []
    day_start = now.astimezone(VIETNAM).replace(hour=19, minute=0, second=0, microsecond=0)
    day = next((period for key, period in periods.items() if key.startswith("d") and
                datetime.fromisoformat(period["start_utc"]) == day_start), None)
    if record.get("daily") and day:
        values = ward_values(day)
        for place, code in places(record, now, "daily"):
            amount = values.get(code)
            if amount is None or amount < limits["daily"]:
                continue
            name = names.get(code, code)
            alerts.append(dict(
                branch="daily", key=f"d1|{day['end_utc']}|{code}", code=code,
                title=rain_title(amount, "daily"),
                body=f"{name}, {forecast_interval(day)}. Dự báo khoảng {decimal(amount, 0)} mm.",
                url=f"/?lead={day['key']}", tag=f"daily-{place}"))
    hours = [periods[f"h{step}"] for step in range(1, 7) if f"h{step}" in periods]
    if record.get("hourly") and hours:
        for place, code in places(record, now, "hourly"):
            series = [(period, ward_values(period).get(code)) for period in hours]
            wet = [(period, amount) for period, amount in series if amount is not None and amount >= limits["hourly"]]
            if not wet:
                continue
            first, amount = wet[0]
            peak = max(value for _, value in wet)
            name = names.get(code, code)
            later = f", cao nhất {decimal(peak, 1)} mm/giờ" if peak > amount else ""
            alerts.append(dict(
                branch="hourly", key=f"h|{first.get('issue_utc') or first['start_utc']}|{code}", code=code,
                title=rain_title(amount, "hourly"),
                body=f"{name}, {forecast_interval(first)}. Dự báo khoảng {decimal(amount, 1)} mm{later}.",
                url=f"/?lead={first['key']}", tag=f"hourly-{place}"))
    return alerts


class PushStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = Lock()
        with self.session() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS subscribers (
                    endpoint TEXT PRIMARY KEY, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
                    home TEXT, here TEXT, here_utc TEXT, level TEXT NOT NULL,
                    daily INTEGER NOT NULL, hourly INTEGER NOT NULL,
                    created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sent (
                    endpoint TEXT NOT NULL, key TEXT NOT NULL, code TEXT, branch TEXT, sent_utc TEXT NOT NULL,
                    PRIMARY KEY (endpoint, key));
                CREATE TABLE IF NOT EXISTS broadcasts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
                    ward TEXT, author TEXT, created_utc TEXT NOT NULL,
                    recipients INTEGER NOT NULL DEFAULT 0, delivered INTEGER NOT NULL DEFAULT 0,
                    failed INTEGER NOT NULL DEFAULT 0, finished_utc TEXT);
            """)

    @contextmanager
    def session(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    def run(self, sql, params=()):
        with self.session() as db:
            db.execute(sql, params)

    def rows(self, sql, params=()):
        with self.session() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def get(self, endpoint):
        found = self.rows("SELECT * FROM subscribers WHERE endpoint=?", (endpoint,))
        return found[0] if found else None

    def save(self, record, now):
        with self.session() as db:
            exists = db.execute("SELECT 1 FROM subscribers WHERE endpoint=?", (record["endpoint"],)).fetchone()
            if not exists and db.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] >= MAX_SUBSCRIBERS:
                raise OverflowError("subscriber_limit")
            stamp = now.isoformat()
            db.execute("""
                INSERT INTO subscribers(endpoint, p256dh, auth, home, here, here_utc, level, daily, hourly,
                                        created_utc, updated_utc)
                VALUES (:endpoint, :p256dh, :auth, :home, :here, :here_utc, :level, :daily, :hourly, :stamp, :stamp)
                ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth,
                    home=excluded.home, here=excluded.here, here_utc=excluded.here_utc, level=excluded.level,
                    daily=excluded.daily, hourly=excluded.hourly, updated_utc=excluded.updated_utc
            """, dict(record, stamp=stamp))

    def remove(self, endpoint):
        with self.session() as db:
            db.execute("DELETE FROM sent WHERE endpoint=?", (endpoint,))
            return db.execute("DELETE FROM subscribers WHERE endpoint=?", (endpoint,)).rowcount

    def subscribers(self, ward=None):
        if ward:
            return self.rows("SELECT * FROM subscribers WHERE home=? OR here=?", (ward, ward))
        return self.rows("SELECT * FROM subscribers")

    def was_sent(self, endpoint, key):
        return bool(self.rows("SELECT 1 FROM sent WHERE endpoint=? AND key=?", (endpoint, key)))

    def recent_hourly(self, endpoint, code, since):
        return bool(self.rows("SELECT 1 FROM sent WHERE endpoint=? AND code=? AND branch='hourly' AND sent_utc>=?",
                              (endpoint, code, since.isoformat())))

    def mark(self, endpoint, alert, now):
        self.run("INSERT OR IGNORE INTO sent(endpoint, key, code, branch, sent_utc) VALUES (?, ?, ?, ?, ?)",
                 (endpoint, alert["key"], alert.get("code"), alert.get("branch"), now.isoformat()))

    def prune(self, now):
        self.run("DELETE FROM sent WHERE sent_utc<?", ((now - timedelta(days=14)).isoformat(),))

    def start_broadcast(self, title, body, ward, author, recipients, now):
        with self.session() as db:
            return db.execute("INSERT INTO broadcasts(title, body, ward, author, created_utc, recipients) "
                              "VALUES (?, ?, ?, ?, ?, ?)",
                              (title, body, ward, author, now.isoformat(), recipients)).lastrowid

    def finish_broadcast(self, identifier, delivered, failed, now):
        self.run("UPDATE broadcasts SET delivered=?, failed=?, finished_utc=? WHERE id=?",
                 (delivered, failed, now.isoformat(), identifier))

    def summary(self):
        counts = self.rows("""
            SELECT COUNT(*) AS subscribers, COALESCE(SUM(daily), 0) AS daily, COALESCE(SUM(hourly), 0) AS hourly,
                   COALESCE(SUM(here IS NOT NULL), 0) AS with_location FROM subscribers""")[0]
        homes = self.rows("SELECT home AS code, COUNT(*) AS subscribers FROM subscribers WHERE home IS NOT NULL "
                          "GROUP BY home ORDER BY subscribers DESC, home LIMIT 10")
        history = self.rows("SELECT id, title, body, ward, author, created_utc, recipients, delivered, failed, "
                            "finished_utc FROM broadcasts ORDER BY id DESC LIMIT 10")
        return dict(counts, top_homes=homes, broadcasts=history)


def load_keys(path):
    """Read the server's VAPID key pair, creating it once. Changing it would cancel every subscription."""
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid02

    path = Path(path)
    if path.is_file():
        saved = json.loads(path.read_text(encoding="utf-8"))
        vapid = Vapid02.from_pem(saved["private_pem"].encode("ascii"))
    else:
        vapid = Vapid02()
        vapid.generate_keys()
        temporary = path.with_suffix(".tmp")
        pem = vapid.private_pem().decode("ascii")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(dict(private_pem=pem, created_utc=utcnow().isoformat()), handle)
        os.replace(temporary, path)
    public = vapid.public_key.public_bytes(serialization.Encoding.X962,
                                           serialization.PublicFormat.UncompressedPoint)
    return vapid, b64url(public)


def webpush_sender(vapid, contact):
    from pywebpush import WebPushException, webpush

    def send(record, payload, ttl, urgency):
        info = dict(endpoint=record["endpoint"], keys=dict(p256dh=record["p256dh"], auth=record["auth"]))
        try:
            webpush(info, json.dumps(payload, ensure_ascii=False), vapid_private_key=vapid,
                    vapid_claims={"sub": contact}, ttl=ttl, timeout=10, headers={"Urgency": urgency})
            return "sent"
        except WebPushException as error:
            status = getattr(error.response, "status_code", None)
            return "gone" if status in (404, 410) else "failed"
    return send


class PushService:
    def __init__(self, state, boundaries, hourly, contact, sender=None, public_key=None, clock=utcnow):
        self.state = Path(state)
        self.boundaries = Path(boundaries)
        self.hourly = Path(hourly)
        self.clock = clock
        self.store = PushStore(self.state / "push_subscriptions.sqlite")
        self.public_key = public_key
        self.send = sender
        self.reason = None
        if sender is None:
            try:
                vapid, self.public_key = load_keys(self.state / "push_vapid.json")
                self.send = webpush_sender(vapid, contact)
            except ImportError:
                self.reason = "Cài pywebpush (demo/station_map/requirements-push.txt) để bật thông báo đẩy."
            except (OSError, ValueError, KeyError) as error:
                self.reason = f"Không đọc được khóa thông báo ({type(error).__name__})."
        self.writes = []
        self.tests = {}
        self.guard = Lock()
        self.wards = None
        self.lite = None

    @property
    def enabled(self):
        return self.send is not None and self.public_key is not None

    def config(self):
        return dict(enabled=self.enabled, public_key=self.public_key if self.enabled else None,
                    levels=LEVELS, quiet_hours=list(QUIET_HOURS))

    def names(self):
        if self.wards is None:
            features = json.loads(self.boundaries.read_bytes())["features"]
            self.wards = {str(item["properties"]["code"]): str(item["properties"]["name"]) for item in features}
        return self.wards

    def lite_wards(self):
        """Simplified ward outlines (about 50 m) so the phone can find its ward without sending coordinates."""
        if self.lite is None:
            from shapely.geometry import mapping, shape

            areas = []
            for item in json.loads(self.boundaries.read_bytes())["features"]:
                geometry = shape(item["geometry"]).simplify(0.0005, preserve_topology=True)
                polygons = mapping(geometry)["coordinates"]
                if geometry.geom_type == "Polygon":
                    polygons = [polygons]
                rings = [[[[round(x, 4), round(y, 4)] for x, y in ring] for ring in polygon] for polygon in polygons]
                areas.append(dict(code=str(item["properties"]["code"]), name=str(item["properties"]["name"]),
                                  polygons=rings))
            areas.sort(key=lambda area: area["name"])
            self.lite = json.dumps(dict(version=1, areas=areas), ensure_ascii=False,
                                   separators=(",", ":")).encode("utf-8")
        return self.lite

    def allow_write(self):
        with self.guard:
            now = time.monotonic()
            self.writes = [stamp for stamp in self.writes if now - stamp < 60]
            if len(self.writes) >= WRITES_PER_MINUTE:
                return False
            self.writes.append(now)
            return True

    def parse(self, body):
        subscription = body.get("subscription")
        if not isinstance(subscription, dict) or not isinstance(subscription.get("keys"), dict):
            raise ValueError("invalid_subscription")
        endpoint = subscription.get("endpoint")
        if not push_host_allowed(endpoint):
            raise ValueError("unsupported_push_service")
        p256dh, auth = subscription["keys"].get("p256dh"), subscription["keys"].get("auth")
        public, secret = unb64url(p256dh), unb64url(auth)
        if len(public) != 65 or public[0] != 4 or len(secret) != 16:
            raise ValueError("invalid_subscription")
        codes = self.names()
        home, here = body.get("home"), body.get("here")
        for code in (home, here):
            if code is not None and code not in codes:
                raise ValueError("unknown_ward")
        level = body.get("level", "strong")
        daily, hourly = body.get("daily", True), body.get("hourly", True)
        if level not in LEVELS or type(daily) is not bool or type(hourly) is not bool:
            raise ValueError("invalid_request")
        now = self.clock()
        previous = self.store.get(endpoint) or {}
        here_utc = now.isoformat() if here and body.get("here_updated") else previous.get("here_utc")
        if here and previous.get("here") != here and not body.get("here_updated"):
            here_utc = None
        return dict(endpoint=endpoint, p256dh=p256dh, auth=auth, home=home, here=here,
                    here_utc=here_utc if here else None, level=level, daily=int(daily), hourly=int(hourly))

    def subscribe(self, body):
        record = self.parse(body)
        self.store.save(record, self.clock())
        return self.public_record(self.store.get(record["endpoint"]))

    def public_record(self, record):
        names = self.names()
        return dict(home=record["home"], here=record["here"], here_utc=record["here_utc"],
                    home_name=names.get(record["home"]), here_name=names.get(record["here"]),
                    level=record["level"], daily=bool(record["daily"]), hourly=bool(record["hourly"]))

    def unsubscribe(self, body):
        endpoint = body.get("endpoint")
        if not push_host_allowed(endpoint):
            raise ValueError("invalid_request")
        self.store.remove(endpoint)

    def deliver(self, record, payload, ttl, urgency="normal"):
        try:
            result = self.send(record, payload, ttl, urgency)
        except Exception as error:  # A network or library failure must not stop the other deliveries.
            logging.warning("Push delivery failed (%s)", type(error).__name__)
            result = "failed"
        if result == "gone":
            self.store.remove(record["endpoint"])
        return result == "sent"

    def test(self, body):
        endpoint = body.get("endpoint")
        record = self.store.get(endpoint) if push_host_allowed(endpoint) else None
        if record is None:
            raise LookupError("not_subscribed")
        with self.guard:
            now = time.monotonic()
            if now - self.tests.get(endpoint, -TEST_COOLDOWN) < TEST_COOLDOWN:
                return False
            self.tests[endpoint] = now
        names = self.names()
        where = names.get(record["home"]) or names.get(record["here"]) or "chưa chọn xã, phường"
        return self.deliver(record, dict(
            title="Đã bật thông báo mưa", tag="test", url="/",
            body=f"Bạn sẽ nhận dự báo cho {where} khi mưa đạt mức đã chọn."), TTL["test"])

    def broadcast(self, title, body, ward, author, background=True):
        if not isinstance(title, str) or not isinstance(body, str):
            raise ValueError("invalid_request")
        title, body = " ".join(title.split()), body.strip()
        if not 1 <= len(title) <= TITLE_LIMIT or not 1 <= len(body) <= BODY_LIMIT:
            raise ValueError("invalid_length")
        if ward is not None and ward not in self.names():
            raise ValueError("unknown_ward")
        targets = self.store.subscribers(ward)
        return self.queue_broadcast(title, body, ward, author, targets, background=background)

    def rain_alert(self, level, wards, forecast_at, author, *, preview=False, background=True):
        if not isinstance(level, str) or level not in RAIN_TITLES:
            raise ValueError("unknown_level")
        names = self.names()
        if (not isinstance(wards, list) or not wards or len(wards) > len(names)
                or any(not isinstance(code, str) or code not in names for code in wards)):
            raise ValueError("unknown_ward")
        selected = set(wards)
        now = self.clock()
        try:
            moment = datetime.fromisoformat(forecast_at)
            if moment.tzinfo is None or moment <= now:
                raise ValueError
            moment = moment.astimezone(VIETNAM)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("invalid_forecast_time") from None
        time_label = f"{moment.hour} giờ" if moment.minute == 0 else moment.strftime("%H:%M")
        forecast_label = f"{time_label} ngày {moment:%d/%m/%Y}"
        targets = []
        location_by_endpoint = {}
        for record in self.store.subscribers():
            match = next((code for _, code in places(record, now, "hourly") if code in selected), None)
            if match:
                targets.append(record)
                location_by_endpoint[record["endpoint"]] = match
        if preview:
            return dict(recipients=len(targets), wards=len(selected), forecast_label=forecast_label)
        if not targets:
            raise ValueError("no_recipients")
        title = RAIN_TITLES[level]
        body = f"Dự kiến khoảng {forecast_label}."
        ward = next(iter(selected)) if len(selected) == 1 else json.dumps(sorted(selected))

        def payload_for(record, identifier):
            code = location_by_endpoint[record["endpoint"]]
            return dict(title=title, body=f"{names[code]}, khoảng {forecast_label}."[:BODY_LIMIT],
                        url="/?" + urlencode({"area": code}), tag=f"manual-rain-{identifier}")

        return self.queue_broadcast(title, body, ward, author, targets,
                                    payload_for=payload_for, background=background, ttl=TTL["hourly"])

    def queue_broadcast(self, title, body, ward, author, targets, *, payload_for=None,
                        background=True, ttl=TTL["broadcast"]):
        identifier = self.store.start_broadcast(title, body, ward, author, len(targets), self.clock())

        def run():
            delivered = failed = 0
            payload = dict(title=title, body=body, url="/", tag=f"admin-{identifier}")
            for record in targets:
                if self.deliver(record, payload_for(record, identifier) if payload_for else payload, ttl):
                    delivered += 1
                else:
                    failed += 1
            self.store.finish_broadcast(identifier, delivered, failed, self.clock())

        if background:
            Thread(target=run, name="pbl6-push-broadcast", daemon=True).start()
        else:
            run()
        return dict(id=identifier, recipients=len(targets))

    def snapshot(self, now):
        from demo.station_map_public_snapshot import build_snapshot

        return build_snapshot(self.hourly, now, self.boundaries, prefer_current_m5=False)

    def dispatch(self, snapshot=None):
        """Send each subscriber the rain alerts they have not had yet for the current forecasts."""
        now = self.clock()
        if quiet(now):
            return 0
        snapshot = snapshot or self.snapshot(now)
        names = self.names()
        sent = 0
        for record in self.store.subscribers():
            for alert in plan_alerts(snapshot, record, names, now):
                endpoint = record["endpoint"]
                if self.store.was_sent(endpoint, alert["key"]):
                    continue
                if alert["branch"] == "hourly" and self.store.recent_hourly(endpoint, alert["code"], now - HOURLY_GAP):
                    continue
                payload = {key: alert[key] for key in ("title", "body", "url", "tag")}
                if self.deliver(record, payload, TTL[alert["branch"]], "high" if alert["branch"] == "hourly" else "normal"):
                    self.store.mark(endpoint, alert, now)
                    sent += 1
                elif self.store.get(endpoint) is None:
                    break
        self.store.prune(now)
        return sent

    def watch(self, stop):
        last_error = None
        while not stop.wait(DISPATCH_EVERY):
            if not self.enabled:
                continue
            try:
                self.dispatch()
                last_error = None
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
                # Missing forecasts repeat every few minutes; report each new problem once.
                if type(error).__name__ != last_error:
                    logging.warning("Cannot prepare rain alerts: %s", type(error).__name__)
                last_error = type(error).__name__

    def admin(self):
        names = self.names()
        summary = self.store.summary()
        for item in summary["top_homes"]:
            item["name"] = names.get(item["code"], item["code"])
        for item in summary["broadcasts"]:
            ward = item["ward"]
            codes = json.loads(ward) if ward and ward.startswith("[") else [ward] if ward else []
            item["ward_name"] = ", ".join(names.get(code, code) for code in codes) or None
        reach = {code: 0 for code in names}
        now = self.clock()
        for record in self.store.subscribers():
            for _, code in places(record, now, "hourly"):
                if code in reach:
                    reach[code] += 1
        return dict(summary, enabled=self.enabled, reason=self.reason,
                    wards=[dict(code=code, name=name, recipients=reach[code])
                           for code, name in sorted(names.items(), key=lambda pair: pair[1])])
