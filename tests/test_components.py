import base64
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

logs = load('logs', 'bridge/themis_logs.py')
ranking = load('ranking', 'teacher-tools/result_ranking.py')
proctor = load('proctor', 'proctor-hub/proctor_server.py')

class ComponentsTest(unittest.TestCase):
    def test_log(self):
        raw = 'TS01 - BAI1: 100.00\r\nTest01: 50.00\r\nTest02: 50.00\r\n'.encode('utf-16')
        self.assertEqual(str(logs.parse_log(logs.decode_log(raw))[0]), '100.00')
        self.assertEqual(logs.parse_log('D\u1ecbch l\u1ed7i')[1], True)
        self.assertEqual(str(logs.parse_log(logs.decode_log(b'Tong diem: 85.50'))[0]), '85.50')
        self.assertEqual(str(logs.parse_log('Test01: 12.5\nTest02: 20')[0]), '32.5')
        with self.assertRaises(ValueError):
            logs.parse_log('Diem: 20\nTong diem: 30')

    def test_ties(self):
        rows = ranking.rank_results([{'username': 'a', 'total': 100}, {'username': 'b', 'total': 90}, {'username': 'c', 'total': 90}], 2)
        self.assertEqual([r['rank'] for r in rows], [1, 2, 2])
        self.assertTrue(rows[1]['note'] and rows[2]['note'])
        self.assertEqual(rows[2]['result'], 'TRUNG TUYEN')


    def test_token(self):
        with tempfile.TemporaryDirectory() as directory:
            server = ThreadingHTTPServer(('127.0.0.1', 0), proctor.make_handler(proctor.State(directory), 'secret'))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = 'http://127.0.0.1:%d/' % server.server_port
            try:
                with self.assertRaises(HTTPError) as error:
                    urlopen(base)
                self.assertEqual(error.exception.code, 401)
                with urlopen(Request(base, headers={'X-Proctor-Token': 'secret'})) as response:
                    self.assertEqual(response.status, 200)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_proctor(self):
        with tempfile.TemporaryDirectory() as directory:
            state = proctor.State(directory)
            server = ThreadingHTTPServer(('127.0.0.1', 0), proctor.make_handler(state))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = 'http://127.0.0.1:%d' % server.server_port
            def post(path, data):
                req = Request(base + path, data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
                with urlopen(req) as response:
                    return response.read()
            try:
                post('/api/heartbeat', {'sbd': 'TS01', 'machine': 'MAY-01'})
                post('/api/alert', {'sbd': 'TS01', 'machine': 'MAY-01', 'type': '<script>', 'screenshot_b64': base64.b64encode(b'\xff\xd8\xfftest\xff\xd9').decode()})
                with urlopen(base + '/') as response:
                    page = response.read().decode()
                self.assertIn('TS01', page)
                self.assertIn('&lt;script&gt;', page)
                self.assertEqual(len(list((Path(directory) / 'evidence').glob('*.jpg'))), 1)
                with self.assertRaises(HTTPError):
                    urlopen(base + '/evidence/../alerts.jsonl')
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

if __name__ == '__main__':
    unittest.main()

class AuditComponentsTest(unittest.TestCase):
    def test_encodings_and_scores(self):
        for encoding in ('utf-16-le', 'utf-16-be', 'utf-16', 'utf-8-sig'):
            text = 'Tong diem: 7,25'
            self.assertEqual(logs.decode_log(text.encode(encoding)), text)
            self.assertEqual(str(logs.parse_log(text)[0]), '7.25')
        for text, expected in [('Diem: 10/10', '10'), ('Diem: .5 diem (30%)', '0.5'),
                               ('Test01: TLE\nTest02: WA\nTest03: RTE', '0'),
                               ('Diem: 7.25\nNote: Compile error in example', '7.25')]:
            self.assertEqual(str(logs.parse_log(text)[0]), expected)
        self.assertTrue(logs.parse_log('  Compile error: bad')[1])

    def test_evidence_limit_and_rate(self):
        with tempfile.TemporaryDirectory() as directory:
            state = proctor.State(directory, evidence_limit=10, image_interval=10)
            with state.lock:
                self.assertTrue(state.save_image('a.jpg', b'123456', 'a'))
                self.assertFalse(state.save_image('b.jpg', b'123456', 'a'))
                self.assertTrue(state.save_image('c.jpg', b'abcdef', 'b'))
            self.assertFalse((state.evidence / 'a.jpg').exists())
            self.assertEqual((state.evidence / 'c.jpg').read_bytes(), b'abcdef')
            self.assertEqual(proctor.MAX_IMAGE, 1024 * 1024)

    def test_image_http_limit_and_rate(self):
        with tempfile.TemporaryDirectory() as directory:
            state = proctor.State(directory)
            server = ThreadingHTTPServer(('127.0.0.1', 0), proctor.make_handler(state))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = 'http://127.0.0.1:%d/api/alert' % server.server_port
            def post(image):
                data = json.dumps({'sbd': 'S', 'machine': 'M', 'screenshot_b64': base64.b64encode(image).decode()}).encode()
                return urlopen(Request(url, data=data, headers={'Content-Type': 'application/json'}))
            try:
                with post(b'\xff\xd8\xffx\xff\xd9') as response:
                    self.assertEqual(response.status, 200)
                with self.assertRaises(HTTPError) as error:
                    post(b'\xff\xd8\xffx\xff\xd9')
                self.assertEqual(error.exception.code, 429)
                with self.assertRaises(HTTPError) as error:
                    post(b'\xff\xd8\xff' + b'x' * proctor.MAX_IMAGE + b'\xff\xd9')
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
