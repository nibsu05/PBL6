from datetime import datetime, timedelta, timezone
from email.message import Message
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from demo.station_map import MapHandler
from demo.station_map_access import CloudflareAccess

try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
except ImportError:
    jwt = None


HOST = "www.dut2315-dubaoluongmua.click"
AUD = "1" * 64


@unittest.skipIf(jwt is None, "Install the optional Cloudflare Access dependencies")
class SignedAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.access = CloudflareAccess(HOST, "pbl6", AUD)
        self.access.keys = Mock()
        self.access.keys.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.key.public_key())

    def token(self, **changes):
        now = datetime.now(timezone.utc)
        claims = dict(iss=self.access.issuer, aud=[AUD], iat=now, exp=now + timedelta(minutes=5),
                      sub="example-subject", email="member@example.org", type="app")
        claims.update(changes)
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": "test-key"})

    def request(self, host, token=None, fetch_site="same-origin"):
        handler = MapHandler.__new__(MapHandler)
        handler.server = SimpleNamespace(server_port=8766, remote_access=self.access)
        handler.headers = Message()
        handler.headers["Host"] = host
        handler.headers["Sec-Fetch-Site"] = fetch_site
        if token is not None:
            handler.headers["Cf-Access-Jwt-Assertion"] = token
        return handler

    def test_only_valid_application_token_authorizes_public_hostname(self):
        self.assertEqual(self.request(HOST, self.token()).request_origin(), f"https://{HOST}")
        self.assertIsNone(self.request(HOST).request_origin())
        self.assertIsNone(self.request(HOST, self.token(aud=["2" * 64])).request_origin())
        self.assertIsNone(self.request(HOST, self.token(iss="https://other.cloudflareaccess.com")).request_origin())
        self.assertIsNone(self.request(HOST, self.token(type="org")).request_origin())
        self.assertIsNone(self.request(HOST, self.token(exp=0)).request_origin())
        self.assertIsNone(self.request(HOST, self.token(), fetch_site="cross-site").request_origin())
        self.assertIsNone(self.request("other.example.com", self.token()).request_origin())

    def test_local_access_keeps_its_origin_without_public_token(self):
        local = self.request("127.0.0.1:8766")
        self.assertEqual(local.request_origin(), "http://127.0.0.1:8766")
        self.access.keys.get_signing_key_from_jwt.assert_not_called()

    def test_duplicate_host_or_token_is_rejected(self):
        remote = self.request(HOST, self.token())
        remote.headers["Cf-Access-Jwt-Assertion"] = self.token()
        self.assertIsNone(remote.request_origin())
        local = self.request("127.0.0.1:8766")
        local.headers["Host"] = HOST
        self.assertIsNone(local.request_origin())


class PublicWardHostTest(unittest.TestCase):
    def test_public_map_hides_station_endpoints_and_keeps_admin_protected(self):
        with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), MapHandler) as server:
            server.ward_hosts = {HOST}
            server.accounts = SimpleNamespace(session_user=lambda cookie: "admin" if cookie else None)
            server.data_update = SimpleNamespace(state=Path(folder))
            bundle = Path(folder) / "public_update"
            bundle.mkdir()
            (bundle / "pbl6-forecast.json").write_text('{"product":"pbl6_ward_forecast"}', encoding="utf-8")
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def request(path, headers=None, method="GET", body=None):
                connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    connection.request(method, path, body, headers={"Host": HOST, **(headers or {})})
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            try:
                code, markup = request("/")
                self.assertEqual(code, 200)
                self.assertIn(b'/published-forecast.js', markup)
                self.assertEqual(request("/pbl6-forecast.json"), (200, b'{"product":"pbl6_ward_forecast"}'))
                for endpoint in ("/api/forecast", "/api/short-range", "/api/nowcast-replay",
                                 "/api/rain-history", "/api/admin/data-update", "/api/admin/public-snapshot"):
                    with self.subTest(endpoint=endpoint):
                        self.assertEqual(request(endpoint)[0], 401)
                self.assertEqual(request("/dashboard")[0], 303)
                shared_link = {"Sec-Fetch-Site": "cross-site", "Cookie": "fixture=session"}
                code, page = request("/?lead=h1", shared_link)
                self.assertEqual(code, 200)
                self.assertIn(b'/published-forecast.js', page)
                self.assertEqual(request("/pbl6-forecast.json", shared_link)[0], 200)
                self.assertEqual(request("/dashboard", shared_link)[0], 303)
                self.assertEqual(request("/api/forecast", shared_link)[0], 403)
                self.assertEqual(request("/api/admin/data-update", shared_link)[0], 403)
                submitted = dict(shared_link, Origin=f"https://{HOST}", **{"Content-Type": "application/json"})
                self.assertEqual(request("/api/admin/data-update", submitted, "POST", "{}")[0], 403)
            finally:
                server.shutdown()
                worker.join(5)


if __name__ == "__main__":
    unittest.main()
