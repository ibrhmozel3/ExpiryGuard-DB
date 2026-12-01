"""ExpiryGuard command line interface.

Examples:
    python cli.py demo
    python cli.py check
    python cli.py sell parasetamol 500 --qty 16
    python cli.py --help
"""

import argparse
import os
import sqlite3
import sys
from datetime import date, datetime

from expiryguard import demo, reports, rules
from expiryguard.database import PharmacyDB
from expiryguard.models import DatabaseError, ExpiryGuardError, StockError, ValidationError
from expiryguard.validation import (
    clean_text, parse_barcode, parse_date, parse_min_stock, parse_price, parse_qty, read_delivery,
)

DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pharmacy.db")


class DryRun(Exception):
    """Raised inside a transaction on purpose, so a preview is rolled back."""


def argument_type(parse):
    """Turns one of our parse_ functions into an argparse type, so bad input is a clean error."""
    def convert(text):
        try:
            return parse(text)
        except ValidationError as error:
            raise argparse.ArgumentTypeError(str(error))
    return convert


def db_path_type(text):
    if not text.isprintable() or len(text) > 200:
        raise argparse.ArgumentTypeError("database path is not a normal file name")
    if not text.lower().endswith(".db"):
        raise argparse.ArgumentTypeError("database file name must end with .db")
    return text


def month_type(text):
    try:
        return datetime.strptime(text, "%Y-%m").strftime("%Y-%m")
    except ValueError:
        raise argparse.ArgumentTypeError(f"month {text[:20]!r} must look like 2026-09")


def name_type(field):
    return argument_type(lambda text: clean_text(text, field))


def open_db(args, create=False):
    if create and args.db == DEFAULT_DB:
        os.makedirs(os.path.dirname(DEFAULT_DB), exist_ok=True)
    return PharmacyDB(args.db, create=create)


def now(args):
    """The time stored in the history. With --today, the date is the pretended one."""
    clock = datetime.now().replace(second=0, microsecond=0)
    return datetime.combine(args.today, clock.time())


def pick_medicine(db, query):
    return rules.find_medicine(db.medicines(), " ".join(query))


def print_stock_alert(db, args, medicine):
    barcode, name, min_stock = medicine
    boxes = rules.sellable_qty(db.lots(barcode), args.today)
    text = rules.stock_alert(name, boxes, min_stock, db.last_supplier(barcode))
    if text:
        print(reports.alert(text, args.color))


def cmd_demo(args):
    db = open_db(args, create=True)
    if db.count_lots() > 0:
        raise StockError(f"{args.db} already has stock. Use another file, for example --db demo2.db")
    with db.transaction():
        demo.load_demo(db, args.today)
    print(f"Demo pharmacy created in {args.db} with {db.count_lots()} lots and 3 months of history.")
    print("Try:  python cli.py check")


def cmd_check(args):
    db = open_db(args)
    lots = db.lots()
    groups = rules.group_by_risk(lots, args.today)
    print(reports.render_check(groups, args.today, args.all, args.color))

    suppliers = {}
    for barcode, _, _ in db.medicines():
        suppliers[barcode] = db.last_supplier(barcode)
    alerts = rules.daily_alerts(lots, db.medicines(), suppliers, args.today)

    for text in alerts:
        print(reports.alert(text, args.color))
    if not alerts:
        print("No alerts. Everything is in order.")


def cmd_add(args):
    alert = rules.delivery_alert(args.lot, args.expiry, args.supplier, args.today)
    db = open_db(args, create=True)
    with db.transaction():
        result = db.add_lot(args.barcode, args.name, args.lot, args.expiry, args.qty, args.price,
                            args.supplier, now(args), args.min_stock)
    if result == "added":
        print(f"Added lot {args.lot} of {args.name}: {args.qty} boxes, expires {args.expiry}.")
    else:
        print(f"Added {args.qty} boxes to existing lot {args.lot} of {args.name}.")
    if alert:
        print(reports.alert(alert, args.color))
    print_stock_alert(db, args, db.medicine(args.barcode))


