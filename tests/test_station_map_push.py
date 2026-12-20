import base64
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from demo.station_map import WARD_GUEST_ROUTES, MapHandler
from demo.station_map_accounts import Accounts
from demo.station_map_push import PushService, plan_alerts, push_host_allowed


HOST = "www.dut2315-dubaoluongmua.click"
NOON = datetime(2026, 12, 18, 5, tzinfo=timezone.utc)  # 12h Việt Nam
NIGHT = datetime(2026, 12, 18, 16, tzinfo=timezone.utc)  # 23h Việt Nam
NAMES = {"A": "Phường An", "B": "Xã Bình"}


def key(size, first=b""):
    return base64.urlsafe_b64encode(first + b"\x01" * (size - len(first))).rstrip(b"=").decode()


def subscription(name="one"):
    return {"endpoint": f"https://fcm.googleapis.com/fcm/send/{name}",
            "keys": {"p256dh": key(65, b"\x04"), "auth": key(16)}}


def boundaries(folder):
    def square(code, name, x):
        ring = [[x, 0], [x + 1, 0], [x + 1, 1], [x, 1], [x, 0]]
        return {"type": "Feature", "properties": {"code": code, "name": name},
                "geometry": {"type": "Polygon", "coordinates": [ring]}}
    path = Path(folder) / "wards.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection",
                                "features": [square("A", "Phường An", 0), square("B", "Xã Bình", 1)]}))
    return path


def period(key, start, hours, values, issue="2026-12-18T04:00:00+00:00"):
    end = start + timedelta(hours=hours)
    return {"key": key, "hours": hours, "start_utc": start.isoformat(), "end_utc": end.isoformat(),
            "issue_utc": issue, "mode": "prospective",
            "rows": [{"code": code, "rainfall_mm": value} for code, value in values.items()]}


def snapshot(day=None, hours=None):
    periods = []
    if day is not None:
        periods.append(period("d1", datetime(2026, 12, 18, 12, tzinfo=timezone.utc), 24, day))
    for step, values in enumerate(hours or [], start=1):
        periods.append(period(f"h{step}", NOON + timedelta(hours=step - 1), 1, values))
    return {"periods": periods}


def record(**changes):
    value = dict(endpoint=subscription()["endpoint"], home="A", here=None, here_utc=None,
                 level="strong", daily=1, hourly=1)
    value.update(changes)
    return value


