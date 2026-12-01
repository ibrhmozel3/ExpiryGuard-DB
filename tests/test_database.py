import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime

from expiryguard import demo, rules
from expiryguard.database import PharmacyDB
from expiryguard.models import DatabaseError, StockError, ValidationError

TODAY = date(2026, 11, 25)
NOW = datetime(2026, 11, 25, 10, 0)
PAROL = "8690000000012"


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.db = PharmacyDB(":memory:")

    def tearDown(self):
        self.db.close()

    def add(self, lot_no, expiry, qty, name="Parasetamol 500mg", barcode=PAROL, price=4550, supplier="Selcuk"):
        with self.db.transaction():
            return self.db.add_lot(barcode, name, lot_no, expiry, qty, price, supplier, NOW)

    def test_add_and_join(self):
        self.assertEqual(self.add("A1", date(2027, 1, 14), 14), "added")
        lot = self.db.lots(PAROL)[0]
        self.assertEqual((lot.name, lot.supplier, lot.qty), ("Parasetamol 500mg", "Selcuk", 14))

    def test_same_lot_adds_boxes_but_conflicts_are_refused(self):
        self.add("A1", date(2027, 1, 14), 14)
        self.assertEqual(self.add("A1", date(2027, 1, 14), 6), "increased")
        self.assertEqual(self.db.lots(PAROL)[0].qty, 20)
        with self.assertRaises(ValidationError):
            self.add("A1", date(2027, 2, 1), 1)
        with self.assertRaises(ValidationError):
            self.add("A2", date(2027, 2, 1), 1, name="Another Name")
        with self.assertRaises(ValidationError):
            self.add("B1", date(2027, 2, 1), 1, barcode="8690000000029")

    def test_failed_change_is_rolled_back(self):
        self.add("A1", date(2027, 1, 14), 14)
        lot = self.db.lots(PAROL)[0]
        with self.assertRaises(StockError):
            with self.db.transaction():
                self.db.sell([(lot, 4)], NOW)
                self.db.sell([(lot, 99)], NOW)
        self.assertEqual(self.db.lots(PAROL)[0].qty, 14)
        self.assertEqual(len(self.db.history(PAROL, 10)), 1)

    def test_ctrl_c_is_rolled_back(self):
        self.add("A1", date(2027, 1, 14), 14)
        lot = self.db.lots(PAROL)[0]
        with self.assertRaises(KeyboardInterrupt):
            with self.db.transaction():
                self.db.sell([(lot, 4)], NOW)
                raise KeyboardInterrupt
        self.assertEqual(self.db.lots(PAROL)[0].qty, 14)

    def test_changes_need_a_transaction(self):
        with self.assertRaises(RuntimeError):
            self.db.add_lot(PAROL, "Parol", "A1", date(2027, 1, 1), 1, 100, "S", NOW)

    def test_database_rules(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("INSERT INTO lots (barcode, lot_no, expiry, qty, price, supplier_id) "
                                 "VALUES ('999', 'X', '2027-01-01', 1, 1, 1)")
        self.add("A1", date(2027, 1, 14), 14)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("UPDATE lots SET qty = -1")

    def test_sql_injection_is_just_text(self):
        name = "x'); DROP TABLE lots; --"
        self.add("A1", date(2027, 1, 14), 1, name=name)
        self.assertEqual(self.db.lots()[0].name, name)

    def test_sale_and_fefo_together(self):
        self.add("OLD", date(2027, 1, 14), 14)
        self.add("NEW", date(2027, 8, 14), 40)
        plan = rules.plan_sale(self.db.lots(PAROL), 16, TODAY)
        with self.db.transaction():
            self.db.sell(plan, NOW)
        self.assertEqual([lot.qty for lot in self.db.lots(PAROL)], [38])

    def test_delete_lot(self):
        self.add("A1", date(2027, 1, 14), 5)
        lot = self.db.find_lot(PAROL, "A1")
        with self.db.transaction():
            self.db.delete_lot(lot)
        self.assertIsNone(self.db.find_lot(PAROL, "A1"))
        self.assertEqual(self.db.medicines(), [])

    def test_lot_with_sales_cannot_be_deleted(self):
        self.add("A1", date(2027, 1, 14), 5)
        lot = self.db.find_lot(PAROL, "A1")
        with self.db.transaction():
            self.db.sell([(lot, 1)], NOW)
        with self.assertRaises(StockError):
            with self.db.transaction():
                self.db.delete_lot(lot)

    def test_monthly_report_query(self):
        self.add("A1", date(2026, 11, 1), 3)
        with self.db.transaction():
            self.db.empty_lots(self.db.lots(), "EXPIRED", NOW, "removed")
        losses = self.db.biggest_losses("2026-11")
        self.assertEqual(losses[0][2:], (3, 3 * 4550))

    def test_demo_loads(self):
        with self.db.transaction():
            demo.load_demo(self.db, TODAY)
        self.assertEqual(self.db.count_lots(), 20)


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.folder, name)

    def test_missing_database(self):
        with self.assertRaises(DatabaseError):
            PharmacyDB(self.path("none.db"))

    def test_foreign_files_are_refused(self):
        with open(self.path("text.db"), "w") as f:
            f.write("hello")
        with self.assertRaises(DatabaseError):
            PharmacyDB(self.path("text.db"))
        other = sqlite3.connect(self.path("other.db"))
        other.execute("CREATE TABLE x (a)")
        other.commit()
        other.close()
        with self.assertRaises(DatabaseError):
            PharmacyDB(self.path("other.db"))

    def test_backup_and_restore(self):
        db = PharmacyDB(self.path("main.db"), create=True)
        with db.transaction():
            demo.load_demo(db, TODAY)
        db.backup_to(self.path("copy.db"))
        with self.assertRaises(DatabaseError):
            db.backup_to(self.path("copy.db"))

        empty = PharmacyDB(self.path("empty.db"), create=True)
        empty.restore_from(PharmacyDB(self.path("copy.db")))
        self.assertEqual(empty.count_lots(), 20)
        empty.close()
        db.close()


if __name__ == "__main__":
    unittest.main()
