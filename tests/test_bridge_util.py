import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bridge'))
spec = importlib.util.spec_from_file_location('themis_bridge', ROOT / 'bridge/themis_bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class BridgeUtilTest(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(bridge.filename('TS01', 'BAI1', '.cpp'), '[TS01][BAI1].cpp')
        for name in ('../a', 'a]b', ''):
            with self.assertRaises(ValueError):
                bridge.filename(name, 'BAI1', '.cpp')

    def test_retry(self):
        calls = []
        def operation():
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError('temporarily unavailable')
            return 5
        with patch.object(bridge.time, 'sleep'):
            self.assertEqual(bridge.retry(operation), 5)
        self.assertEqual(len(calls), 3)


if __name__ == '__main__':
    unittest.main()

class DispatchTest(unittest.TestCase):
    def test_expire_and_archive(self):
        import tempfile
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as root:
            submit = Path(root) / 'Submit'
            logs = submit / 'Logs'
            logs.mkdir(parents=True)
            name = bridge.filename('TS01', 'A', '.cpp')
            (submit / name).write_text('source')
            (logs / (name + '.log')).write_text('unfinished')
            cur = MagicMock()
            cur.fetchall.return_value = [(1, 'TS01', 'A', '.cpp', True)]
            conn = MagicMock()
            conn.cursor.return_value.__enter__.return_value = cur
            with patch.object(bridge, 'store_result') as store, patch.object(bridge, 'ranking_push'):
                bridge.expire_stale(conn, submit, 300, Path('config'))
            self.assertIn('Diem: 0', store.call_args.args[1])
            self.assertIn('timed out', store.call_args.args[1])
            self.assertEqual(len(list((logs / 'Archive').iterdir())), 2)
            self.assertIn("state='expired'", cur.execute.call_args.args[0])

    def test_error_log_and_orphan(self):
        import tempfile
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as root:
            submit = Path(root) / 'Submit'
            logs = submit / 'Logs'
            logs.mkdir(parents=True)
            path = logs / '[TS][A].cpp.log'
            path.write_text('Error: judge failed')
            cur = MagicMock()
            conn = MagicMock()
            conn.cursor.return_value.__enter__.return_value = cur
            cur.fetchall.return_value = [(2, 'TS', 'A', '.cpp', False)]
            with patch.object(bridge, 'store_result') as store, patch.object(bridge, 'ranking_push'):
                bridge.expire_stale(conn, submit, 300, Path('config'), {str(path): (path.stat().st_size, 0)})
            self.assertIn('reported an error', store.call_args.args[1])
            (logs / 'orphan.log').write_text('orphan')
            cur.fetchall.return_value = []
            bridge.archive_orphan_logs(conn, submit)
            self.assertFalse((logs / 'orphan.log').exists())
            self.assertEqual(len(list((logs / 'Archive').iterdir())), 2)

    def test_delivery_is_atomic_and_outside_submit(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            submit = Path(root) / 'Submit'
            submit.mkdir()
            replace = bridge.os.replace
            def check(source, target):
                self.assertEqual(source.parent, submit.parent / '.bridge_tmp')
                self.assertEqual(source.suffix, '.part')
                self.assertEqual(list(submit.iterdir()), [])
                replace(source, target)
            with patch.object(bridge.os, 'replace', side_effect=check):
                bridge.deliver_file(submit, '[TS][A].cpp', b'hello')
            self.assertEqual((submit / '[TS][A].cpp').read_bytes(), b'hello')

    def test_schema_migration_has_case_insensitive_active_index(self):
        from unittest.mock import MagicMock
        connection = MagicMock()
        cur = connection.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [(True,), (1,)]
        bridge.setup_db(connection)
        sql = '\n'.join(call.args[0] for call in cur.execute.call_args_list)
        self.assertIn('ADD COLUMN IF NOT EXISTS created_at', sql)
        self.assertIn('lower(username), lower(task_name)', sql)
        self.assertIn("'done', 'expired'", sql)

    def test_batch_format_and_safe_wsl_shutdown(self):
        for path in (ROOT / 'windows-host').glob('*.bat'):
            data = path.read_bytes()
            self.assertTrue(data.isascii())
            self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
            self.assertEqual(data.count(b'\n'), data.count(b'\r\n'))
            self.assertNotIn(b'wmic', data.lower())
        start = (ROOT / 'windows-host/2_MO_PHONG_THI.bat').read_text()
        stop = (ROOT / 'windows-host/3_TAT_PHONG_THI.bat').read_text()
        self.assertIn('sleep infinity', start)
        self.assertIn('-u root', start)
        self.assertIn('wsl --terminate CMS-PhongThi', stop)
        self.assertNotIn('wsl --shutdown', stop)
        self.assertIn('portproxy delete', stop)
