#!/usr/bin/env python3
"""LAN proctor dashboard. Deploy only on an isolated, trusted exam network."""
import argparse
import base64
import binascii
from datetime import datetime, timezone
import html
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid
from urllib.parse import urlsplit

MAX_BODY = 8 * 1024 * 1024
MAX_IMAGE = 5 * 1024 * 1024


class State:
    def __init__(self, directory):
        self.evidence = Path(directory) / 'evidence'
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.machines = {}
        self.alerts = []
        self.events_path = Path(directory) / 'alerts.jsonl'
        if self.events_path.exists():
            with self.events_path.open(encoding='utf-8') as events:
                for line in events:
                    try:
                        self.alerts.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
            self.alerts = self.alerts[-200:]


def text(value, limit=300):
    if not isinstance(value, str):
        raise ValueError('Expected a string')
    if len(value) > limit:
        raise ValueError('Field too long')
    return value.strip()


def make_handler(state, token=None):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def json_reply(self, status, obj):
            self.reply(status, json.dumps(obj).encode(), 'application/json')

        def authorized(self):
            if token is not None and not hmac.compare_digest(
                    self.headers.get("X-Proctor-Token", "").encode("utf-8"), token.encode("utf-8")):
                self.json_reply(401, {"error": "unauthorized"})
                return False
            return True

        def do_POST(self):
            if not self.authorized():
                return
            if urlsplit(self.path).path not in ('/api/heartbeat', '/api/alert'):
                self.json_reply(404, {'error': 'not found'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0 or length > MAX_BODY:
                    raise ValueError('Invalid body size')
                obj = json.loads(self.rfile.read(length))
                if not isinstance(obj, dict):
                    raise ValueError('Expected an object')
                sbd = text(obj.get('sbd', ''), 100)
                machine = text(obj.get('machine', ''), 100)
                if not sbd or not machine:
                    raise ValueError('sbd and machine are required')
                now = time.time()
                if urlsplit(self.path).path == '/api/heartbeat':
                    item = {'sbd': sbd, 'machine': machine,
                            'ide': text(obj.get('ide', ''), 100),
                            'ip': text(obj.get('ip', ''), 100), 'time': now}
                    with state.lock:
                        state.machines[machine] = item
                else:
                    kind = text(obj.get('type', ''), 100)
                    detail = text(obj.get('detail', ''), 2000)
                    encoded = obj.get('screenshot_b64', '')
                    if not isinstance(encoded, str):
                        raise ValueError('Invalid image')
                    image = base64.b64decode(encoded, validate=True) if encoded else b''
                    if image and (len(image) > MAX_IMAGE or not image.startswith(b'\xff\xd8\xff') or not image.endswith(b'\xff\xd9')):
                        raise ValueError('Invalid JPEG')
                    filename = uuid.uuid4().hex + '.jpg' if image else ''
                    item = {'sbd': sbd, 'machine': machine, 'type': kind,
                            'detail': detail, 'image': filename,
                            'time': datetime.now(timezone.utc).isoformat()}
                    with state.lock:
                        if filename:
                            (state.evidence / filename).write_bytes(image)
                        with state.events_path.open('a', encoding='utf-8') as f:
                            f.write(json.dumps(item, ensure_ascii=True) + '\n')
                        state.alerts.append(item)
                        state.alerts = state.alerts[-200:]
                self.json_reply(200, {'ok': True})
            except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
                self.json_reply(400, {'error': str(exc)})
            except OSError:
                self.json_reply(500, {'error': 'storage error'})

        def do_GET(self):
            if not self.authorized():
                return
            path = urlsplit(self.path).path
            if path.startswith('/evidence/'):
                name = path[len('/evidence/'):]
                if not re.fullmatch(r'[0-9a-f]{32}\.jpg', name):
                    self.send_error(404)
                    return
                try:
                    data = (state.evidence / name).read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                self.reply(200, data, 'image/jpeg')
                return
            if path != '/':
                self.send_error(404)
                return
            with state.lock:
                machines = list(state.machines.values())
                alerts = list(reversed(state.alerts))
            esc = lambda v: html.escape(str(v), quote=True)
            cards = []
            for m in sorted(machines, key=lambda x: x['machine']):
                online = time.time() - m['time'] <= 15
                cards.append('<article class="%s"><b>%s</b><p>%s - %s</p><p>%s</p></article>' %
                             ('online' if online else 'offline', esc(m['machine']), esc(m['sbd']), esc(m['ide']), 'ONLINE' if online else 'MAT KET NOI > 15s'))
            events = []
            for a in alerts:
                image = ('<a href="/evidence/%s"><img alt="Evidence" src="/evidence/%s"></a>' % (esc(a['image']), esc(a['image']))) if a.get('image') else ''
                events.append('<article><b>%s - %s - %s</b><p>%s</p><small>%s</small>%s</article>' %
                              (esc(a.get('sbd', '')), esc(a.get('machine', '')), esc(a.get('type', '')), esc(a.get('detail', '')), esc(a.get('time', '')), image))
            page = '''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta http-equiv="refresh" content="3"><title>Giam thi</title><style>body{font:16px sans-serif;background:#f2f5f8;margin:2rem;color:#172334}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem}article{background:white;padding:1rem;border-radius:8px;margin-bottom:1rem;overflow-wrap:anywhere}.online{border-left:6px solid green}.offline{border-left:6px solid red}img{display:block;max-width:180px;max-height:120px}</style></head><body><h1>Giam sat phong thi</h1><h2>Trang thai may thi</h2><div class="grid">%s</div><h2>Canh bao moi nhat</h2>%s</body></html>''' % (''.join(cards), ''.join(events))
            self.reply(200, page.encode('utf-8'), 'text/html; charset=utf-8')
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8891)
    parser.add_argument('--data-dir', default='/opt/cms-run/proctor-data')
    parser.add_argument('--token', default=None, help='Require X-Proctor-Token on all requests')
    args = parser.parse_args()
    if args.token == '':
        parser.error('--token must not be empty')
    server = ThreadingHTTPServer((args.host, args.port), make_handler(State(args.data_dir), args.token))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
