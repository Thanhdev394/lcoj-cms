#!/usr/bin/env python3
"""Poll Themis files and synchronize CMS submissions and ranking updates."""
import argparse
from datetime import datetime
import logging
import os
from pathlib import Path
import re
import select
import signal
import time
import tomllib
import uuid

from themis_logs import decode_log, parse_log

LOG = logging.getLogger('themis_bridge')
LANGUAGES = {'C++17 / g++': '.cpp', 'C++20 / g++': '.cpp',
             'Python 3 / CPython': '.py', 'Python 3 / PyPy': '.py', 'Pascal / fpc': '.pas'}
SAFE_NAME = re.compile(r'^[A-Za-z0-9_-]+$')


def retry(fn, *args, **kwargs):
    for n in range(10):
        try:
            return fn(*args, **kwargs)
        except OSError:
            if n == 9:
                raise
            time.sleep(0.2)


def setup_db(connection):
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(%s)', (571906428103,))
        if not cur.fetchone()[0]:
            raise RuntimeError('Another Themis bridge is running')
        cur.execute('''CREATE TABLE IF NOT EXISTS lcoj_dispatch (
            submission_id integer PRIMARY KEY REFERENCES submissions(id),
            username text NOT NULL, task_name text NOT NULL, ext text NOT NULL,
            state text NOT NULL, archive_name text, created_at timestamptz NOT NULL DEFAULT now())''')
        cur.execute("ALTER TABLE lcoj_dispatch ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now()")
        cur.execute('DROP INDEX IF EXISTS lcoj_dispatch_pair')
        cur.execute("CREATE UNIQUE INDEX lcoj_dispatch_pair ON lcoj_dispatch (lower(username), lower(task_name)) WHERE state NOT IN ('done', 'expired')")
        cur.execute('''CREATE OR REPLACE FUNCTION lcoj_notify_submission() RETURNS trigger AS $$
            BEGIN PERFORM pg_notify('new_submission', NEW.id::text); RETURN NEW; END;
            $$ LANGUAGE plpgsql''')
        cur.execute("SELECT 1 FROM pg_trigger WHERE tgrelid='submissions'::regclass AND tgname='lcoj_submission_notify' AND NOT tgisinternal")
        if cur.fetchone() is None:
            cur.execute('''CREATE TRIGGER lcoj_submission_notify AFTER INSERT ON submissions
                           FOR EACH ROW EXECUTE FUNCTION lcoj_notify_submission()''')
        cur.execute('LISTEN new_submission')


def ranking_push(submission_id, config_file):
    import requests
    from cms.db import SessionGen, Submission
    from cms.service.ProxyService import encode_id
    from cmscommon.datetime import make_timestamp
    with config_file.open('rb') as f:
        cfg = tomllib.load(f)
    auth = (cfg['username'], cfg['password'])
    port = cfg.get('http_port', 8890)
    base = 'http://127.0.0.1:%d/' % port
    with SessionGen() as session:
        sub = session.query(Submission).get(submission_id)
        result = sub.get_result()
        contest = sub.participation.contest
        if sub.participation.hidden or not sub.official:
            return
        users, teams, tasks = {}, {}, {}
        for part in contest.participations:
            if part.hidden:
                continue
            team = part.team
            users[encode_id(part.user.username)] = {'f_name': part.user.first_name, 'l_name': part.user.last_name,
                                                     'team': encode_id(team.code) if team else None}
            if team:
                teams[encode_id(team.code)] = {'name': team.name}
        for task in contest.tasks:
            if task.active_dataset is None:
                continue
            score_type = task.active_dataset.score_type_object
            tasks[encode_id(task.name)] = {'short_name': task.name, 'name': task.title,
                'contest': encode_id(contest.name), 'order': task.num if task.num is not None else task.id,
                'max_score': float(score_type.max_score), 'extra_headers': score_type.ranking_headers,
                'score_precision': task.score_precision, 'score_mode': task.score_mode}
        contest_data = {encode_id(contest.name): {'name': contest.description,
            'begin': int(make_timestamp(contest.main_group.start)), 'end': int(make_timestamp(contest.main_group.stop)),
            'score_precision': contest.score_precision}}
        sub_id = str(sub.id)
        timestamp = make_timestamp(sub.timestamp)
        entities = [('contests', contest_data), ('teams', teams), ('users', users), ('tasks', tasks),
            ('submissions', {sub_id: {'user': encode_id(sub.participation.user.username),
              'task': encode_id(sub.task.name), 'time': int(timestamp)}}),
            ('subchanges', {'%d%ss' % (timestamp, sub_id): {'submission': sub_id, 'time': int(timestamp),
              'score': result.score, 'extra': result.ranking_score_details}})]
        for endpoint, data in entities:
            if data:
                response = requests.put(base + endpoint, json=data, auth=auth, timeout=5)
                response.raise_for_status()