class PlanTests(unittest.TestCase):
    def test_only_browser_push_services_are_accepted(self):
        self.assertTrue(push_host_allowed("https://fcm.googleapis.com/fcm/send/x"))
        self.assertTrue(push_host_allowed("https://updates.push.services.mozilla.com/wpush/v2/x"))
        self.assertTrue(push_host_allowed("https://web.push.apple.com/x"))
        for bad in ("http://fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://127.0.0.1/x",
                    "https://evil.example/fcm.googleapis.com", "https://user@fcm.googleapis.com/x", None, 5):
            self.assertFalse(push_host_allowed(bad), bad)

    def test_daily_alert_uses_the_chosen_level(self):
        data = snapshot(day={"A": 30.4, "B": 12.0})
        alert, = plan_alerts(data, record(), NAMES, NOON)
        self.assertEqual(alert["title"], "Thông báo mưa lớn")
        self.assertEqual(alert["body"], "Phường An, từ 19:00 18/12 đến 19:00 19/12. Dự báo khoảng 30 mm.")
        self.assertEqual(alert["url"], "/?lead=d1")
        self.assertEqual(plan_alerts(data, record(home="B"), NAMES, NOON), [])
        light, = plan_alerts(data, record(home="B", level="moderate"), NAMES, NOON)
        self.assertEqual(light["title"], "Thông báo có mưa")
        self.assertTrue(light["body"].startswith("Xã Bình, "))

    def test_current_ward_is_added_only_while_recent(self):
        data = snapshot(day={"A": 40.0, "B": 60.0})
        recent = record(here="B", here_utc=(NOON - timedelta(hours=2)).isoformat())
        alerts = plan_alerts(data, recent, NAMES, NOON)
        self.assertEqual([alert["tag"] for alert in alerts], ["daily-home", "daily-here"])
        self.assertTrue(alerts[1]["body"].startswith("Xã Bình, "))
        stale = record(here="B", here_utc=(NOON - timedelta(hours=30)).isoformat())
        self.assertEqual(len(plan_alerts(data, stale, NAMES, NOON)), 1)
        same = record(here="A", here_utc=NOON.isoformat())
        self.assertEqual(len(plan_alerts(data, same, NAMES, NOON)), 1)

    def test_hourly_alert_names_the_first_wet_hour_and_the_peak(self):
        data = snapshot(hours=[{"A": 0.2}, {"A": 6.0}, {"A": 11.5}, {"A": None}, {"A": 1.0}, {"A": 0.0}])
        alert, = plan_alerts(data, record(daily=0), NAMES, NOON)
        self.assertEqual(alert["title"], "Thông báo mưa lớn")
        self.assertIn("Phường An, 13:00–14:00 ngày 18/12. Dự báo khoảng 6,0 mm", alert["body"])
        self.assertIn("11,5 mm/giờ", alert["body"])
        self.assertEqual(alert["url"], "/?lead=h2")
        self.assertEqual(plan_alerts(data, record(hourly=0), NAMES, NOON), [])

    def test_hourly_time_crossing_midnight_in_vietnam(self):
        data = {"periods": [period("h3", NIGHT, 1, {"B": 1.2})]}
        alert, = plan_alerts(data, record(home="B", level="moderate"), NAMES, NIGHT - timedelta(hours=2))
        self.assertEqual(alert["title"], "Thông báo có mưa")
        self.assertIn("Xã Bình, từ 23:00 18/12 đến 00:00 19/12", alert["body"])

    def test_missing_forecasts_and_quiet_hours_send_nothing(self):
        data = snapshot(day={"A": 80.0})
        data["periods"][0]["mode"] = "missing"
        self.assertEqual(plan_alerts(data, record(), NAMES, NOON), [])
        self.assertEqual(plan_alerts(snapshot(day={"A": 80.0}), record(), NAMES, NIGHT), [])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.now = NOON
        self.outbox = []
        self.result = "sent"
        self.push = PushService(self.folder.name, boundaries(self.folder.name), Path(self.folder.name) / "hourly",
                                "https://example.org", sender=self.send, public_key="key", clock=lambda: self.now)

    def send(self, record, payload, ttl, urgency):
        self.outbox.append((record["endpoint"], payload, ttl, urgency))
        return self.result

    def subscribe(self, **changes):
        body = dict(subscription=subscription(), home="A", daily=True, hourly=True, level="strong")
        body.update(changes)
        return self.push.subscribe(body)

    def test_subscribe_validates_address_keys_and_wards(self):
        saved = self.subscribe(here="B", here_updated=True)
        self.assertEqual((saved["home_name"], saved["here_name"]), ("Phường An", "Xã Bình"))
        self.assertEqual(saved["here_utc"], NOON.isoformat())
        broken = subscription()
        broken["keys"]["auth"] = key(15)
        bad = [dict(subscription=dict(subscription(), endpoint="https://example.org/x")),
               dict(subscription=broken), dict(subscription=subscription(), home="Z"),
               dict(subscription=subscription(), level="all"), dict(subscription=subscription(), daily="yes")]
        for body in bad:
            with self.assertRaises(ValueError):
                self.push.subscribe(body)

    def test_current_ward_time_is_kept_only_for_a_fresh_report(self):
        self.subscribe(here="B", here_updated=True)
        self.now = NOON + timedelta(hours=1)
        self.assertEqual(self.subscribe(here="B")["here_utc"], NOON.isoformat())
        self.assertIsNone(self.subscribe(here="A")["here_utc"])

    def test_dispatch_sends_each_alert_once(self):
        self.subscribe()
        data = snapshot(day={"A": 55.0})
        self.assertEqual(self.push.dispatch(data), 1)
        self.assertEqual(self.push.dispatch(data), 0)
        endpoint, payload, ttl, _ = self.outbox[0]
        self.assertEqual(payload["title"], "Thông báo mưa lớn")
        self.assertEqual(ttl, 6 * 3600)
        self.now = NIGHT
        self.assertEqual(self.push.dispatch(snapshot(day={"A": 90.0})), 0)

    def test_hourly_alerts_wait_three_hours_for_the_same_ward(self):
        self.subscribe(daily=False)
        self.assertEqual(self.push.dispatch(snapshot(hours=[{"A": 7.0}])), 1)
        later = snapshot(hours=[{"A": 7.0}])
        later["periods"][0]["issue_utc"] = "2026-12-18T05:00:00+00:00"
        self.now = NOON + timedelta(hours=1)
        self.assertEqual(self.push.dispatch(later), 0)
        self.now = NOON + timedelta(hours=3, minutes=1)
        self.assertEqual(self.push.dispatch(later), 1)

    def test_expired_addresses_are_removed(self):
        self.subscribe()
        self.result = "gone"
        self.assertEqual(self.push.dispatch(snapshot(day={"A": 55.0})), 0)
        self.assertEqual(self.push.store.subscribers(), [])

    def test_broadcast_reaches_all_or_one_ward(self):
        self.subscribe()
        self.subscribe(subscription=subscription("two"), home="B")
        self.assertEqual(self.push.broadcast("Bảo trì", "Tối nay máy chủ nghỉ 1 giờ.", None, "admin", False)["recipients"], 2)
        self.assertEqual(self.push.broadcast("Mưa lớn", "Theo dõi tin chính thức.", "B", "admin", False)["recipients"], 1)
        history = self.push.admin()["broadcasts"]
        self.assertEqual([(item["delivered"], item["ward_name"]) for item in history], [(1, "Xã Bình"), (2, None)])
        with self.assertRaises(ValueError):
            self.push.broadcast("x" * 61, "body", None, "admin", False)

    def test_manual_rain_previews_and_deduplicates_devices_in_selected_wards(self):
        self.subscribe(subscription=subscription("stale"), home=None, here="A", here_updated=True)
        self.now = NOON + timedelta(hours=7)
        self.subscribe(here="B", here_updated=True)
        self.subscribe(subscription=subscription("second"), home="B")
        at = "2026-12-19T13:00+07:00"
        preview = self.push.rain_alert("heavy", ["A", "B"], at, "admin", preview=True)
        self.assertEqual(preview, {"recipients": 2, "wards": 2, "forecast_label": "13 giờ ngày 19/12/2026"})
        self.assertFalse(self.outbox)
        self.assertFalse(self.push.admin()["broadcasts"])
        sent = self.push.rain_alert("heavy", ["A", "B"], at, "admin", background=False)
        self.assertEqual(sent["recipients"], 2)
        self.assertEqual(len(self.outbox), 2)
        self.assertEqual({message[1]["url"] for message in self.outbox}, {"/?area=A", "/?area=B"})
        self.assertTrue(all(message[1]["title"] == "Thông báo mưa lớn" for message in self.outbox))
        self.assertEqual({message[1]["body"] for message in self.outbox},
                         {"Phường An, khoảng 13 giờ ngày 19/12/2026.", "Xã Bình, khoảng 13 giờ ngày 19/12/2026."})
        with self.assertRaisesRegex(ValueError, "invalid_forecast_time"):
            self.push.rain_alert("rain", ["A"], "2026-12-19T13:00", "admin", preview=True)
        self.assertEqual(self.push.admin()["broadcasts"][0]["recipients"], 2)

    def test_rain_alert_time_is_converted_to_vietnam_time(self):
        self.subscribe()
        self.push.rain_alert("rain", ["A"], "2026-12-18T06:30Z", "admin", background=False)
        payload = self.outbox[0][1]
        self.assertEqual(payload["title"], "Thông báo có mưa")
        self.assertEqual(payload["body"], "Phường An, khoảng 13:30 ngày 18/12/2026.")
        with self.assertRaisesRegex(ValueError, "invalid_forecast_time"):
            self.push.rain_alert("rain", ["A"], NOON.isoformat(), "admin")

    def test_test_message_is_rate_limited(self):
        self.subscribe()
        self.assertTrue(self.push.test({"endpoint": subscription()["endpoint"]}))
        self.assertFalse(self.push.test({"endpoint": subscription()["endpoint"]}))
        with self.assertRaises(LookupError):
            self.push.test({"endpoint": subscription("other")["endpoint"]})

    def test_lite_wards_keep_codes_names_and_rings(self):
        areas = json.loads(self.push.lite_wards())["areas"]
        self.assertEqual([(area["code"], area["name"]) for area in areas], [("A", "Phường An"), ("B", "Xã Bình")])
        self.assertEqual(areas[0]["polygons"][0][0][0], [0, 0])


class HttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MapHandler)
        self.addCleanup(self.server.server_close)
        self.server.remote_access = None
        self.server.ward_hosts = frozenset({HOST})
        self.server.accounts = Accounts(Path(folder.name) / "accounts.sqlite")
        self.sent = []
        self.server.push = PushService(folder.name, boundaries(folder.name), Path(folder.name) / "hourly",
                                       "https://example.org", sender=lambda *args: self.sent.append(args) or "sent",
                                       public_key="public-key")
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, origin=f"https://{HOST}", cookie=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = {"Host": HOST, "Sec-Fetch-Site": "same-origin"}
        if cookie:
            headers["Cookie"] = cookie
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers.update({"Content-Type": "application/json", "Origin": origin})
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = json.loads(response.read() or b"{}")
        connection.close()
        return response.status, data

    def test_admin_preview_uses_ward_and_level_without_sending(self):
        cookie = self.server.accounts.register("qa-admin", "Pbl6-Local-Test-2026!").split(";", 1)[0]
        self.server.push.subscribe({"subscription": subscription(), "home": "A"})
        forecast = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="minutes")
        status, result = self.request("POST", "/api/admin/push/broadcast",
                                      {"level": "rain", "wards": ["A"], "forecast_at": forecast, "preview": True},
                                      cookie=cookie)
        self.assertEqual((status, result["recipients"]), (200, 1))
        self.assertFalse(self.sent)
        status, _ = self.request("POST", "/api/admin/push/broadcast",
                                 {"title": "sample", "body": "sample", "ward": "A"}, cookie=cookie)
        self.assertEqual(status, 400)

    def test_guests_can_subscribe_on_the_public_site(self):
        self.assertTrue({"/push/config", "/push/wards"} <= WARD_GUEST_ROUTES)
        status, config = self.request("GET", "/push/config")
        self.assertEqual((status, config["enabled"], config["public_key"]), (200, True, "public-key"))
        status, wards = self.request("GET", "/push/wards")
        self.assertEqual((status, len(wards["areas"])), (200, 2))
        status, saved = self.request("POST", "/push/subscribe", {"subscription": subscription(), "home": "B"})
        self.assertEqual((status, saved["home_name"]), (200, "Xã Bình"))
        status, _ = self.request("POST", "/push/test", {"endpoint": subscription()["endpoint"]})
        self.assertEqual((status, len(self.sent)), (200, 1))
        status, _ = self.request("POST", "/push/unsubscribe", {"endpoint": subscription()["endpoint"]})
        self.assertEqual((status, self.server.push.store.subscribers()), (200, []))

    def test_other_sites_and_guests_cannot_send(self):
        status, _ = self.request("POST", "/push/subscribe", {"subscription": subscription()}, origin="https://evil.example")
        self.assertEqual(status, 403)
        status, _ = self.request("POST", "/api/admin/push/broadcast", {"title": "x", "body": "y"})
        self.assertEqual(status, 401)
        status, _ = self.request("GET", "/api/admin/push")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
