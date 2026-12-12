#!/usr/bin/env python3
"""End-to-end smoke test, intended for the Ubuntu CMS integration runner."""
import base64
import csv
from pathlib import Path
import socket
import subprocess
import time
import requests

root = Path('/tmp/mock_themis')
base = 'http://127.0.0.1'


def until(description, fn, seconds=30):
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (OSError, requests.RequestException, ValueError, KeyError) as error:
            last = error
        time.sleep(0.5)
    raise AssertionError('Timed out waiting for %s: %r' % (description, last))


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', port)) == 0


for port in (8888, 8889, 8890, 8891):
    until('port %d' % port, lambda port=port: listening(port), 60)

with open('/tmp/accounts.csv', encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 5
password = next(row['password'] for row in rows if row['username'] == 'TS01')
client = requests.Session()
response = client.post(base + ':8888/api/login', data={'username': 'TS01', 'password': password}, timeout=5)
response.raise_for_status()
client.headers['X-CMS-Authorization'] = response.json()['login_data']
source = b'#include <cstdio>\nint main(){return 0;}\n'
response = client.post(base + ':8888/api/BAI1/submit', data={'language': 'C++17 / g++'},
                       files={'BAI1.%l': ('BAI1.cpp', source, 'text/plain')}, timeout=10)
response.raise_for_status()
assert 'id' in response.json(), response.text
output = root / 'Submit/[TS01][BAI1].cpp'
until('Themis source', lambda: output.is_file() and output.read_bytes() == source)
# Themis normally consumes the input before producing its log.
output.unlink()
log = root / 'Submit/Logs/[TS01][BAI1].cpp.log'
log.write_bytes(('TS01 - BAI1: 100.00\r\nTest01: 50.00\r\nTest02: 50.00\r\n').encode('utf-16'))
until('archived log', lambda: any((root / 'Submit/Logs/Archive').glob('*[[]TS01[]]*')), 60)


def ranked():
    response = requests.get(base + ':8890/scores', headers={'Accept': 'application/json'}, timeout=5)
    response.raise_for_status()
    return response.json().get('TS01', {}).get('BAI1') == 100.0


until('ranking score', ranked, 30)
from cms.db import SessionGen, User, Submission
with SessionGen() as session:
    user = session.query(User).filter_by(username='TS01').one()
    sub = session.query(Submission).filter_by(participation_id=user.participations[0].id).one()
    assert sub.get_result().score == 100.0
subprocess.run(['/opt/cms-run/bin/python', '/opt/lcoj-cms/teacher-tools/export_results.py', '--top-k', '2', '--out', '/tmp/results.csv'], check=True)
raw = Path('/tmp/results.csv').read_bytes()
assert raw.startswith(b'\xef\xbb\xbf')
with open('/tmp/results.csv', encoding='utf-8-sig', newline='') as f:
    results = list(csv.DictReader(f))
row = next(x for x in results if x['SBD'] == 'TS01')
assert float(row['Tong_diem']) == 100.0 and row['Ket_qua'] == 'TRUNG TUYEN'
for path, body in [('heartbeat', {'sbd': 'TS01', 'machine': 'MAY-01'}),
                   ('alert', {'sbd': 'TS01', 'machine': 'MAY-01', 'type': 'ALT_TAB',
                              'screenshot_b64': base64.b64encode(b'\xff\xd8\xfftest\xff\xd9').decode()})]:
    response = requests.post(base + ':8891/api/' + path, json=body, timeout=5)
    response.raise_for_status()
assert 'ALT_TAB' in requests.get(base + ':8891/', timeout=5).text
assert any(Path('/opt/cms-run/proctor-data/evidence').glob('*.jpg'))
print('CMS end-to-end smoke test passed')