def cmd_receive(args):
    db = open_db(args)
    barcode, name, _ = pick_medicine(db, args.product)
    with db.transaction():
        lot = db.receive(barcode, args.lot, args.expiry, args.qty, now(args))
        alert = rules.delivery_alert(lot.lot_no, lot.expiry, lot.supplier, args.today)
    print(f"Received {args.qty} boxes of {name}, lot {lot.lot_no} (expires {lot.expiry}), "
          f"{reports.money(lot.price)} each from {lot.supplier}.")
    if alert:
        print(reports.alert(alert, args.color))
    print_stock_alert(db, args, db.medicine(barcode))


def cmd_sell(args):
    db = open_db(args)
    medicine = pick_medicine(db, args.product)
    barcode, name, _ = medicine
    lots = db.lots(barcode)
    plan = rules.plan_sale(lots, args.qty, args.today)
    print(reports.render_plan(name, plan, args.today))

    if args.dry_run:
        print("Dry run: nothing was saved.")
        return
    with db.transaction():
        db.sell(plan, now(args))
    print(f"Sold {args.qty} boxes of {name}.")

    print_stock_alert(db, args, medicine)
    expired = rules.expired_lots(db.lots(barcode), args.today)
    if expired:
        print(reports.alert(f"{len(expired)} expired lot(s) of {name} are still on the shelf. "
                            f"Next step: python cli.py remove-expired --apply", args.color))


def cmd_fefo(args):
    db = open_db(args)
    barcode, name, _ = pick_medicine(db, args.product)
    lots = db.lots(barcode)
    print(f"Sell {name} in this order:")
    number = 0
    for lot in rules.sellable(lots, args.today):
        number += 1
        print(f"  {number}. {reports.lot_line(lot, args.today).strip()}")
    for lot in rules.expired_lots(lots, args.today):
        print(f"  never: {reports.lot_line(lot, args.today).strip()}")
    if not lots:
        print("  no boxes in stock")


def remove_lots(args, db, lots, action, note):
    total = 0
    for lot in lots:
        total += lot.value
        print(reports.lot_line(lot, args.today))
    if not args.apply:
        print(f"{len(lots)} lot(s), {reports.money(total)}. Preview only: add --apply to save.")
        return
    with db.transaction():
        db.empty_lots(lots, action, now(args), note)
    print(f"Done: {len(lots)} lot(s), {reports.money(total)} taken off the shelf.")


def cmd_remove_expired(args):
    db = open_db(args)
    lots = rules.expired_lots(db.lots(), args.today)
    if not lots:
        print("No expired lots on the shelf.")
        return
    print("Expired lots (recorded as a loss):")
    remove_lots(args, db, lots, "EXPIRED", "removed from shelf")


def cmd_returns(args):
    db = open_db(args)
    lots = rules.lots_to_return(db.lots(), args.today, args.supplier)
    if not lots:
        print("Nothing to return.")
        return
    suppliers = sorted({lot.supplier for lot in lots})
    if args.apply and len(suppliers) > 1:
        raise StockError("these lots go to several suppliers; choose one with --supplier")
    print(f"Lots to return (they expire within {rules.RETURN_DAYS} days):")
    remove_lots(args, db, lots, "RETURN", f"returned to {suppliers[0]}")


def cmd_import(args):
    rows, problems = read_delivery(args.file)
    if problems:
        raise ValidationError("nothing was imported, fix these lines first:\n  " + "\n  ".join(problems))

    db = open_db(args, create=True)
    try:
        with db.transaction():
            for line, row in rows:
                if row["expiry"] < args.today:
                    raise StockError(f"line {line}: lot {row['lot_no']} is already expired; nothing was imported")
                if db.find_lot(row["barcode"], row["lot_no"]) is not None:
                    raise StockError(f"line {line}: lot {row['lot_no']} is already in the database "
                                     f"(was this file imported before?); nothing was imported")
                try:
                    db.add_lot(row["barcode"], row["name"], row["lot_no"], row["expiry"],
                               row["qty"], row["price"], row["supplier"], now(args))
                except ValidationError as error:
                    raise ValidationError(f"line {line}: {error}; nothing was imported")
            if not args.apply:
                raise DryRun()
    except DryRun:
        print(f"Preview: {len(rows)} new lots are valid. Nothing was saved; add --apply to save them.")
        return
    print(f"Imported {len(rows)} new lots from {args.file}.")


