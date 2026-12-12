import csv
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'teacher-tools'))
spec = importlib.util.spec_from_file_location('export_results', ROOT / 'teacher-tools/export_results.py')
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


class ExportTest(unittest.TestCase):
    def test_csv_tie_at_boundary(self):
        task = types.SimpleNamespace(name='BAI1', num=0, id=1)
        contest = types.SimpleNamespace(tasks=[task])
        parts = []
        for username, score in [('TS01', 100), ('TS02', 90), ('TS03', 90)]:
            user = types.SimpleNamespace(username=username, first_name='Nguy\u1ec5n', last_name='An')
            result = types.SimpleNamespace(score=score)
            submission = types.SimpleNamespace(official=True, task=task, get_result=lambda result=result: result)
            parts.append(types.SimpleNamespace(user=user, submissions=[submission]))
        class Query:
            def get(self, value): return contest
            def filter_by(self, **kwargs): return self
            def all(self): return parts
        class Session:
            def get(self, *args): return contest
            def query(self, *args): return Query()
        class Context:
            def __enter__(self): return Session()
            def __exit__(self, *args): pass
        db = types.ModuleType('cms.db')
        db.SessionGen = Context
        db.Contest = type('Contest', (), {})
        db.Participation = type('Participation', (), {})
        db.Submission = type('Submission', (), {})
        cms = types.ModuleType('cms')
        cms.db = db
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {'cms': cms, 'cms.db': db}):
            path = Path(directory) / 'results.csv'
            exporter.export(1, 2, path)
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
            with path.open(encoding='utf-8-sig', newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r['Hang'] for r in rows], ['1', '2', '2'])
            self.assertEqual(rows[2]['Ket_qua'], 'TRUNG TUYEN')
            self.assertIn('CANH BAO DONG DIEM', rows[1]['Ghi_chu'])
            self.assertEqual(rows[1]['Ghi_chu'], rows[2]['Ghi_chu'])


if __name__ == '__main__':
    unittest.main()

class PendingTest(unittest.TestCase):
    def test_pending_refused_before_file_creation_and_override(self):
        task = types.SimpleNamespace(name='A', num=0, id=1)
        contest = types.SimpleNamespace(tasks=[task])
        sub = types.SimpleNamespace(official=True, task=task, get_result=lambda: None)
        part = types.SimpleNamespace(user=types.SimpleNamespace(username='X', first_name='A', last_name='B'), submissions=[sub])
        class Query:
            def get(self, value): return contest
            def filter_by(self, **kwargs): return self
            def all(self): return [part]
        class Session:
            def query(self, *args): return Query()
        class Context:
            def __enter__(self): return Session()
            def __exit__(self, *args): pass
        db = types.ModuleType('cms.db')
        db.SessionGen, db.Contest, db.Participation, db.Submission = Context, object, object, object
        cms = types.ModuleType('cms')
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {'cms': cms, 'cms.db': db}):
            path = Path(directory) / 'out.csv'
            with self.assertRaisesRegex(ValueError, 'Pending'):
                exporter.export(1, 1, path)
            self.assertFalse(path.exists())
            exporter.export(1, 1, path, allow_pending=True)
            self.assertTrue(path.exists())
