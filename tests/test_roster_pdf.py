import importlib.util
from pathlib import Path
import tempfile
import unittest

try:
    from openpyxl import Workbook
    import fpdf
except ImportError:
    Workbook = None

spec = importlib.util.spec_from_file_location('gen_accounts', Path(__file__).resolve().parents[1] / 'teacher-tools/gen_accounts.py')
accounts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accounts)


@unittest.skipIf(Workbook is None, 'openpyxl and fpdf2 are required')
class RosterTests(unittest.TestCase):
    def test_excel_headers_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            book = Workbook()
            sheet = book.active
            sheet.merge_cells('A1:B1')
            sheet['A1'] = 'School'
            sheet.merge_cells('A2:B2')
            sheet['A2'] = 'Contestants'
            sheet.append(['Ho dem', 'Ten'])
            for n in range(5):
                sheet.append(['Nguy\u1ec5n V\u0103n', 'An ' + str(n)])
            book.save(root / 'roster.xlsx')
            rows = accounts.read_roster(root / 'roster.xlsx', 'TS')
            self.assertEqual([r['username'] for r in rows], ['TS01', 'TS02', 'TS03', 'TS04', 'TS05'])
            self.assertEqual(rows[0]['name'], 'Nguy\u1ec5n V\u0103n An 0')
            for row in rows:
                row['password'] = 'ABCD2345'
            accounts.write_pdf(rows, 'Ky thi', 'http://192.0.2.1:8888', root / 'tickets.pdf')
            self.assertTrue((root / 'tickets.pdf').read_bytes().startswith(b'%PDF-'))
            self.assertGreater((root / 'tickets.pdf').stat().st_size, 1000)


if __name__ == '__main__':
    unittest.main()
