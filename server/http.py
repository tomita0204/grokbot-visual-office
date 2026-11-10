"""静的配信と限定されたチャット中継。"""
import collections
import hmac
import hashlib
import logging
import json
import mimetypes
import re
import secrets
import socket
import threading
import time
import urllib.error
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from .config import ROOT
from .state import FIXED, _uuid
from .upstream import request_json

CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
CHAT = re.compile(r'^/api/office/chat/([0-9a-f-]{36})/messages$')


class OfficeServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, collector, config):
        if address[0] != '127.0.0.1': raise ValueError('listen_host_invalid')
        self.collector = collector
        self.config = config
        self.csrf = secrets.token_urlsafe(32)
        self.session = secrets.token_urlsafe(32)
        self.mutex = threading.Lock()
        self.rates = collections.defaultdict(collections.deque)
        self.sends = {}
        self.slots = threading.BoundedSemaphore(config['limits']['maxConnections'])
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            request.close(); return
        try: super().process_request(request, address)
        except Exception:
            self.slots.release(); raise

    def process_request_thread(self, request, address):
        try: super().process_request_thread(request, address)
        finally: self.slots.release()

    def allowed(self, bot_id, thread):
        if bot_id not in {row[2] for row in FIXED} or not _uuid(thread): return False
        with self.collector.lock:
            state = self.collector.state
            if not state: return False
            agent = next((a for a in state['agents'] if a['id'] == bot_id), None)
            if not agent: return False
            return thread == agent.get('mainThreadId') or any(t['id'] == thread for t in agent.get('threads', []))

    def rate(self, ip, kind, limit):
        now = time.monotonic()
        with self.mutex:
            q = self.rates[(ip, kind)]
            while q and now - q[0] >= 60: q.popleft()
            if len(q) >= limit or (kind == 'send' and sum(now - n < 5 for n in q) >= 5): return False
            q.append(now)
            return True


