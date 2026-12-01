import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import cli
from expiryguard.database import PharmacyDB

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


class TestCli(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "test.db")

    def run_cli(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(list(words) + ["--db", self.db, "--today", "2026-11-25"])
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue() + err.getvalue()

    def lots(self):
        db = PharmacyDB(self.db)
        count = db.count_lots()
        db.close()
        return count

    def test_demo_check_and_sell_with_alert(self):
        self.assertEqual(self.run_cli("demo")[0], 0)
        code, text = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("ALERT: 2 expired lot(s)", text)

        code, text = self.run_cli("sell", "parasetamol", "500", "--qty", "16")
        self.assertEqual(code, 0)
        self.assertIn("take  14 from lot A2231", text)
        self.assertIn("ALERT: Parasetamol 500mg 20 tb has 38 sellable boxes left", text)

        code, text = self.run_cli("sell", "parasetamol", "500", "--qty", "60")
        self.assertEqual(code, 1)
        self.assertIn("only 38 sellable boxes", text)

    def test_receive_copies_price_and_supplier(self):
        self.run_cli("demo")
        self.run_cli("sell", "insulin", "--qty", "8")
        code, text = self.run_cli("receive", "insulin", "--lot", "I120", "--expiry", "2027-12-31", "--qty", "20")
        self.assertEqual(code, 0)
        self.assertIn("640,00 TL each from Selcuk Ecza", text)
        code, text = self.run_cli("receive", "insulin", "--lot", "I121", "--qty", "1")
        self.assertEqual(code, 1)
        self.assertIn("expiry date is needed", text)

    def test_lot_follows_the_links(self):
        self.run_cli("demo")
        self.run_cli("sell", "parasetamol", "500", "--qty", "16")
        code, text = self.run_cli("lot", "parasetamol", "500", "--lot", "a2231")
        self.assertEqual(code, 0)
        self.assertIn("->  medicines: Parasetamol 500mg 20 tb", text)
        self.assertIn("->  suppliers: Selcuk Ecza", text)
        self.assertIn("SELL       14 boxes", text)
        self.assertEqual(self.run_cli("lot", "parasetamol", "500", "--lot", "ZZZ")[0], 1)

    def test_demo_refuses_to_overwrite(self):
        self.run_cli("demo")
        self.assertEqual(self.run_cli("demo")[0], 1)

    def test_bad_arguments_give_one_clear_error(self):
        for words in [("sell", "x", "--qty", "-5"), ("add", "123"), ("report", "--month", "2026-13"),
                      ("check", "--today", "31.02.2026")]:
            code, text = self.run_cli(*words)
            self.assertEqual(code, 2)
            self.assertTrue(text.startswith("error:"))
            self.assertNotIn("Traceback", text)

    def test_missing_database_is_not_created_by_check(self):
        code, text = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.db))

    def test_import_is_all_or_nothing(self):
        code, text = self.run_cli("import", os.path.join(SAMPLES, "delivery_bad.csv"), "--apply")
        self.assertEqual(code, 1)
        self.assertIn("line 3:", text)
        self.assertFalse(os.path.exists(self.db) and self.lots() > 0)

        good = os.path.join(SAMPLES, "delivery.csv")
        self.assertEqual(self.run_cli("import", good)[0], 0)
        self.assertEqual(self.lots(), 0)
        self.assertEqual(self.run_cli("import", good, "--apply")[0], 0)
        self.assertEqual(self.lots(), 3)
        code, text = self.run_cli("import", good, "--apply")
        self.assertEqual(code, 1)
        self.assertIn("imported before", text)
        self.assertEqual(self.lots(), 3)

    def test_remove_expired_needs_apply(self):
        self.run_cli("demo")
        self.run_cli("remove-expired")
        self.assertEqual(self.lots(), 20)
        self.run_cli("remove-expired", "--apply")
        self.assertEqual(self.lots(), 18)


if __name__ == "__main__":
    unittest.main()
