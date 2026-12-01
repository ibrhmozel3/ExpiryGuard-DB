"""Turns query results into text for the terminal. Nothing here changes data."""

from .rules import RISK_LABELS, RISK_LEVELS

COLORS = {"EXPIRED": "\033[31m", "RETURN": "\033[33m", "SELL_FIRST": "\033[36m",
          "OK": "\033[32m", "ALERT": "\033[1;31m"}
RESET = "\033[0m"


def money(kurus):
    """4550 -> '45,50 TL', 123456 -> '1.234,56 TL' (Turkish format)."""
    text = f"{kurus // 100:,}".replace(",", ".")
    return f"{text},{kurus % 100:02d} TL"


def colored(text, key, use_color):
    if not use_color:
        return text
    return COLORS[key] + text + RESET


def alert(text, use_color):
    return colored("ALERT: ", "ALERT", use_color) + text


def lot_line(lot, today):
    days = lot.days_left(today)
    if days < 0:
        when = f"expired {-days} days ago"
    elif days == 0:
        when = "expires today"
    else:
        when = f"{days} days left"
    return (f"  {lot.name:<28} lot {lot.lot_no:<8} {lot.expiry}  {when:<20} "
            f"{lot.qty:>4} boxes  {money(lot.value):>14}  {lot.supplier}")


def render_check(groups, today, show_ok, use_color):
    lines = [f"Expiry check for {today}", ""]
    for risk in RISK_LEVELS:
        lots = groups[risk]
        if risk == "OK" and not show_ok:
            lines.append(f"OK: {len(lots)} lots (add --all to list them)")
            continue
        total = 0
        for lot in lots:
            total += lot.value
        lines.append(colored(f"{RISK_LABELS[risk]}: {len(lots)} lots, {money(total)}", risk, use_color))
        for lot in lots:
            lines.append(lot_line(lot, today))
        lines.append("")
    return "\n".join(lines)


def render_plan(name, plan, today):
    lines = [f"FEFO order for {name}:"]
    for lot, take in plan:
        lines.append(f"  take {take:>3} from lot {lot.lot_no:<8} (expires {lot.expiry}, "
                     f"{lot.days_left(today)} days left, {lot.qty} in lot)")
    return "\n".join(lines)


def render_history(name, rows):
    lines = [f"History of {name} (newest first):"]
    for created_at, action, lot_no, qty, note in rows:
        lines.append(f"  {created_at}  {action:<8} lot {lot_no:<8} {qty:>4} boxes  {note}")
    if not rows:
        lines.append("  no movements yet")
    return "\n".join(lines)


def render_report(totals, month, losses):
    """totals: rows of (month, action, boxes, value). losses: rows from biggest_losses."""
    months = {}
    for row_month, action, boxes, value in totals:
        months.setdefault(row_month, {})[action] = (boxes, value)
    if month not in months:
        return f"No movements in {month}."

    data = months[month]
    sold = data.get("SELL", (0, 0))
    expired = data.get("EXPIRED", (0, 0))
    returned = data.get("RETURN", (0, 0))
    delivered = data.get("ADD", (0, 0))
    lines = [
        f"Monthly report {month}",
        f"  delivered  {delivered[0]:>6} boxes  {money(delivered[1]):>16}",
        f"  sold       {sold[0]:>6} boxes  {money(sold[1]):>16}",
        f"  returned   {returned[0]:>6} boxes  {money(returned[1]):>16}",
        f"  expired    {expired[0]:>6} boxes  {money(expired[1]):>16}  (loss)",
    ]
    if sold[1] + expired[1] > 0:
        rate = expired[1] * 100 / (sold[1] + expired[1])
        lines.append(f"  loss rate  {rate:.1f}% of the value that left the shelf")

    if losses:
        lines.append("")
        lines.append("Biggest expiry losses:")
        for name, supplier, boxes, value in losses:
            lines.append(f"  {name:<28} {boxes:>4} boxes  {money(value):>14}  {supplier}")
        lines.append(f"Suggestion: order less of {losses[0][0]}, or ask {losses[0][1]} for longer-dated lots.")
    return "\n".join(lines)


def render_lot_links(row, movements):
    lot_id, lot_no, expiry, qty, price, barcode, name, min_stock, supplier_id, supplier = row
    lines = [
        f"lots.id = {lot_id}: lot {lot_no}, expires {expiry}, {qty} boxes left, {money(price)} each",
        f"  lots.barcode = {barcode}  ->  medicines: {name} (minimum stock {min_stock})",
        f"  lots.supplier_id = {supplier_id}  ->  suppliers: {supplier}",
        f"  movements.lot_id = {lot_id}  ->  {len(movements)} movements:",
    ]
    for movement_id, created_at, action, boxes, note in movements:
        lines.append(f"      movements.id = {movement_id:<5} {created_at}  {action:<8} {boxes:>4} boxes  {note}")
    return "\n".join(lines)