def filename(username, task, ext):
    if not SAFE_NAME.fullmatch(username) or not SAFE_NAME.fullmatch(task) or ext not in ('.cpp', '.pas', '.py'):
        raise ValueError('Unsafe username, task name or extension')
    return '[%s][%s]%s' % (username, task, ext)


def store_result(submission_id, body):
    from cms.db import SessionGen, Submission, Evaluation
    score, failed = parse_log(body)
    with SessionGen() as session:
        sub = session.query(Submission).get(submission_id)
        if sub is None or sub.task.active_dataset is None:
            raise ValueError('Submission or active dataset does not exist')
        result = sub.get_result_or_create()
        session.add(result)
        result.compilation_outcome = 'fail' if failed else 'ok'
        result.compilation_text = ['%s', body]
        result.compilation_stdout = body
        result.score = float(score)
        result.public_score = float(score)
        details = [{'idx': 0, 'outcome': 'Partial', 'text': ['%s', body]}]
        result.score_details = details
        result.public_score_details = details
        result.ranking_score_details = []
        result.scored_at = datetime.utcnow()
        if not failed:
            result.evaluation_outcome = 'ok'
            cases = list(sub.task.active_dataset.testcases.values())
            if cases and not result.evaluations:
                session.add(Evaluation(submission_result=result, testcase=cases[0], outcome='0', text=['%s', body]))
        session.commit()



