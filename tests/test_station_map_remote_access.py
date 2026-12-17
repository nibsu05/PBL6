from datetime import datetime, timedelta, timezone
from email.message import Message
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


if __name__ == "__main__":
    unittest.main()
