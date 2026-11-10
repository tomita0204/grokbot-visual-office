import sqlite3
import tempfile
import unittest
from pathlib import Path
from server.ledger import read_ledger

ROOT = Path(__file__).resolve().parents[2]


class LedgerTest(unittest.TestCase):
    def test_select_open_and_latest_by_id(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'tmp') as tmp:
            path = Path(tmp) / 'fixture.db'
            with sqlite3.connect(path) as db:
                db.executescript('''
                    CREATE TABLE cases (id INTEGER, title TEXT, status TEXT, stage TEXT, owner TEXT, risk TEXT, due_at TEXT, updated_at TEXT);
                    CREATE TABLE approvals (id INTEGER, case_id INTEGER, subject TEXT, requested_by TEXT, requested_at TEXT, state TEXT);
                    CREATE TABLE case_events (id INTEGER, case_id INTEGER, event TEXT, actor TEXT, created_at TEXT);
                    INSERT INTO cases VALUES (1,'架空案件','Done','closed',NULL,NULL,NULL,'2026-11-10T00:00:00Z');
                    INSERT INTO approvals VALUES (1,1,'架空質問','担当','2026-11-10T00:00:00Z','open');
                    INSERT INTO approvals VALUES (2,1,'完了済み','担当','2026-11-10T00:00:00Z','approved');
                    INSERT INTO case_events VALUES (1,1,'RESULT','担当','2026-11-10T00:00:00Z');
                    INSERT INTO case_events VALUES (2,1,'ACCEPT','受付','2026-11-10T00:00:00Z');
                ''')
            got = read_ledger(path)
            self.assertEqual(len(got['approvals']), 1)
            self.assertEqual(got['latest'][0]['event'], 'ACCEPT')
            self.assertEqual(got['results'][0]['event'], 'RESULT')

    def test_missing_database_is_not_created(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'tmp') as tmp:
            path = Path(tmp) / 'missing.db'
            with self.assertRaises(sqlite3.OperationalError):
                read_ledger(path)
            self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()

class LedgerTimeTest(unittest.TestCase):
    def test_utc_seconds_and_fractions(self):
        from server.ledger import normalize_ledger_time, parse_ledger_time
        self.assertEqual(normalize_ledger_time('2026-11-10T11:42:11Z'), '2026-11-10T11:42:11Z')
        self.assertEqual(normalize_ledger_time('2026-11-10T11:42:11.640Z'), '2026-11-10T11:42:11Z')
        for invalid in ('2026-11-10 11:42:11', '2026-11-10T11:42:11+09:00', '2026-02-30T00:00:00Z', '', None):
            self.assertIsNone(parse_ledger_time(invalid))
            self.assertIsNone(normalize_ledger_time(invalid))
