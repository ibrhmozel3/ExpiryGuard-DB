"""Fills an empty database with a fictional pharmacy, so the tool can be tried in seconds.

All dates are relative to 'today', so the demo always shows every risk level.
Medicine names are generic; prices, barcodes and suppliers are made up.
The demo uses the same database methods as the real commands.
"""

import random
from datetime import datetime, timedelta

from .validation import check_digit


def fake_barcode(number):
    first_twelve = f"8690000{number:05d}"
    return first_twelve + str(check_digit(first_twelve))


PRODUCTS = [
    ("Parasetamol 500mg 20 tb", 4550, "Selcuk Ecza", 40),
    ("Ibuprofen 400mg 20 tb", 6200, "Selcuk Ecza", 10),
    ("Amoksisilin 1000mg 14 tb", 21000, "Hedef Ecza", 5),
    ("Vitamin B12 Surup 150ml", 13875, "Hedef Ecza", 5),
    ("Omeprazol 20mg 28 kps", 9640, "Selcuk Ecza", 10),
    ("Setirizin 10mg 20 tb", 5490, "Alliance", 10),
    ("Metformin 1000mg 100 tb", 12000, "Alliance", 10),
    ("D Vitamini Damla 50ml", 8800, "Hedef Ecza", 5),
    ("Burun Spreyi 15ml", 7425, "Alliance", 5),
    ("Insulin Kalemi 3ml", 64000, "Selcuk Ecza", 10),
    ("Parasetamol 1000mg 10 tb", 5200, "Hedef Ecza", 5),
    ("Magnezyum 365mg 30 tb", 15500, "Hedef Ecza", 5),
]

DEMO_LOTS = [
    (2, "B118", -6, 3), (3, "V901", -20, 5),
    (0, "A2231", 50, 14), (6, "M440", 28, 9), (9, "I077", 75, 2),
    (4, "O310", 150, 12), (7, "D550", 110, 6), (5, "S203", 170, 18),
    (0, "A2310", 262, 40), (1, "F118", 400, 25), (2, "B140", 330, 10),
    (3, "V950", 290, 8), (4, "O355", 520, 20), (5, "S260", 600, 22),
    (6, "M470", 380, 15), (7, "D600", 450, 12), (8, "N101", 240, 30),
    (9, "I090", 300, 6), (10, "K12", 210, 16), (11, "G77", 365, 24),
]

OLD_EXPIRED_LOTS = [(3, "V820", 70, 4), (8, "N060", 38, 3), (3, "V860", 35, 6), (3, "V880", 8, 5)]


def load_demo(db, today):
    """Adds the demo lots and three months of history. Run inside db.transaction()."""
    rng = random.Random(42)
    midnight = datetime(today.year, today.month, today.day)
    start = midnight - timedelta(days=90)

    for number, lot_no, days, qty in DEMO_LOTS:
        name, price, supplier, min_stock = PRODUCTS[number]
        barcode = fake_barcode(number + 1)
        sold = rng.randint(5, 25)
        received = start + timedelta(days=rng.randint(0, 20), hours=9)
        expiry = today + timedelta(days=days)
        db.add_lot(barcode, name, lot_no, expiry, qty + sold, price, supplier, received, min_stock)

        lot = db.find_lot(barcode, lot_no)
        last_day = min((midnight - received).days, (expiry - received.date()).days)
        sales = []
        while sold > 0:
            take = min(sold, rng.randint(1, 3))
            when = received + timedelta(days=rng.randint(1, last_day), hours=rng.randint(0, 9),
                                        minutes=rng.randint(0, 59))
            sales.append((when, take))
            sold -= take
        for when, take in sorted(sales):
            db.sell([(lot, take)], when)

    for number, lot_no, days_ago, qty in OLD_EXPIRED_LOTS:
        name, price, supplier, min_stock = PRODUCTS[number]
        barcode = fake_barcode(number + 1)
        expired_on = midnight - timedelta(days=days_ago)
        db.add_lot(barcode, name, lot_no, expired_on.date(), qty, price, supplier,
                   expired_on - timedelta(days=200), min_stock)
        lot = db.find_lot(barcode, lot_no)
        db.empty_lots([lot], "EXPIRED", expired_on + timedelta(days=1, hours=9), "removed from shelf")