class Handler(BaseHTTPRequestHandler):
    server_version = 'Office'
    sys_version = ''

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        # 標準ログは URL や認証情報を含むため出力しない。
        return

    def log_request(self, code='-', size='-'):
        # パスは許可文字だけに限定し、クエリ・本文・Cookie を残さない。
        path = urlsplit(self.path).path
        permitted = path in ('/','/index.html','/styles.css','/healthz','/state/agents.json','/api/office/summary','/api/office/config') or CHAT.fullmatch(path) or re.fullmatch(r'/(?:src|themes|layouts|adapters)/[A-Za-z0-9_./-]+\.(?:js|json)', path)
        safe = path if permitted else '/invalid'
        client = hashlib.sha256(self.client_address[0].encode()).hexdigest()[:12]
        logging.info('http method=%s path=%s status=%s client=%s', self.command, safe, code, client)

    def headers_common(self, content_type, cache='no-store'):
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', cache)
        self.send_header('Content-Security-Policy', CSP)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')

    def respond(self, status, data, content_type='application/json; charset=utf-8', cache='no-store', cookie=False):
        if isinstance(data, (dict, list)): data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if isinstance(data, str): data = data.encode('utf-8')
        self.send_response(status)
        self.headers_common(content_type, cache)
        self.send_header('Content-Length', str(len(data)))
        if cookie:
            secure = '; Secure' if self.server.config['public']['origin'].startswith('https://') else ''
            self.send_header('Set-Cookie', 'office_session=' + self.server.session + '; HttpOnly; SameSite=Strict; Path=/' + secure)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(data)

    def error_json(self, status, code): self.respond(status, {'error':code})

    def client_ip(self):
        return self.client_address[0]

    def get_path(self):
        parts = urlsplit(self.path)
        try: path = unquote(parts.path, errors='strict')
        except UnicodeDecodeError: return None, {}
        return path, parse_qs(parts.query, keep_blank_values=True)

    def do_GET(self):
        path, query = self.get_path()
        if path is None or '\\' in path or '\x00' in path or any(p in ('.','..') for p in path.split('/')):
            return self.error_json(404, 'not_found')
        if path == '/healthz': return self.respond(200, {'ok':True})
        if path == '/state/agents.json':
            with self.server.collector.lock: state = self.server.collector.state
            return self.respond(200, state) if state else self.error_json(503, 'state_unavailable')
        if path == '/api/office/summary':
            with self.server.collector.lock: summary = self.server.collector.summary
            return self.respond(200, summary)
        if path == '/api/office/config':
            public = self.server.config['public']
            return self.respond(200, {'appUrl':public['appUrl'], 'chatEnabled':bool(public['origin'])})
        match = CHAT.fullmatch(path)
        if match:
            bot = match.group(1)
            if not self.server.rate(self.client_ip(), 'history', self.server.config['limits']['historyPerMinute']): return self.error_json(429, 'rate_limited')
            thread = query.get('threadId', [''])[0]
            before = query.get('before', [''])[0]
            try: limit = int(query.get('limit', ['50'])[0])
            except ValueError: return self.error_json(400, 'invalid_limit')
            if not self.server.allowed(bot, thread): return self.error_json(403, 'not_allowed')
            if not 1 <= limit <= 50 or (before and not _uuid(before)): return self.error_json(400, 'invalid_query')
            params = {'limit':limit}
            if before: params['before'] = before
            try:
                data = request_json(self.server.config['upstream']['baseUrl'], '/api/threads/' + quote(thread, safe='') + '/messages?' + urlencode(params), timeout=10)
                return self.respond(200, data)
            except Exception: return self.error_json(502, 'upstream_failed')
        if path == '/': path = '/index.html'
        if path in ('/index.html', '/styles.css') or re.fullmatch(r'/(?:src|themes|layouts|adapters)/[A-Za-z0-9_./-]+\.(?:js|json)', path):
            file = (ROOT / path.lstrip('/')).resolve()
            allowed_root = ROOT.resolve() if path in ('/index.html','/styles.css') else (ROOT / path.split('/')[1]).resolve()
            if not file.is_relative_to(allowed_root) or not file.is_file(): return self.error_json(404, 'not_found')
            try: data = file.read_bytes()
            except OSError: return self.error_json(404, 'not_found')
            if path == '/index.html':
                data = data.replace(b'</head>', ('<meta name="office-csrf" content="' + self.server.csrf + '">\n</head>').encode())
                return self.respond(200, data, 'text/html; charset=utf-8', cookie=True)
            mime = mimetypes.guess_type(file.name)[0] or 'application/octet-stream'
            return self.respond(200, data, mime + '; charset=utf-8', 'public, max-age=300')
        return self.error_json(404, 'not_found')

    def do_POST(self):
        path, _ = self.get_path()
        match = CHAT.fullmatch(path or '')
        if not match: return self.error_json(404, 'not_found')
        cfg = self.server.config
        expected = cfg['public']['origin']
        origin = self.headers.get('Origin')
        if not origin:
            ref = urlsplit(self.headers.get('Referer', ''))
            origin = ref.scheme + '://' + ref.netloc if ref.scheme and ref.netloc else ''
        if not expected or not hmac.compare_digest(origin.encode('utf-8'), expected.encode('utf-8')): return self.error_json(403, 'origin')
        jar = cookies.SimpleCookie()
        try: jar.load(self.headers.get('Cookie', ''))
        except cookies.CookieError: return self.error_json(403, 'session')
        session = jar.get('office_session')
        if not session or not hmac.compare_digest(session.value.encode('utf-8'), self.server.session.encode('utf-8')) or not hmac.compare_digest(self.headers.get('X-Office-CSRF','').encode('utf-8'), self.server.csrf.encode('utf-8')): return self.error_json(403, 'csrf')
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1: return self.error_json(400, 'invalid_framing')
        try: length = int(self.headers.get('Content-Length', '-1'))
        except ValueError: return self.error_json(400, 'length')
        if length < 0: return self.error_json(411, 'length')
        if length > cfg['limits']['bodyMaxBytes']: return self.error_json(413, 'body_too_large')
        if self.headers.get_content_type() != 'application/json': return self.error_json(415, 'content_type')
        try: data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError, socket.timeout): return self.error_json(400, 'invalid_json')
        if not isinstance(data, dict) or set(data) != {'text','threadId','sendId'}: return self.error_json(400, 'invalid_body')
        text, thread, send_id = data['text'], data['threadId'], data['sendId']
        if not isinstance(text, str) or not text.strip(): return self.error_json(400, 'empty_text')
        if len(text) > cfg['limits']['chatMaxChars']: return self.error_json(413, 'text_too_long')
        if not _uuid(send_id): return self.error_json(400, 'invalid_send_id')
        bot = match.group(1)
        if not self.server.allowed(bot, thread): return self.error_json(403, 'not_allowed')
        if not self.server.rate(self.client_ip(), 'send', cfg['limits']['chatPerMinute']): return self.error_json(429, 'rate_limited')
        with self.server.mutex:
            now = time.monotonic()
            self.server.sends = {k:v for k,v in self.server.sends.items() if now - v < 300}
            if send_id in self.server.sends: return self.error_json(409, 'duplicate_send')
            self.server.sends[send_id] = now
        logging.info('chat bot=%s thread=%s chars=%d send=%s', bot, thread, len(text), send_id[:8])
        try:
            response = request_json(cfg['upstream']['baseUrl'], '/api/bots/' + quote(bot, safe='') + '/messages', body=data, timeout=15)
            return self.respond(200, response)
        except urllib.error.HTTPError as exc:
            with self.server.mutex: self.server.sends.pop(send_id, None)
            return self.error_json(exc.code if 400 <= exc.code < 500 else 502, 'upstream_failed')
        except Exception:
            with self.server.mutex: self.server.sends.pop(send_id, None)
            return self.error_json(502, 'upstream_failed')

    def do_HEAD(self): return self.error_json(405, 'method_not_allowed')
    def do_PUT(self): return self.error_json(405, 'method_not_allowed')
    def do_DELETE(self): return self.error_json(405, 'method_not_allowed')
