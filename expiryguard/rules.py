"""Business rules of the pharmacy. No database code here: the rules work on Lot objects."""

from .models import StockError

RETURN_DAYS = 90
SELL_FIRST_DAYS = 180

EXPIRED = "EXPIRED"
RETURN = "RETURN"
SELL_FIRST = "SELL_FIRST"
OK = "OK"
RISK_LEVELS = [EXPIRED, RETURN, SELL_FIRST, OK]

RISK_LABELS = {
    EXPIRED: "Expired - remove from shelf",
    RETURN: f"Return to supplier (expires within {RETURN_DAYS} days)",
    SELL_FIRST: f"Sell first (expires within {SELL_FIRST_DAYS} days)",
    OK: "OK",
}


def classify(lot, today):
    days = lot.days_left(today)
    if days < 0:
        return EXPIRED
    if days <= RETURN_DAYS:
        return RETURN
    if days <= SELL_FIRST_DAYS:
        return SELL_FIRST
    return OK


def by_expiry(lot):
    return (lot.expiry, lot.lot_no)


def group_by_risk(lots, today):
    """Returns {"EXPIRED": [...], "RETURN": [...], "SELL_FIRST": [...], "OK": [...]}."""
    groups = {}
    for risk in RISK_LEVELS:
        groups[risk] = []
    for lot in sorted(lots, key=by_expiry):
        groups[classify(lot, today)].append(lot)
    return groups


TURKISH_LETTERS = {"ç": "c", "ğ": "g", "ı": "i", "İ": "i", "ö": "o", "ş": "s", "ü": "u",
                   "Ç": "c", "Ğ": "g", "I": "i", "Ö": "o", "Ş": "s", "Ü": "u"}


def normalize(text):
    """'Selçuk ECZA' -> 'selcuk ecza', so users can type with or without Turkish letters."""
    result = ""
    for char in text.strip():
        result += TURKISH_LETTERS.get(char, char)
    return result.lower()


def find_medicine(medicines, query):
    """Finds ONE medicine by barcode or by words of its name. Returns (barcode, name, min_stock).

    "para 500" matches "Parasetamol 500mg": every typed word must be in the name.
    If several medicines match, we stop instead of guessing.
    """
    query = query.strip()
    if query == "":
        raise StockError("empty product name")

    if len(query) == 13 and query.isdigit():
        matches = [medicine for medicine in medicines if medicine[0] == query]
    else:
        words = normalize(query).split()
        matches = []
        for medicine in medicines:
            name = normalize(medicine[1])
            if all(word in name for word in words):
                matches.append(medicine)

    if len(matches) == 0:
        raise StockError(f"no medicine matches '{query}'")
    if len(matches) > 1:
        lines = [f"'{query}' matches {len(matches)} medicines:"]
        for barcode, name, _ in matches:
            lines.append(f"  {name:<30} barcode {barcode}")
        lines.append("Type more of the name (for example the strength, like \"500\") or use the barcode.")
        raise StockError("\n".join(lines))
    return matches[0]


def sellable(lots, today):
    return [lot for lot in sorted(lots, key=by_expiry) if lot.days_left(today) >= 0]


def sellable_qty(lots, today):
    total = 0
    for lot in sellable(lots, today):
        total += lot.qty
    return total


def plan_sale(lots, qty, today):
    """FEFO (First Expiry, First Out): decides which lots a sale takes boxes from.

    Expired lots are never sold. One sale can use several lots.
    Nothing is changed here. Returns a list of (lot, boxes_taken).
    """
    available = sellable_qty(lots, today)
    if qty > available:
        raise StockError(f"only {available} sellable boxes in stock, cannot sell {qty}")

    plan = []
    remaining = qty
    for lot in sellable(lots, today):
        take = min(lot.qty, remaining)
        plan.append((lot, take))
        remaining -= take
        if remaining == 0:
            break
    return plan


def lots_to_return(lots, today, supplier=None):
    result = []
    for lot in sorted(lots, key=by_expiry):
        if classify(lot, today) != RETURN:
            continue
        if supplier and normalize(supplier) not in normalize(lot.supplier):
            continue
        result.append(lot)
    return result


def expired_lots(lots, today):
    return [lot for lot in sorted(lots, key=by_expiry) if lot.days_left(today) < 0]


def stock_alert(name, boxes, min_stock, supplier):
    """Returns an alert text when a medicine is at or below its minimum, else None."""
    if boxes > min_stock or (min_stock == 0 and boxes > 0):
        return None
    if boxes == 0:
        situation = f"{name} is out of stock"
    else:
        situation = f"{name} has {boxes} sellable boxes left (minimum {min_stock})"
    if supplier:
        return f"{situation}. Next step: reorder from {supplier}."
    return f"{situation}. Next step: reorder it."


def daily_alerts(lots, medicines, suppliers, today):
    """Every alert of the daily check. suppliers maps barcode -> supplier to reorder from."""
    groups = group_by_risk(lots, today)
    alerts = []
    if groups[EXPIRED]:
        alerts.append(f"{len(groups[EXPIRED])} expired lot(s) are still on the shelf. "
                      f"Next step: python cli.py remove-expired --apply")

    for supplier in sorted({lot.supplier for lot in groups[RETURN]}):
        count = len([lot for lot in groups[RETURN] if lot.supplier == supplier])
        alerts.append(f"{count} lot(s) can still be returned to {supplier}. "
                      f"Next step: python cli.py returns --supplier \"{supplier}\" --apply")

    for barcode, name, min_stock in medicines:
        boxes = sellable_qty([lot for lot in lots if lot.barcode == barcode], today)
        text = stock_alert(name, boxes, min_stock, suppliers.get(barcode))
        if text:
            alerts.append(text)
    return alerts


def delivery_alert(lot_no, expiry, supplier, today):
    """Refuses an expired delivery. Returns an alert text for a short-dated one, else None."""
    days = (expiry - today).days
    if days < 0:
        raise StockError(f"lot {lot_no} expired on {expiry}; do not accept this delivery")
    if days <= RETURN_DAYS:
        return (f"lot {lot_no} expires in {days} days. Next step: ask {supplier} "
                f"for a longer-dated lot or a return agreement.")
    return None
