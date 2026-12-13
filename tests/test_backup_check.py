"""Validation tests for src/backup_check.py. Run from the project folder:
    python3 -m unittest -v tests/test_backup_check.py
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import backup_check as bc  # noqa: E402


def good_row(**overrides):
    row = {"backup_id": "T1", "system": "crm-db", "backup_date": "2026-12-12",
           "status": "completed", "size_mb": "100"}
    row.update(overrides)
    return row


class BackupCheckTests(unittest.TestCase):

    def test_T1_normal_row_is_valid(self):
        self.assertEqual(bc.validate(good_row()), [])

    def test_T2_missing_status_is_invalid(self):
        self.assertIn("missing status", bc.validate(good_row(status="")))

    def test_T3_unknown_status_is_invalid(self):
        problems = bc.validate(good_row(status="maybe"))
        self.assertTrue(any("unknown status" in p for p in problems))

    def test_T4_bad_date_format_is_invalid(self):
        self.assertIn("backup_date is not YYYY-MM-DD",
                      bc.validate(good_row(backup_date="12/12/2026")))

    def test_T5_repeat_is_duplicate_and_first_is_kept(self):
        kept, dups = bc.remove_duplicates([good_row(backup_id="A"), good_row(backup_id="B")])
        self.assertEqual([r["backup_id"] for r in kept], ["A"])
        self.assertEqual([r["backup_id"] for r in dups], ["B"])

    def test_T6_decision_rules_for_each_case(self):
        valid = [good_row(system="a", status="completed", backup_id="A1"),
                 good_row(system="b", status="failed", backup_id="B1")]
        invalid = [good_row(system="c", status="", backup_id="C1")]
        out = bc.decide(["a", "b", "c", "d"], valid, invalid, "2026-12-12")
        self.assertEqual([r["result"] for r in out], ["OK", "FAILED", "NEEDS_REVIEW", "MISSING"])

    def test_T7_transient_failure_recovers_on_retry(self):
        src = bc.MockBackupSource(bc.DATA_DIR / "backup_metadata.csv", fail_first_n=1)
        rows = bc.with_retries("read", src.read_rows)
        self.assertEqual(len(rows), 5)
        self.assertEqual(src.calls, 2)

    def test_T8_retries_stop_at_the_limit(self):
        src = bc.MockBackupSource(bc.DATA_DIR / "backup_metadata.csv", fail_first_n=99)
        with self.assertRaises(RuntimeError):
            bc.with_retries("read", src.read_rows)
        self.assertEqual(src.calls, bc.MAX_ATTEMPTS)

    def test_T9_real_data_end_to_end(self):
        self.assertEqual(bc.run("2026-12-12"), 0)
        import csv
        with open(bc.OUTPUT_DIR / "decisions.csv", newline="", encoding="utf-8") as f:
            results = {r["system"]: r["result"] for r in csv.DictReader(f)}
        self.assertEqual(results, {
            "crm-db": "OK",
            "billing-db": "OK",
            "file-store": "FAILED",
            "hr-db": "NEEDS_REVIEW",
            "web-assets": "MISSING",
        })


if __name__ == "__main__":
    unittest.main(verbosity=2)
