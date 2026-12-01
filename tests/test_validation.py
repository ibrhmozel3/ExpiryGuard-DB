import os
import tempfile
import unittest
from datetime import date

from expiryguard.models import ValidationError
from expiryguard.validation import (
    check_digit, clean_text, parse_barcode, parse_date, parse_price, parse_qty, read_delivery,
)


class TestValues(unittest.TestCase):
    def test_check_digit(self):
        self.assertEqual(check_digit("869000000001"), 2)
        self.assertEqual(parse_barcode(" 8690000000012 "), "8690000000012")

    def test_bad_barcodes(self):
        for value in ["8690000000013", "123", "86900000000a2", "", "８６９０００００００００１２"]:
            with self.assertRaises(ValidationError):
                parse_barcode(value)

    def test_dates(self):
        self.assertEqual(parse_date("2026-11-30"), date(2026, 11, 30))
        self.assertEqual(parse_date("30.11.2026"), date(2026, 11, 30))
        self.assertEqual(parse_date("2028-02"), date(2028, 2, 29))
        for value in ["2026-02-30", "2026-13", "tomorrow", "1800-01-01", "2026-11-30x"]:
            with self.assertRaises(ValidationError):
                parse_date(value)

    def test_prices_become_kurus(self):
        self.assertEqual(parse_price("45"), 4500)
        self.assertEqual(parse_price("45,5"), 4550)
        self.assertEqual(parse_price("45.50"), 4550)
        for value in ["-5", "NaN", "1e9", "1,000", "1.000.00", "", "45.555", "99999999"]:
            with self.assertRaises(ValidationError):
                parse_price(value)

    def test_quantities(self):
        self.assertEqual(parse_qty("12"), 12)
        for value in ["0", "-3", "2.5", "1_000", "abc", "1000001"]:
            with self.assertRaises(ValidationError):
                parse_qty(value)

    def test_text(self):
        self.assertEqual(clean_text("  Parol   500 ", "name"), "Parol 500")
        with self.assertRaises(ValidationError):
            clean_text("bad\x1b[31mname", "name")
        with self.assertRaises(ValidationError):
            clean_text("x" * 81, "name")


class TestDeliveryFile(unittest.TestCase):
    def write(self, text, name="delivery.csv"):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_turkish_excel_file(self):
        path = self.write("barcode;name;lot;expiry;qty;price;supplier\n"
                          "8690000000012;Parol;A1;2027-10;5;45,50;Selçuk\n")
        rows, problems = read_delivery(path)
        self.assertEqual(problems, [])
        self.assertEqual(rows[0][1]["price"], 4550)

    def test_bad_lines_are_reported_with_line_numbers(self):
        path = self.write("barcode,name,lot,expiry,qty,price,supplier\n"
                          "8690000000012,Parol,A1,2027-10,5,45.50,S\n"
                          "8690000000013,Parol,A2,2027-10,5,45.50,S\n")
        rows, problems = read_delivery(path)
        self.assertEqual(len(rows), 1)
        self.assertTrue(problems[0].startswith("line 3:"))

    def test_refused_files(self):
        with self.assertRaises(ValidationError):
            read_delivery("missing.csv")
        with self.assertRaises(ValidationError):
            read_delivery(self.write("barcode,name\n1,2\n"))
        with self.assertRaises(ValidationError):
            read_delivery(self.write("x", name="delivery.txt"))


if __name__ == "__main__":
    unittest.main()
