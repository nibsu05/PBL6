"""Loopback rainfall app with optional signed Cloudflare Access for remote viewers."""

import argparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import sys
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from demo.station_map_accounts import AccountExists, Accounts
from demo.station_map_forecast import export_period, station_forecasts
from demo.station_map_live import timestamp
from demo.station_map_nowcast import REPLAY, nowcast_replay
from demo.station_map_push import PushService
from demo.station_map_rain_history import rain_history
from demo.station_map_status import SourceMonitor, available_forecasts, export_csv, forecast_payload, verification_payload
from demo.station_map_update import MapUpdate


STATIC = Path(__file__).with_name('station_map')
STATE = ROOT / 'data' / 'operational' / 'station_map_web'
WARD_BOUNDARIES = ROOT / 'data' / 'operational' / 'station_map_areas' / 'wards-48.geojson'
ROUTES = {
    '/': (STATIC / 'index.html', 'text/html; charset=utf-8'),
    '/login': (STATIC / 'login.html', 'text/html; charset=utf-8'),
    '/dashboard': (STATIC / 'dashboard.html', 'text/html; charset=utf-8'),
    '/map.css': (STATIC / 'map.css', 'text/css; charset=utf-8'),
    '/explore.css': (STATIC / 'explore.css', 'text/css; charset=utf-8'),
    '/areas.css': (STATIC / 'areas.css', 'text/css; charset=utf-8'),
    '/map.js': (STATIC / 'map.js', 'application/javascript; charset=utf-8'),
    '/timeline.js': (STATIC / 'timeline.js', 'application/javascript; charset=utf-8'),
    '/published-forecast.js': (STATIC / 'published-forecast.js', 'application/javascript; charset=utf-8'),
    '/areas.js': (STATIC / 'areas.js', 'application/javascript; charset=utf-8'),
    '/api/areas': (WARD_BOUNDARIES, 'application/geo+json; charset=utf-8'),
    '/api/area-outline': (WARD_BOUNDARIES.with_name('danang-outline.geojson'), 'application/geo+json; charset=utf-8'),
    '/wards.json': (WARD_BOUNDARIES, 'application/geo+json; charset=utf-8'),
    '/outline.json': (WARD_BOUNDARIES.with_name('danang-outline.geojson'), 'application/geo+json; charset=utf-8'),
    '/portal.css': (STATIC / 'portal.css', 'text/css; charset=utf-8'),
    '/portal.js': (STATIC / 'portal.js', 'application/javascript; charset=utf-8'),
    '/dashboard.js': (STATIC / 'dashboard.js', 'application/javascript; charset=utf-8'),
    '/push-admin.js': (STATIC / 'push-admin.js', 'application/javascript; charset=utf-8'),
}
MOBILE = STATIC / 'mobile'
MOBILE_ROUTES = {
    '/manifest.webmanifest': (MOBILE / 'manifest.webmanifest', 'application/manifest+json; charset=utf-8'),
    '/sw.js': (MOBILE / 'sw.js', 'application/javascript; charset=utf-8'),
    '/mobile/mobile.css': (MOBILE / 'mobile.css', 'text/css; charset=utf-8'),
    '/mobile/mobile.js': (MOBILE / 'mobile.js', 'application/javascript; charset=utf-8'),
    '/mobile/alerts.js': (MOBILE / 'alerts.js', 'application/javascript; charset=utf-8'),
    '/mobile/offline.html': (MOBILE / 'offline.html', 'text/html; charset=utf-8'),
    **{f'/mobile/{name}': (MOBILE / name, 'image/png')
       for name in ('icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'apple-touch-icon.png', 'badge-96.png')},
}
ROUTES.update(MOBILE_ROUTES)
MEMBER_APIS = ('/api/status', '/api/verification', '/api/export.csv', '/api/export-forecast.csv',
               '/api/admin/alerts', '/api/admin/run-stations', '/api/admin/data-update', '/api/admin/public-snapshot',
               '/api/admin/push')
AUTH_COMMANDS = ('/api/account/setup', '/api/account/login', '/api/account/logout')
ALERT_COMMANDS = ('/api/admin/alerts/read', '/api/admin/alerts/delete')
PUSH_COMMANDS = ('/push/subscribe', '/push/unsubscribe', '/push/test')
PUSH_ERRORS = {LookupError: 404, OverflowError: 503, ValueError: 400}
WARD_GUEST_ROUTES = {
    '/', '/login', '/api/account', '/pbl6-forecast.json', '/wards.json', '/outline.json',
    '/map.css', '/portal.css', '/explore.css', '/areas.css', '/map.js', '/portal.js',
    '/areas.js', '/timeline.js', '/published-forecast.js', '/push/config', '/push/wards', *MOBILE_ROUTES,
}


def map_page(public=False):
    """Return the shared map page with the phone layer, and the ward snapshot reader for public guests."""
    markup = (STATIC / 'index.html').read_text(encoding='utf-8')
    entry = '<script defer src="/map.js"></script>'
    inserts = [('</head>', (MOBILE / 'head.html').read_text(encoding='utf-8') + '</head>'),
               ('</body>', (MOBILE / 'body.html').read_text(encoding='utf-8') + '</body>')]
    if public:
        inserts.append((entry, '<script defer src="/published-forecast.js"></script>\n  ' + entry))
    for marker, replacement in inserts:
        if markup.count(marker) != 1:
            raise ValueError('Unexpected map page template')
        markup = markup.replace(marker, replacement)
    return markup.encode('utf-8')


class MapHandler(BaseHTTPRequestHandler):
    def respond(self, status, body, media_type, headers=None):
        self.send_response(status)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header(
            'Content-Security-Policy',
            "default-src 'self'; script-src 'self' https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://unpkg.com; "
            "img-src 'self' data: https://unpkg.com https://tile.openstreetmap.org; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, value, status=200, cookie=None):
        if cookie and self.external_request():
            cookie += '; Secure'
        self.respond(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                     'application/json; charset=utf-8', {'Set-Cookie': cookie} if cookie else None)

    def external_request(self):
        access = getattr(self.server, 'remote_access', None)
        return self.ward_site() or (access is not None and self.headers.get('Host', '').lower() == access.hostname)

    def ward_site(self):
        return self.headers.get('Host', '').lower() in getattr(self.server, 'ward_hosts', ())

    def request_origin(self, public_read=False):
        hosts = self.headers.get_all('Host', [])
        cross_site = self.headers.get('Sec-Fetch-Site') == 'cross-site'
        if len(hosts) != 1 or (cross_site and not (public_read and self.ward_site())):
            return None
        if hosts[0] == f'127.0.0.1:{self.server.server_port}':
            return f'http://{hosts[0]}'
        if not self.external_request():
            return None
        if self.ward_site():
            return f'https://{hosts[0].lower()}'
        tokens = self.headers.get_all('Cf-Access-Jwt-Assertion', [])
        if len(tokens) != 1 or not self.server.remote_access.authorize(tokens[0]):
            return None
        return f'https://{self.server.remote_access.hostname}'

    def user(self):
        return self.server.accounts.session_user(self.headers.get('Cookie'))

    def redirect(self, path):
        self.respond(303, b'', 'text/plain; charset=utf-8', {'Location': path})

    def do_GET(self):
        requested = urlsplit(self.path)
        path = requested.path
        public_read = path in WARD_GUEST_ROUTES or path in ('/cuc-ngan', '/dashboard')
        if not self.request_origin(public_read=public_read):
            self.reply_json({'error': 'access_required' if self.external_request() else 'local_access_only'}, 403)
            return
        if path == '/cuc-ngan':
            self.redirect('/?lead=h1')
            return
        # A shared link always starts in guest mode, even if a session cookie arrives with it.
        user = None if self.headers.get('Sec-Fetch-Site') == 'cross-site' else self.user()
        if path == '/dashboard' and not user:
            self.redirect('/login')
            return
        if path == '/login' and user:
            self.redirect('/dashboard')
            return
        if self.ward_site() and not user and path not in WARD_GUEST_ROUTES:
            self.reply_json({'error': 'login_required'}, 401)
            return
        if path in MEMBER_APIS and not user:
            self.reply_json({'error': 'login_required'}, 401)
            return
        try:
            if path == '/api/account':
                self.reply_json(dict(username=user, setup_required=not self.external_request()
                                     and self.server.accounts.owner() is None))
            elif path == '/':
                self.respond(200, map_page(public=self.ward_site() and not user), 'text/html; charset=utf-8')
            elif path == '/push/config':
                self.reply_json(self.server.push.config())
            elif path == '/push/wards':
                self.respond(200, self.server.push.lite_wards(), 'application/json; charset=utf-8')
            elif path == '/api/admin/push':
                self.reply_json(self.server.push.admin())
            elif path == '/pbl6-forecast.json' and self.ward_site():
                bundle = self.server.data_update.state / 'public_update' / 'pbl6-forecast.json'
                live = getattr(self.server, 'public_forecast', None)
                self.respond(200, live.read() if live else bundle.read_bytes(), 'application/json; charset=utf-8')
            elif path == '/api/short-range':
                self.reply_json(forecast_payload(available_forecasts(), bool(user)))
            elif path == '/api/forecast':
                self.reply_json(station_forecasts(bool(user), self.server.monitor.hourly))
            elif path == '/api/rain-history':
                self.reply_json(rain_history(self.server.monitor.hourly))
            elif path == '/api/nowcast-replay':
                self.reply_json(nowcast_replay(REPLAY, bool(user)))
            elif path == '/api/status':
                self.reply_json(self.server.monitor.status())
            elif path == '/api/verification':
                self.reply_json(verification_payload(self.server.monitor.hourly))
            elif path == '/api/admin/alerts':
                summary = parse_qs(requested.query).get('summary') == ['1']
                self.reply_json(self.server.monitor.alert_inbox(summary))
            elif path == '/api/admin/data-update':
                self.reply_json(self.server.data_update.status())
            elif path == '/api/admin/public-snapshot':
                bundle = self.server.data_update.state / 'public_update' / 'pbl6-forecast.json'
                if not bundle.is_file():
                    self.reply_json({'error': 'snapshot_unavailable'}, 404)
                else:
                    self.respond(200, bundle.read_bytes(), 'application/json; charset=utf-8',
                                 {'Content-Disposition': 'attachment; filename="pbl6-forecast.json"'})
            elif path == '/api/admin/run-stations':
                query = parse_qs(requested.query)
                branch = query.get('branch', [''])[0]
                now = datetime.now(timezone.utc)
                try:
                    issue = timestamp(query.get('at', [''])[0])
                    if (branch not in ('hourly', 'daily') or not now - timedelta(days=8) <= issue <= now
                            or issue.minute or issue.second or issue.microsecond):
                        raise ValueError('Run outside the dashboard range')
                except ValueError:
                    self.reply_json({'error': 'invalid_request'}, 400)
                else:
                    self.reply_json({'stations': self.server.monitor.run_stations(branch, issue, now)})
            elif path == '/api/export.csv':
                query = parse_qs(requested.query)
                try:
                    body, filename = export_csv(query.get('issue', [''])[0], int(query.get('day', ['0'])[0]))
                except ValueError:
                    self.reply_json({'error': 'unknown_issue_or_horizon'}, 404)
                else:
                    self.respond(200, body, 'text/csv; charset=utf-8',
                                 {'Content-Disposition': f'attachment; filename="{filename}"'})
            elif path == '/api/export-forecast.csv':
                query = parse_qs(requested.query)
                try:
                    body, filename = export_period(station_forecasts(True, self.server.monitor.hourly), query.get('issue', [''])[0],
                                                   query.get('lead', [''])[0], query.get('scope', ['common'])[0])
                except ValueError:
                    self.reply_json({'error': 'unknown_issue_or_horizon'}, 404)
                else:
                    self.respond(200, body, 'text/csv; charset=utf-8',
                                 {'Content-Disposition': f'attachment; filename="{filename}"'})
            elif path in ROUTES:
                file, media_type = ROUTES[path]
                self.respond(200, file.read_bytes(), media_type)
            else:
                self.reply_json({'error': 'not_found'}, 404)
        except (OSError, ValueError, sqlite3.Error):
            self.reply_json({'error': 'data_unavailable'}, 503)

    def object_body(self):
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 4096 or self.headers.get('Transfer-Encoding'):
            raise ValueError('invalid_request')
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError('invalid_request')
        return body

    def push_command(self, path, body):
        push = self.server.push
        if not push.enabled:
            self.reply_json({'error': 'push_unavailable'}, 503)
            return
        if not push.allow_write():
            self.reply_json({'error': 'too_many_requests'}, 429)
            return
        try:
            if path == '/push/subscribe':
                self.reply_json(push.subscribe(body))
            elif path == '/push/unsubscribe':
                push.unsubscribe(body)
                self.reply_json({'status': 'unsubscribed'})
            elif push.test(body):
                self.reply_json({'status': 'sent'})
            else:
                self.reply_json({'error': 'test_recent'}, 429)
        except (LookupError, OverflowError, ValueError) as error:
            status = next(code for kind, code in PUSH_ERRORS.items() if isinstance(error, kind))
            self.reply_json({'error': str(error) or 'invalid_request'}, status)
        except (OSError, sqlite3.Error):
            self.reply_json({'error': 'data_unavailable'}, 503)

    def push_broadcast(self, body, user):
        push = self.server.push
        if not push.enabled:
            self.reply_json({'error': 'push_unavailable'}, 503)
            return
        if (not {'level', 'wards', 'forecast_at'} <= body.keys()
                or not body.keys() <= {'level', 'wards', 'forecast_at', 'preview'}):
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        preview = body.get("preview", False)
        if type(preview) is not bool:
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        try:
            result = push.rain_alert(body['level'], body['wards'], body['forecast_at'], user, preview=preview)
            self.reply_json(result, 200 if preview else 202)
        except ValueError as error:
            self.reply_json({'error': str(error)}, 400)
        except (OSError, sqlite3.Error):
            self.reply_json({'error': 'data_unavailable'}, 503)

    def do_POST(self):
        origin = self.request_origin()
        if not origin or self.headers.get_all('Origin', []) != [origin]:
            self.reply_json({'error': 'access_required' if self.external_request() else 'local_access_only'}, 403)
            return
        path = urlsplit(self.path).path
        if path not in (*AUTH_COMMANDS, *ALERT_COMMANDS, *PUSH_COMMANDS, '/api/admin/push/broadcast',
                        '/api/source-check', '/api/admin/data-update'):
            self.reply_json({'error': 'not_found'}, 404)
            return
        if self.headers.get_content_type() != 'application/json':
            self.reply_json({'error': 'invalid_request'}, 415)
            return
        try:
            body = self.object_body()
        except (ValueError, OSError):
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        if path in PUSH_COMMANDS:
            self.push_command(path, body)
            return
        if path in ('/api/source-check', '/api/admin/data-update', '/api/admin/push/broadcast', *ALERT_COMMANDS):
            user = self.user()
            if not user:
                self.reply_json({'error': 'login_required'}, 401)
            elif path == '/api/admin/push/broadcast':
                self.push_broadcast(body, user)
            elif path in ALERT_COMMANDS:
                bulk = 'all' if path.endswith('/read') else 'all_read'
                identifier = body.get('id')
                if body.keys() == {bulk} and body[bulk] is True:
                    identifier = None
                elif body.keys() != {'id'} or type(identifier) is not int or not 0 < identifier < 2**63:
                    self.reply_json({'error': 'invalid_request'}, 400)
                    return
                try:
                    inbox = self.server.monitor.alerts
                    if path.endswith('/read'):
                        inbox.mark_read(identifier)
                    else:
                        inbox.delete_read(identifier)
                    self.reply_json(inbox.inbox())
                except sqlite3.Error:
                    self.reply_json({'error': 'data_unavailable'}, 503)
            elif path == '/api/admin/data-update':
                if body:
                    self.reply_json({'error': 'invalid_request'}, 400)
                    return
                try:
                    started = self.server.data_update.start()
                    self.reply_json(self.server.data_update.status(), 202 if started else 200)
                except OSError:
                    self.reply_json({'error': 'data_unavailable'}, 503)
            elif self.server.monitor.start_check():
                self.reply_json({'status': 'started'}, 202)
            else:
                self.reply_json({'error': 'source_check_recent'}, 429)
            return
        accounts = self.server.accounts
        if path == '/api/account/logout':
            self.reply_json({'status': 'signed_out'}, cookie=accounts.close_session(self.headers.get('Cookie')))
            return
        if path == '/api/account/setup' and self.external_request():
            self.reply_json({'error': 'owner_setup_local_only'}, 403)
            return
        username = body.get('username')
        password = body.get('password')
        if not isinstance(username, str) or not isinstance(password, str):
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        username = username.strip()
        if not 1 <= len(username) <= 32 or not 1 <= len(password) <= 128:
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        try:
            password.encode('utf-8')
        except UnicodeError:
            self.reply_json({'error': 'invalid_request'}, 400)
            return
        if not accounts.begin_attempt():
            self.reply_json({'error': 'too_many_attempts'}, 429)
            return
        if path == '/api/account/setup':
            try:
                cookie = accounts.register(username, password)
            except AccountExists:
                self.reply_json({'error': 'account_exists'}, 409)
                return
            except ValueError as error:
                self.reply_json({'error': str(error)}, 400)
                return
        else:
            cookie = accounts.sign_in(username, password)
            if cookie is None:
                self.reply_json({'error': 'invalid_credentials'}, 401)
                return
        self.reply_json({'status': 'signed_in'}, cookie=cookie)


def main():
    parser = argparse.ArgumentParser(description='Dự báo mưa và theo dõi nguồn trên máy này.')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--state-dir', type=Path, default=STATE)
    parser.add_argument('--public-hostname', help='Hostname routed through a protected Cloudflare Tunnel')
    parser.add_argument('--access-team', help='Cloudflare Access team slug')
    parser.add_argument('--access-audience', help='Cloudflare Access application audience (AUD)')
    parser.add_argument('--ward-only-host', action='append', default=[],
                        help='HTTPS hostname with public ward data and authenticated PBL6 administration')
    parser.add_argument('--push-contact', help='https:// or mailto: contact sent to browser push services')
    args = parser.parse_args()
    remote_access = None
    remote_options = (args.public_hostname, args.access_team, args.access_audience)
    if any(remote_options):
        if not all(remote_options):
            parser.error('Remote access requires --public-hostname, --access-team and --access-audience')
        from demo.station_map_access import CloudflareAccess
        try:
            remote_access = CloudflareAccess(*remote_options)
        except (ValueError, ImportError) as error:
            parser.error(str(error))
    label = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    ward_hosts = frozenset(host.lower() for host in args.ward_only_host)
    if any(not re.fullmatch(rf'(?:{label}\.)+[a-z]{{2,63}}', host) for host in ward_hosts):
        parser.error('Use a public DNS hostname without scheme or port for --ward-only-host')
    if remote_access and remote_access.hostname in ward_hosts:
        parser.error('Use distinct hostnames for Access and public ward data')
    state = args.state_dir.resolve()
    state.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer(('127.0.0.1', args.port), MapHandler) as server:
        server.remote_access = remote_access
        server.ward_hosts = ward_hosts
        server.accounts = Accounts(state / 'accounts.sqlite')
        server.monitor = SourceMonitor(state)
        server.data_update = MapUpdate(state)
        if ward_hosts:
            from demo.station_map_public_snapshot import PublicForecast
            server.public_forecast = PublicForecast(state)
        contact = args.push_contact or (f'https://{sorted(ward_hosts)[0]}' if ward_hosts
                                        else 'https://github.com/nibsu05/PBL6')
        server.push = PushService(state, WARD_BOUNDARIES, state / 'hourly', contact)
        if not server.push.enabled:
            print(f'Thông báo đẩy đang tắt: {server.push.reason}', flush=True)
        stop = Event()
        watcher = Thread(target=server.monitor.watch, args=(stop,), daemon=True)
        watcher.start()
        Thread(target=server.push.watch, args=(stop,), daemon=True, name='pbl6-push').start()
        print(f'http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()


if __name__ == '__main__':
    main()
