import unittest
from datetime import date, timedelta

from expiryguard import rules
from expiryguard.models import Lot, StockError

TODAY = date(2026, 11, 25)


def make(lot_no, days, qty, supplier="Selcuk Ecza", barcode="8690000000012"):
    return Lot(None, barcode, "Parasetamol 500mg", lot_no, TODAY + timedelta(days=days), qty, 4550, supplier)


class TestRisk(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(rules.classify(make("A", -1, 1), TODAY), rules.EXPIRED)
        self.assertEqual(rules.classify(make("A", 0, 1), TODAY), rules.RETURN)
        self.assertEqual(rules.classify(make("A", 90, 1), TODAY), rules.RETURN)
        self.assertEqual(rules.classify(make("A", 91, 1), TODAY), rules.SELL_FIRST)
        self.assertEqual(rules.classify(make("A", 180, 1), TODAY), rules.SELL_FIRST)
        self.assertEqual(rules.classify(make("A", 181, 1), TODAY), rules.OK)


class TestFefo(unittest.TestCase):
    def test_oldest_lot_first_and_split(self):
        lots = [make("NEW", 262, 40), make("OLD", 50, 14)]
        plan = rules.plan_sale(lots, 16, TODAY)
        self.assertEqual([(lot.lot_no, take) for lot, take in plan], [("OLD", 14), ("NEW", 2)])

    def test_expired_lot_is_never_sold(self):
        lots = [make("EXP", -3, 10), make("GOOD", 30, 5)]
        plan = rules.plan_sale(lots, 5, TODAY)
        self.assertEqual([lot.lot_no for lot, _ in plan], ["GOOD"])
        with self.assertRaises(StockError):
            rules.plan_sale(lots, 6, TODAY)

    def test_plan_changes_nothing(self):
        lots = [make("A", 10, 5)]
        rules.plan_sale(lots, 3, TODAY)
        self.assertEqual(lots[0].qty, 5)


class TestSearchAndAlerts(unittest.TestCase):
    MEDICINES = [("8690000000012", "Parasetamol 500mg", 40),
                 ("8690000000111", "Parasetamol 1000mg", 5),
                 ("8690000000029", "İbuprofen 400mg", 10)]

    def test_find_by_words_and_barcode(self):
        self.assertEqual(rules.find_medicine(self.MEDICINES, "para 500")[0], "8690000000012")
        self.assertEqual(rules.find_medicine(self.MEDICINES, "ibuprofen")[0], "8690000000029")
        self.assertEqual(rules.find_medicine(self.MEDICINES, "8690000000111")[1], "Parasetamol 1000mg")

    def test_ambiguous_or_unknown(self):
        with self.assertRaises(StockError):
            rules.find_medicine(self.MEDICINES, "para")
        with self.assertRaises(StockError):
            rules.find_medicine(self.MEDICINES, "aspirin")

    def test_stock_alert_changes_with_input(self):
        self.assertIsNone(rules.stock_alert("Parol", 41, 40, "Selcuk"))
        self.assertIn("reorder from Selcuk", rules.stock_alert("Parol", 40, 40, "Selcuk"))
        self.assertIn("out of stock", rules.stock_alert("Parol", 0, 0, None))
        self.assertIsNone(rules.stock_alert("Parol", 3, 0, None))

    def test_returns_by_supplier(self):
        lots = [make("A", 20, 1, "Selçuk Ecza"), make("B", 20, 1, "Alliance"), make("C", 200, 1)]
        self.assertEqual([lot.lot_no for lot in rules.lots_to_return(lots, TODAY, "selcuk")], ["A"])


if __name__ == "__main__":
    unittest.main()