def cmd_set_min(args):
    db = open_db(args)
    barcode, name, _ = pick_medicine(db, args.product)
    with db.transaction():
        db.set_min_stock(barcode, args.min_stock)
    print(f"Minimum stock of {name} is now {args.min_stock} boxes.")
    print_stock_alert(db, args, db.medicine(barcode))


def cmd_delete_lot(args):
    db = open_db(args)
    lot = db.find_lot(args.barcode, args.lot)
    if lot is None:
        raise StockError(f"there is no lot {args.lot} with barcode {args.barcode}")
    with db.transaction():
        db.delete_lot(lot)
    print(f"Deleted lot {lot.lot_no} of {lot.name} ({lot.qty} boxes).")


def cmd_history(args):
    db = open_db(args)
    barcode, name, _ = pick_medicine(db, args.product)
    print(reports.render_history(name, db.history(barcode, args.limit)))


def cmd_lot(args):
    db = open_db(args)
    barcode, _, _ = pick_medicine(db, args.product)
    row, movements = db.lot_links(barcode, args.lot)
    print(reports.render_lot_links(row, movements))


def cmd_report(args):
    db = open_db(args)
    month = args.month or args.today.strftime("%Y-%m")
    print(reports.render_report(db.monthly_totals(), month, db.biggest_losses(month)))


def cmd_backup(args):
    db = open_db(args)
    db.backup_to(args.file)
    print(f"Backup saved to {args.file}.")


def cmd_restore(args):
    source = PharmacyDB(args.file)
    if os.path.exists(args.db) and os.path.samefile(args.file, args.db):
        raise DatabaseError("the backup and the database are the same file")
    print(f"{args.file} has {source.count_lots()} lots in stock.")
    if not args.apply:
        print(f"Preview only: add --apply to replace {args.db} with it.")
        return
    db = open_db(args, create=True)
    db.restore_from(source)
    print(f"Restored. {args.db} now has {db.count_lots()} lots in stock.")


COMMANDS = {
    "demo": cmd_demo,
    "check": cmd_check,
    "add": cmd_add,
    "receive": cmd_receive,
    "sell": cmd_sell,
    "fefo": cmd_fefo,
    "remove-expired": cmd_remove_expired,
    "returns": cmd_returns,
    "import": cmd_import,
    "set-min": cmd_set_min,
    "delete-lot": cmd_delete_lot,
    "history": cmd_history,
    "lot": cmd_lot,
    "report": cmd_report,
    "backup": cmd_backup,
    "restore": cmd_restore,
}

HELP = {
    "demo": "fill an empty database with a fictional pharmacy",
    "check": "daily check: expired, return to supplier, sell first, low stock alerts",
    "add": "add a delivered lot (or more boxes of the same lot)",
    "receive": "quick delivery of a known medicine: price and supplier come from its last delivery",
    "sell": "sell boxes in FEFO order (the lot that expires first goes first)",
    "fefo": "show in which order the lots of one medicine must be sold",
    "remove-expired": "take expired lots off the shelf and record the loss",
    "returns": "list lots to send back to the supplier; --apply records the return",
    "import": "import a supplier's CSV delivery; one bad line stops the whole file",
    "set-min": "set the minimum stock that triggers a reorder alert",
    "delete-lot": "delete a lot entered by mistake (only if nothing was sold from it)",
    "history": "show the movements of one medicine",
    "lot": "follow the links of one lot: its medicine, its supplier and its movements",
    "report": "monthly report: delivered, sold, returned, expired, loss rate",
    "backup": "copy the database to a new file",
    "restore": "replace the database with a backup file",
}


