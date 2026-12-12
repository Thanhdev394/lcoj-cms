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