def deliver_file(submit, name, data):
    tmpdir = submit.parent / '.bridge_tmp'
    retry(tmpdir.mkdir, parents=True, exist_ok=True)
    temp = tmpdir / (uuid.uuid4().hex + '.part')
    try:
        def write_temp():
            with temp.open('wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        retry(write_temp)
        retry(os.replace, temp, submit / name)
    finally:
        if temp.exists():
            retry(temp.unlink)

def scan_submissions(connection, submit, cacher):
    from cms.db import SessionGen, Submission
    with connection.cursor() as cur:
        cur.execute('SELECT submission_id, username, task_name, ext FROM lcoj_dispatch WHERE state = %s', ('preparing',))
        for sid, user, task, ext in cur.fetchall():
            path = submit / filename(user, task, ext)
            if path.exists():
                cur.execute("UPDATE lcoj_dispatch SET state='waiting' WHERE submission_id=%s", (sid,))
            else:
                LOG.error('Submission %s has uncertain delivery; manual reconciliation required', sid)
    with SessionGen() as session:
        for sub in session.query(Submission).order_by(Submission.id):
            if sub.get_result() is not None:
                continue
            user, task = sub.participation.user.username, sub.task.name
            ext = LANGUAGES.get(sub.language)
            if ext is None or len(sub.files) != 1:
                LOG.error('Submission %s has unsupported language or file count', sub.id)
                continue
            name = filename(user, task, ext)
            with connection.cursor() as cur:
                cur.execute("SELECT 1 FROM lcoj_dispatch WHERE submission_id=%s OR (lower(username)=lower(%s) AND lower(task_name)=lower(%s) AND state NOT IN ('done','expired'))", (sub.id, user, task))
                if cur.fetchone():
                    continue
                # Never overwrite files that may belong to an earlier/manual submission.
                if any((submit / filename(user, task, e)).exists() or (submit / 'Logs' / (filename(user, task, e) + '.log')).exists() for e in ('.cpp', '.py', '.pas')):
                    continue
                digest = next(iter(sub.files.values())).digest
                data = cacher.get_file_content(digest)
                cur.execute("INSERT INTO lcoj_dispatch (submission_id,username,task_name,ext,state) VALUES (%s,%s,%s,%s,'preparing')", (sub.id, user, task, ext))
                deliver_file(submit, name, data)
                cur.execute("UPDATE lcoj_dispatch SET state='waiting' WHERE submission_id=%s", (sub.id,))
                LOG.info('Submitted CMS submission %s to Themis', sub.id)


def scan_logs(connection, submit, observations, config_file):
    logs = submit / 'Logs'
    with connection.cursor() as cur:
        cur.execute("SELECT submission_id, username, task_name, ext, state, archive_name FROM lcoj_dispatch WHERE state IN ('waiting','complete') ORDER BY submission_id")
        rows = cur.fetchall()
    for sid, user, task, ext, state, archive_name in rows:
        path = logs / (filename(user, task, ext) + '.log')
        if state == 'complete' and archive_name and (logs / 'Archive' / archive_name).exists():
            with connection.cursor() as cur:
                cur.execute("UPDATE lcoj_dispatch SET state='done' WHERE submission_id=%s", (sid,))
            continue
        if not path.exists():
            continue
        try:
            size = retry(path.stat).st_size
        except OSError:
            continue
        now = time.monotonic()
        old = observations.get(str(path))
        if size <= 0 or not old or old[0] != size:
            observations[str(path)] = (size, now)
            continue
        if now - old[1] < 0.5:
            continue
        try:
            body = decode_log(retry(path.read_bytes))
            if retry(path.stat).st_size != size:
                observations.pop(str(path), None)
                continue
            store_result(sid, body)
            ranking_push(sid, config_file)
            if not archive_name:
                archive_name = datetime.utcnow().strftime('%Y%m%dT%H%M%S%f_') + uuid.uuid4().hex + '_' + path.name
            with connection.cursor() as cur:
                cur.execute("UPDATE lcoj_dispatch SET state='complete', archive_name=%s WHERE submission_id=%s", (archive_name, sid))
            retry(os.replace, path, logs / 'Archive' / archive_name)
            with connection.cursor() as cur:
                cur.execute("UPDATE lcoj_dispatch SET state='done' WHERE submission_id=%s", (sid,))
            observations.pop(str(path), None)
            LOG.info('Processed CMS submission %s', sid)
        except Exception:
            LOG.exception('Failed to process log for submission %s; retaining it for retry', sid)



def archive_file(path, archive):
    if path.exists():
        retry(archive.mkdir, parents=True, exist_ok=True)
        target = archive / (datetime.utcnow().strftime('%Y%m%dT%H%M%S%f_') + uuid.uuid4().hex + '_' + path.name)
        retry(os.replace, path, target)
        return target
    return None


def expire_stale(connection, submit, timeout, config_file, observations=None):
    """Release timed-out dispatches only after recording and archiving evidence."""
    with connection.cursor() as cur:
        cur.execute("SELECT submission_id, username, task_name, ext, created_at < now() - (%s * interval '1 second') FROM lcoj_dispatch WHERE state IN ('preparing','waiting')", (timeout,))
        rows = cur.fetchall()
    for sid, user, task, ext, timed_out in rows:
        try:
            name = filename(user, task, ext)
            log = submit / 'Logs' / (name + '.log')
            error = False
            if observations is not None and log.exists():
                observed = observations.get(str(log))
                if observed and time.monotonic() - observed[1] >= 0.5 and log.stat().st_size == observed[0]:
                    body = decode_log(retry(log.read_bytes))
                    error = bool(re.search(r'^\s*(?:error|lỗi|loi)\s*[:\-]', body, re.I | re.M))
            if not timed_out and not error:
                continue
            reason = 'Themis reported an error' if error else 'Themis grading timed out after %s seconds' % timeout
            note = 'Diem: 0\n%s; submission expired.' % reason
            store_result(sid, note)
            ranking_push(sid, config_file)
            archive = submit / 'Logs' / 'Archive'
            archive_file(submit / name, archive)
            archive_file(submit / 'Logs' / (name + '.log'), archive)
            with connection.cursor() as cur:
                cur.execute("UPDATE lcoj_dispatch SET state='expired' WHERE submission_id=%s", (sid,))
            LOG.warning('Expired submission %s: %s', sid, reason)
        except Exception:
            LOG.exception('Could not expire submission %s; will retry', sid)


def archive_orphan_logs(connection, submit):
    logs = submit / 'Logs'
    with connection.cursor() as cur:
        cur.execute("SELECT username, task_name, ext FROM lcoj_dispatch WHERE state IN ('preparing','waiting','complete')")
        active = {(filename(user, task, ext) + '.log').lower() for user, task, ext in cur.fetchall()}
    for path in logs.glob('*.log'):
        if path.name.lower() not in active:
            archive_file(path, logs / 'Archive')
            LOG.warning('Archived orphan log %s', path.name)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--themis-dir', type=Path, default=Path('/mnt/d/PhongThi/Themis'))
    p.add_argument('--poll-interval', type=float, default=1.0)
    p.add_argument('--once', action='store_true')
    p.add_argument('--grade-timeout', type=float, default=300)
    p.add_argument('--ranking-config', type=Path, default=Path('/opt/cms-run/etc/cms_ranking.toml'))
    args = p.parse_args()
    if args.grade_timeout <= 0:
        p.error('--grade-timeout must be positive')
    if args.poll_interval <= 0:
        p.error('--poll-interval must be positive')
    logging.basicConfig(level=logging.INFO)
    for path in (args.themis_dir / 'Tasks', args.themis_dir / 'Submit', args.themis_dir / 'Submit/Logs/Archive'):
        retry(path.mkdir, parents=True, exist_ok=True)
    from cms.db import custom_psycopg2_connection
    from cms.db.filecacher import FileCacher
    import psycopg2
    cacher = FileCacher()
    connection = custom_psycopg2_connection()
    connection.autocommit = True
    stopping = False
    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM, stop)
    try:
        setup_db(connection)
        observations = {}
        while not stopping:
            try:
                scan_logs(connection, args.themis_dir / 'Submit', observations, args.ranking_config)
                expire_stale(connection, args.themis_dir / 'Submit', args.grade_timeout, args.ranking_config, observations)
                archive_orphan_logs(connection, args.themis_dir / 'Submit')
                scan_submissions(connection, args.themis_dir / 'Submit', cacher)
                if args.once:
                    break
                # Wake on notifications or poll; never use inotify or a filesystem lock.
                ready, _, _ = select.select([connection], [], [], min(args.poll_interval, 2.0))
                if ready:
                    connection.poll()
                    connection.notifies.clear()
            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                LOG.exception('Database disconnected; reconnecting')
                if args.once:
                    raise
                connection.close()
                while not stopping:
                    time.sleep(min(args.poll_interval, 2.0))
                    try:
                        connection = custom_psycopg2_connection()
                        connection.autocommit = True
                        setup_db(connection)
                        break
                    except (psycopg2.OperationalError, psycopg2.InterfaceError):
                        LOG.exception('Database reconnect failed')
            except Exception:
                LOG.exception('Bridge scan failed')
                if args.once:
                    raise
                time.sleep(min(args.poll_interval, 2.0))
    finally:
        connection.close()


if __name__ == '__main__':
    main()