class Parser(argparse.ArgumentParser):
    """Prints one clear error line plus a hint, instead of the full usage text."""

    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        print(f"help:  python {self.prog} --help", file=sys.stderr)
        sys.exit(2)


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    options = common.add_argument_group("other options")
    options.add_argument("--db", type=db_path_type, default=argparse.SUPPRESS,
                         help="database file (default: data/pharmacy.db)")
    options.add_argument("--today", type=argument_type(lambda text: parse_date(text, "date")),
                         default=argparse.SUPPRESS, help="pretend today is YYYY-MM-DD (for testing)")
    options.add_argument("--no-color", dest="color", action="store_false", default=argparse.SUPPRESS,
                         help="print without colors")

    parser = Parser(prog="cli.py", description="ExpiryGuard: expiry-based pharmacy stock in SQLite.",
                    parents=[common])
    sub = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=Parser)
    sub.required = True

    def add_command(name):
        return sub.add_parser(name, help=HELP[name], description=HELP[name], parents=[common],
                              prog=f"cli.py {name}")

    command = add_command("demo")

    command = add_command("check")
    command.add_argument("--all", action="store_true", help="also list the OK lots")

    command = add_command("add")
    command.add_argument("barcode", type=argument_type(parse_barcode), help="13-digit EAN barcode")
    command.add_argument("--name", required=True, type=name_type("name"))
    command.add_argument("--lot", required=True, type=name_type("lot"))
    command.add_argument("--expiry", required=True, type=argument_type(parse_date),
                         help="YYYY-MM-DD, DD.MM.YYYY or YYYY-MM")
    command.add_argument("--qty", required=True, type=argument_type(parse_qty))
    command.add_argument("--price", required=True, type=argument_type(parse_price),
                         help="price of one box, like 45.50 or 45,50")
    command.add_argument("--supplier", required=True, type=name_type("supplier"))
    command.add_argument("--min-stock", type=argument_type(parse_min_stock),
                         help="reorder alert level for this medicine")

    command = add_command("receive")
    command.add_argument("product", nargs="+", help="barcode or words of the name")
    command.add_argument("--lot", required=True, type=name_type("lot"))
    command.add_argument("--qty", required=True, type=argument_type(parse_qty))
    command.add_argument("--expiry", type=argument_type(parse_date),
                         help="needed for a new lot; can be left out for a lot already in stock")

    command = add_command("sell")
    command.add_argument("product", nargs="+", help="barcode or words of the name")
    command.add_argument("--qty", required=True, type=argument_type(parse_qty))
    command.add_argument("--dry-run", action="store_true", help="show the plan without saving")

    command = add_command("fefo")
    command.add_argument("product", nargs="+", help="barcode or words of the name")

    command = add_command("remove-expired")
    command.add_argument("--apply", action="store_true", help="save the change")

    command = add_command("returns")
    command.add_argument("--supplier", type=name_type("supplier"), help="only this supplier")
    command.add_argument("--apply", action="store_true", help="record the lots as returned")

    command = add_command("import")
    command.add_argument("file", help="CSV file with columns barcode,name,lot,expiry,qty,price,supplier")
    command.add_argument("--apply", action="store_true", help="save the lots")

    command = add_command("set-min")
    command.add_argument("product", nargs="+", help="barcode or words of the name")
    command.add_argument("--min-stock", required=True, type=argument_type(parse_min_stock))

    command = add_command("delete-lot")
    command.add_argument("barcode", type=argument_type(parse_barcode))
    command.add_argument("--lot", required=True, type=name_type("lot"))

    command = add_command("history")
    command.add_argument("product", nargs="+", help="barcode or words of the name")
    command.add_argument("--limit", type=argument_type(parse_qty), default=20,
                         help="how many movements to show (default 20)")

    command = add_command("lot")
    command.add_argument("product", nargs="+", help="barcode or words of the name")
    command.add_argument("--lot", required=True, type=name_type("lot"))

    command = add_command("report")
    command.add_argument("--month", type=month_type, help="YYYY-MM (default: this month)")

    command = add_command("backup")
    command.add_argument("file", type=db_path_type, help="new file name ending with .db")

    command = add_command("restore")
    command.add_argument("file", type=db_path_type, help="backup file made by the backup command")
    command.add_argument("--apply", action="store_true", help="really replace the database")

    return parser


def main(argv=None):
    if sys.version_info < (3, 12):
        print("error: ExpiryGuard needs Python 3.12 or newer", file=sys.stderr)
        return 1
    args = build_parser().parse_args(argv)
    args.db = getattr(args, "db", DEFAULT_DB)
    args.today = getattr(args, "today", date.today())
    args.color = getattr(args, "color", True) and sys.stdout.isatty()
    try:
        COMMANDS[args.command](args)
    except ExpiryGuardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except sqlite3.Error as error:
        print(f"database error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"file error: {error.strerror}: {error.filename}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ncancelled; unfinished changes were rolled back", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
