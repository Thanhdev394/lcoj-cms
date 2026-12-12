"""Conservative Themis log decoding and parsing, independent of CMS."""
from decimal import Decimal
import re
import unicodedata


def decode_log(raw):
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        return raw.decode('utf-16')
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw.decode('utf-8-sig')
    if b'\x00' in raw:
        even = raw[0::2].count(0)
        odd = raw[1::2].count(0)
        if max(even, odd) > len(raw) // 8 and even != odd:
            return raw.decode('utf-16-le' if odd > even else 'utf-16-be')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('cp1258')


def normalized(text):
    text = text.replace('\u0111', 'd').replace('\u0110', 'D')
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)).lower()


def parse_log(text):
    """Return (score, compilation_failed); reject logs with no unambiguous score."""
    content = normalized(text)
    if re.search(r'^\s*(dich loi|compilation failed|compile error)\b', content, re.MULTILINE):
        return Decimal('0'), True
    number = r'((?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+))'
    suffix = r'(?:\s*/\s*(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+))?(?:\s*diem)?(?:\s*\(\s*[0-9]+(?:[.,][0-9]+)?%\s*\))?\s*$'
    totals = []
    tests = []
    for line in content.splitlines():
        match = re.search(r'\b(?:tong\s+diem|diem)\s*:\s*' + number + suffix, line)
        if not match:
            match = re.match(r'^\s*[^\s:]+\s+-\s+[^\s:]+\s*:\s*' + number + suffix, line)
        if match:
            totals.append(Decimal(match.group(1).replace(',', '.')))
            continue
        match = re.match(r'^\s*test\s*\d+\s*:\s*' + number + suffix, line)
        if match:
            tests.append(Decimal(match.group(1).replace(',', '.')))
    if totals:
        if len(set(totals)) != 1:
            raise ValueError('Conflicting total scores')
        return totals[0], False
    if tests:
        return sum(tests, Decimal(0)), False
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if lines and all(re.fullmatch(r'(?:test\s*\d+\s*[:\-]\s*)?(?:tle|wa|rte)(?:\s*.*)?', line) for line in lines):
        return Decimal('0'), False
    raise ValueError('No recognized score in log')
