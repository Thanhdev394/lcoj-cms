#!/usr/bin/env python3
"""Import contestant accounts and generate printable tickets."""
import argparse
import csv
from pathlib import Path
import re
import secrets
import unicodedata

ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'


def normalize(value):
    s = unicodedata.normalize('NFKD', str(value or '').replace('\u0111', 'd').replace('\u0110', 'D'))
    return ' '.join(''.join(c for c in s if not unicodedata.combining(c)).lower().split())


def read_roster(path, prefix):
    if path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, data_only=True, read_only=True)
        try:
            rows = list(book.active.iter_rows(values_only=True))
        finally:
            book.close()
    elif path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))
    else:
        raise ValueError('Input must be .xlsx or .csv')
    aliases = {'full': {'ho va ten', 'ho ten', 'full name'},
               'family': {'ho dem', 'ho va ten dem', 'ho'},
               'given': {'ten', 'given name'},
               'username': {'sbd', 'username', 'so bao danh'}}
    indexes = None
    for index, row in enumerate(rows):
        names = [normalize(v) for v in row]
        found = {kind: next((i for i, n in enumerate(names) if n in choices), None)
                 for kind, choices in aliases.items()}
        if found['full'] is not None or (found['family'] is not None and found['given'] is not None):
            indexes = found
            rows = rows[index + 1:]
            break
    if indexes is None:
        raise ValueError('Cannot find roster name columns')
    def get(row, key):
        i = indexes[key]
        return ' '.join(str(row[i]).split()) if i is not None and i < len(row) and row[i] is not None else ''
    result = []
    for row in rows:
        if indexes['family'] is not None and indexes['given'] is not None:
            first, last = get(row, 'family'), get(row, 'given')
        else:
            full = get(row, 'full')
            parts = full.rsplit(' ', 1)
            first, last = (parts[0], parts[1]) if len(parts) == 2 else ('', full)
        full = ' '.join(part for part in (first, last) if part)
        if full:
            result.append({'name': full, 'first_name': first, 'last_name': last,
                           'username': get(row, 'username')})
    width = max(2, len(str(len(result))))
    for i, row in enumerate(result, 1):
        row['username'] = row['username'] or (prefix + str(i).zfill(width))
    return result


def validate(rows):
    if not rows:
        raise ValueError('No contestants found')
    ids = [r['username'] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate username')
    if any(not re.fullmatch(r'[A-Za-z0-9_]+', x) for x in ids):
        raise ValueError('Invalid username; use letters, digits, underscore')


def write_pdf(rows, title, url, output):
    from fpdf import FPDF
    pdf = FPDF('P', 'mm', 'A4')
    pdf.set_auto_page_break(False)
    pdf.add_font('DejaVu', '', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    pdf.set_font('DejaVu', size=8)
    for index, row in enumerate(rows):
        if index % 16 == 0:
            pdf.add_page()
        i = index % 16
        x, y = 5 + (i % 2) * 100, 5 + (i // 2) * 35.5
        pdf.set_dash_pattern(dash=1, gap=1)
        pdf.rect(x, y, 100, 35.5)
        pdf.set_dash_pattern()
        # Place each line within the ticket, with explicit width and x.
        for n, line in enumerate([title, row['name'], 'SBD: ' + row['username'],
                                  'Mat khau: ' + row['password'], url]):
            pdf.set_xy(x + 2, y + 2 + n * 6.3)
            pdf.set_x(x + 2)
            pdf.multi_cell(w=96, h=3.0, text=line, max_line_height=3.0)
    pdf.output(str(output))


def save_cms(rows, contest_id):
    from cms.db import SessionGen, Contest, User, Participation, Group
    from cmscommon.crypto import hash_password
    with SessionGen() as session:
        contest = session.query(Contest).get(contest_id)
        if contest is None:
            raise ValueError('Contest not found: ' + str(contest_id))
        group = session.query(Group).filter_by(contest_id=contest_id).order_by(Group.id).first()
        if group is None:
            group = Group(name='Main', contest=contest)
            session.add(group)
            session.flush()
        if contest.main_group is None:
            contest.main_group = group
        for row in rows:
            user = session.query(User).filter_by(username=row['username']).one_or_none()
            first, last = row['first_name'], row['last_name']
            # CMS stores a hash string in a column; assigning plaintext does not
            # hash it. Set it before add/flush, as the CMS constructor's callable
            # default would otherwise be sent to PostgreSQL.
            stored_password = hash_password(str(row['password']))
            if not isinstance(stored_password, str):
                raise TypeError('CMS password hash must be a string')
            if user is None:
                user = User(username=row['username'], first_name=first, last_name=last)
                user.password = stored_password
                if not isinstance(user.password, str):
                    raise TypeError('CMS user password must be a string')
                session.add(user)
                session.flush()
            else:
                user.first_name, user.last_name = first, last
                user.password = stored_password
                if not isinstance(user.password, str):
                    raise TypeError('CMS user password must be a string')
            part = session.query(Participation).filter_by(user_id=user.id, contest_id=contest_id).one_or_none()
            if part is None:
                session.add(Participation(user=user, contest=contest, group=group))
            else:
                part.password = None
        session.commit()
        return contest.description


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--count', type=int)
    group.add_argument('--list', type=Path)
    p.add_argument('--prefix', default='TS')
    p.add_argument('--contest-id', type=int, default=1)
    p.add_argument('--server-url', default='http://127.0.0.1:8888')
    p.add_argument('--pdf-out', type=Path, default=Path('accounts_tickets.pdf'))
    p.add_argument('--csv-out', type=Path, default=Path('accounts_backup.csv'))
    args = p.parse_args()
    if args.count is not None:
        if args.count < 1:
            p.error('--count must be positive')
        width = max(2, len(str(args.count)))
        rows = [{'name': args.prefix + str(i).zfill(width), 'first_name': '',
                 'last_name': args.prefix + str(i).zfill(width),
                 'username': args.prefix + str(i).zfill(width)} for i in range(1, args.count + 1)]
    else:
        rows = read_roster(args.list, args.prefix)
    validate(rows)
    for row in rows:
        row['password'] = ''.join(secrets.choice(ALPHABET) for _ in range(8))
    title = save_cms(rows, args.contest_id)
    # Credentials are sensitive; never create a world-readable backup.
    import os
    fd = os.open(args.csv_out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=['username', 'name', 'password'], extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    write_pdf(rows, title, args.server_url, args.pdf_out)
    os.chmod(args.pdf_out, 0o600)


if __name__ == '__main__':
    main()
