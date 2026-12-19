from email.message import Message
import json
from types import SimpleNamespace
import unittest

from demo.station_map import MOBILE_ROUTES, ROUTES, WARD_GUEST_ROUTES, MapHandler, map_page


HOST = "www.dut2315-dubaoluongmua.click"


class MobileLayerTests(unittest.TestCase):
    def test_every_mobile_file_exists_and_is_public(self):
        for path, (file, _) in MOBILE_ROUTES.items():
            self.assertTrue(file.is_file(), path)
            self.assertIn(path, ROUTES)
            self.assertIn(path, WARD_GUEST_ROUTES)

    def test_manifest_icons_are_served_and_installable(self):
        manifest = json.loads(MOBILE_ROUTES['/manifest.webmanifest'][0].read_bytes())
        self.assertEqual((manifest['display'], manifest['scope']), ('standalone', '/'))
        self.assertTrue(manifest['start_url'].startswith('/'))
        sizes = {icon['sizes'] for icon in manifest['icons']}
        self.assertTrue({'192x192', '512x512'} <= sizes)
        self.assertIn('maskable', {icon['purpose'] for icon in manifest['icons']})
        for icon in manifest['icons']:
            self.assertIn(icon['src'], MOBILE_ROUTES)

    def test_page_adds_one_phone_layer_and_keeps_the_map(self):
        for public in (False, True):
            page = map_page(public).decode('utf-8')
            for part in ('id="m-nav"', 'id="m-splash"', 'id="m-alerts"', 'rel="manifest"', '/mobile/mobile.js',
                         '/mobile/alerts.js', 'id="map"', '/map.js"'):
                self.assertEqual(page.count(part), 1, (public, part))
            self.assertEqual(page.count('/published-forecast.js'), int(public))

    def test_public_guests_reach_mobile_files_without_signing_in(self):
        handler = MapHandler.__new__(MapHandler)
        handler.server = SimpleNamespace(server_port=8766, remote_access=None, ward_hosts=frozenset({HOST}))
        handler.headers = Message()
        handler.headers['Host'] = HOST
        handler.headers['Sec-Fetch-Site'] = 'same-origin'
        self.assertEqual(handler.request_origin(public_read='/sw.js' in WARD_GUEST_ROUTES), f'https://{HOST}')

    def test_service_worker_never_caches_forecasts(self):
        worker = MOBILE_ROUTES['/sw.js'][0].read_text(encoding='utf-8')
        self.assertIn('event.request.mode !== "navigate"', worker)
        for data in ('pbl6-forecast.json', '/api/'):
            self.assertNotIn(data, worker)
        # Notification clicks may only open pages on this site.
        self.assertIn('url.origin === self.location.origin ? url.href', worker)


if __name__ == '__main__':
    unittest.main()
