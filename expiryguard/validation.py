"""Checks every value before it can reach the database.

Nothing from the command line or from a file is trusted. Every parse_
function returns a clean value or raises ValidationError with a clear message.
"""

import calendar
import csv
import os
from datetime import date, datetime

from .models import ValidationError

DIGITS = "0123456789"
MAX_LENGTH = {"name": 80, "lot": 20, "supplier": 60, "product": 80}
MAX_QTY = 100000
MAX_PRICE_TL = 1000000
MAX_FILE_BYTES = 1000000
MAX_ROWS = 5000
REQUIRED_COLUMNS = ["barcode", "name", "lot", "expiry", "qty", "price", "supplier"]


def only_digits(text):
    """True for "123", False for "", "12a", "-5" or "1_000".

    str.isdigit() is not used because it also accepts characters like "²".
    """
    if text == "":
        return False
    for char in text:
        if char not in DIGITS:
            return False
    return True


def short(text):
    """Cuts user input for error messages, so a huge input cannot flood the screen."""
    text = text[:20]
    if not text.isprintable():
        return repr(text)
    return f'"{text}"'


def clean_text(value, field):
    text = " ".join((value or "").split())
    if text == "":
        raise ValidationError(f"{field} is empty")
    if len(text) > MAX_LENGTH[field]:
        raise ValidationError(f"{field} is too long (max {MAX_LENGTH[field]} characters)")
    if not text.isprintable():
        raise ValidationError(f"{field} contains hidden control characters")
    return text


def parse_date(value, field="expiry"):
    """Accepts 2026-11-30, 30.11.2026, or 2026-11 (the last day of that month)."""
    text = (value or "").strip()
    if len(text) > 10:
        raise ValidationError(f"{field} {short(text)} is not a valid date")

    result = None
    for date_format in ["%Y-%m-%d", "%d.%m.%Y"]:
        try:
            result = datetime.strptime(text, date_format).date()
            break
        except ValueError:
            pass

    if result is None:
        try:
            month = datetime.strptime(text, "%Y-%m")
        except ValueError:
            raise ValidationError(f"{field} {short(text)} is not a valid date (use YYYY-MM-DD)")
        last_day = calendar.monthrange(month.year, month.month)[1]
        result = date(month.year, month.month, last_day)

    if result.year < 2000 or result.year > 2099:
        raise ValidationError(f"{field} year {result.year} is out of range")
    return result


def check_digit(first_twelve):
    """EAN-13: digits in odd places count once, digits in even places count 3 times."""
    total = 0
    for position in range(12):
        digit = int(first_twelve[position])
        if position % 2 == 0:
            total += digit
        else:
            total += digit * 3
    return (10 - total % 10) % 10


def parse_barcode(value):
    code = (value or "").strip()
    if len(code) != 13 or not only_digits(code):
        raise ValidationError(f"barcode {short(code)} must be exactly 13 digits")
    if int(code[12]) != check_digit(code[:12]):
        raise ValidationError(f"barcode {code} has a wrong check digit (typo?)")
    return code


def parse_count(value, field, minimum):
    text = (value or "").strip()
    if not only_digits(text) or len(text) > 6:
        raise ValidationError(f"{field} {short(text)} must be a whole number like 5")
    number = int(text)
    if number < minimum or number > MAX_QTY:
        raise ValidationError(f"{field} must be between {minimum} and {MAX_QTY}")
    return number


def parse_qty(value):
    return parse_count(value, "quantity", 1)


def parse_min_stock(value):
    return parse_count(value, "minimum stock", 0)


def parse_price(value):
    """Turns 45, 45.5, 45.50 or the Turkish 45,50 into kuruş: 4550.

    The characters are checked one by one, so "NaN", "-5", "1e9" and "1,000"
    are refused instead of becoming a strange number.
    """
    original = (value or "").strip()
    whole, separator, cents = original.replace(",", ".").partition(".")
    if not only_digits(whole) or len(whole) > 7:
        raise ValidationError(f"price {short(original)} must look like 45.50 or 45,50")
    if separator and (not only_digits(cents) or len(cents) > 2):
        raise ValidationError(f"price {short(original)} must look like 45.50 or 45,50")

    kurus = int(whole) * 100 + int((cents + "00")[:2])
    if kurus > MAX_PRICE_TL * 100:
        raise ValidationError(f"price must be at most {MAX_PRICE_TL} TL")
    return kurus


def parse_row(row):
    """Turns one CSV row (a dict of strings) into the values of one lot."""
    clean = {}
    for key, value in row.items():
        if key is not None and isinstance(value, str):
            clean[key.strip().lower()] = value

    return {
        "barcode": parse_barcode(clean.get("barcode")),
        "name": clean_text(clean.get("name"), "name"),
        "lot_no": clean_text(clean.get("lot"), "lot"),
        "expiry": parse_date(clean.get("expiry")),
        "qty": parse_qty(clean.get("qty")),
        "price": parse_price(clean.get("price")),
        "supplier": clean_text(clean.get("supplier"), "supplier"),
    }


def read_delivery(path):
    """Reads a supplier's CSV file. Returns (good rows, problems).

    Each problem is a text like "line 4: barcode ... must be exactly 13 digits".
    Files saved by Turkish Excel use ';' instead of ',', so both are accepted.
    """
    if not os.path.isfile(path):
        raise ValidationError(f"file {path} does not exist")
    if not path.lower().endswith(".csv"):
        raise ValidationError("the delivery file must be a .csv file")
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValidationError(f"{path} is larger than {MAX_FILE_BYTES // 1000000} MB")

    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise ValidationError(f"{path} is not a UTF-8 text file")

    if "\x00" in text:
        raise ValidationError(f"{path} is not a text file")
    lines = text.splitlines()
    if not lines:
        raise ValidationError(f"{path} is empty")
    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    reader = csv.DictReader(lines, delimiter=delimiter)

    columns = [(name or "").strip().lower() for name in (reader.fieldnames or [])]
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        raise ValidationError(f"{path} is missing columns: {', '.join(missing)}")

    if len(lines) > MAX_ROWS + 1:
        raise ValidationError(f"{path} has more than {MAX_ROWS} rows")

    rows, problems = [], []
    try:
        for row in reader:
            try:
                rows.append((reader.line_num, parse_row(row)))
            except ValidationError as error:
                problems.append(f"line {reader.line_num}: {error}")
    except csv.Error as error:
        raise ValidationError(f"{path} is not a valid CSV file ({error})")
    return rows, problems
