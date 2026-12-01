"""Everything that touches the SQLite database lives in this file.

Tables:
    suppliers  (id, name)
    medicines  (barcode, name, min_stock)
    lots       (id, barcode -> medicines, lot_no, expiry, qty, price, supplier_id -> suppliers)
    movements  (id, lot_id -> lots, action, qty, created_at, note)

Every value goes into SQL through ? placeholders, never by building the SQL text,
so a name like  x'); DROP TABLE lots; --  is stored as an ordinary name.
"""

import os
import sqlite3
from datetime import date

from .models import DatabaseError, Lot, StockError, ValidationError

SCHEMA_VERSION = 1
MAX_QTY = 100000

SCHEMA = [
    """
    CREATE TABLE suppliers (
        id   INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE
    ) STRICT
    """,
    """
    CREATE TABLE medicines (
        barcode   TEXT PRIMARY KEY,
        name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        min_stock INTEGER NOT NULL DEFAULT 0 CHECK (min_stock >= 0)
    ) STRICT
    """,
    """
    CREATE TABLE lots (
        id          INTEGER PRIMARY KEY,
        barcode     TEXT NOT NULL,
        lot_no      TEXT NOT NULL,
        expiry      TEXT NOT NULL,
        qty         INTEGER NOT NULL CHECK (qty >= 0),
        price       INTEGER NOT NULL CHECK (price >= 0),
        supplier_id INTEGER NOT NULL,
        UNIQUE (barcode, lot_no),
        FOREIGN KEY (barcode) REFERENCES medicines(barcode),
        FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
    ) STRICT
    """,
    """
    CREATE TABLE movements (
        id         INTEGER PRIMARY KEY,
        lot_id     INTEGER NOT NULL,
        action     TEXT NOT NULL CHECK (action IN ('ADD', 'SELL', 'EXPIRED', 'RETURN')),
        qty        INTEGER NOT NULL CHECK (qty > 0),
        created_at TEXT NOT NULL,
        note       TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (lot_id) REFERENCES lots(id)
    ) STRICT
    """,
    "CREATE INDEX idx_lots_expiry ON lots(expiry)",
    "CREATE INDEX idx_movements_lot ON movements(lot_id)",
]

SELECT_LOTS = """
    SELECT l.id, l.barcode, m.name, l.lot_no, l.expiry, l.qty, l.price, s.name
    FROM lots l
    JOIN medicines m ON m.barcode = l.barcode
    JOIN suppliers s ON s.id = l.supplier_id
"""


def to_lot(row):
    lot_id, barcode, name, lot_no, expiry, qty, price, supplier = row
    return Lot(lot_id, barcode, name, lot_no, date.fromisoformat(expiry), qty, price, supplier)


def stamp(when):
    return when.strftime("%Y-%m-%d %H:%M")


def check_path(path, create):
    if os.path.isdir(path):
        raise DatabaseError(f"{path} is a folder, not a database file")
    if os.path.exists(path):
        return
    if not create:
        raise DatabaseError(f"no database at {path}. Run 'demo' or 'add' first, or check --db")
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise DatabaseError(f"folder {folder} does not exist")


class Transaction:
    """with db.transaction(): ...  groups several changes into one decision.

    No error  -> COMMIT keeps every change.
    Any error -> ROLLBACK undoes every change, even Ctrl+C in the middle.
    """

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN")
        return self

    def __exit__(self, error_type, error, traceback):
        if error_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
        return False


class PharmacyDB:
    """Opens one database file and offers the queries the program needs."""

    def __init__(self, path, create=False):
        """path ":memory:" gives a temporary database that disappears at the end (used by tests)."""
        self.path = path
        if path != ":memory:":
            check_path(path, create)

        self.conn = sqlite3.connect(path, autocommit=True)
        try:
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.check_schema()
        except sqlite3.DatabaseError:
            self.conn.close()
            raise DatabaseError(f"{path} is not an ExpiryGuard database")
        except DatabaseError:
            self.conn.close()
            raise

    def check_schema(self):
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        tables = self.conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
        if version != 0 or tables != 0:
            raise DatabaseError(f"{self.path} is not an ExpiryGuard database")
        with self.transaction():
            for statement in SCHEMA:
                self.conn.execute(statement)
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self):
        self.conn.close()

    def transaction(self):
        return Transaction(self.conn)

    def require_transaction(self):
        if not self.conn.in_transaction:
            raise RuntimeError("database changes must run inside db.transaction()")

    def count_lots(self):
        return self.conn.execute("SELECT COUNT(*) FROM lots WHERE qty > 0").fetchone()[0]

    def lots(self, barcode=None):
        """Lots that still have boxes, oldest expiry first."""
        if barcode is None:
            rows = self.conn.execute(SELECT_LOTS + " WHERE l.qty > 0 ORDER BY l.expiry, l.lot_no")
        else:
            rows = self.conn.execute(
                SELECT_LOTS + " WHERE l.qty > 0 AND l.barcode = ? ORDER BY l.expiry, l.lot_no",
                (barcode,))
        return [to_lot(row) for row in rows.fetchall()]

    def find_lot(self, barcode, lot_no):
        row = self.conn.execute(
            SELECT_LOTS + " WHERE l.barcode = ? AND l.lot_no = ?", (barcode, lot_no)).fetchone()
        return to_lot(row) if row is not None else None

    def lot_links(self, barcode, lot_no):
        """Follows the foreign keys of one lot: lots -> medicines, lots -> suppliers, movements -> lots.

        Returns (row, movements). row holds the ids and names of the three linked records.
        """
        row = self.conn.execute(
            """SELECT l.id, l.lot_no, l.expiry, l.qty, l.price,
                      m.barcode, m.name, m.min_stock,
                      s.id, s.name
               FROM lots l
               JOIN medicines m ON m.barcode = l.barcode
               JOIN suppliers s ON s.id = l.supplier_id
               WHERE l.barcode = ? AND l.lot_no = ? COLLATE NOCASE""", (barcode, lot_no)).fetchone()
        if row is None:
            raise StockError(f"there is no lot {lot_no} of this medicine")
        movements = self.conn.execute(
            """SELECT id, created_at, action, qty, note FROM movements
               WHERE lot_id = ? ORDER BY created_at, id""", (row[0],)).fetchall()
        return row, movements

    def medicines(self):
        """Every known medicine as (barcode, name, min_stock)."""
        return self.conn.execute("SELECT barcode, name, min_stock FROM medicines ORDER BY name").fetchall()

    def medicine(self, barcode):
        return self.conn.execute(
            "SELECT barcode, name, min_stock FROM medicines WHERE barcode = ?", (barcode,)).fetchone()

    def newest_lot(self, barcode):
        """The most recently delivered lot of this medicine, even if it is sold out."""
        row = self.conn.execute(SELECT_LOTS + " WHERE l.barcode = ? ORDER BY l.id DESC LIMIT 1",
                                (barcode,)).fetchone()
        return to_lot(row) if row is not None else None

    def last_supplier(self, barcode):
        """The supplier of the newest delivery of this medicine, used for reordering."""
        newest = self.newest_lot(barcode)
        return newest.supplier if newest is not None else None

    def supplier_id(self, name):
        row = self.conn.execute("SELECT id FROM suppliers WHERE name = ?", (name,)).fetchone()
        if row is not None:
            return row[0]
        return self.conn.execute("INSERT INTO suppliers (name) VALUES (?)", (name,)).lastrowid

    def add_lot(self, barcode, name, lot_no, expiry, qty, price, supplier, when, min_stock=None):
        """Adds a delivered lot, or adds boxes to the same lot. Returns 'added' or 'increased'."""
        self.require_transaction()

        known = self.medicine(barcode)
        if known is None:
            other = self.conn.execute("SELECT barcode FROM medicines WHERE name = ?", (name,)).fetchone()
            if other is not None:
                raise ValidationError(f"'{name}' already exists with barcode {other[0]}")
            self.conn.execute("INSERT INTO medicines (barcode, name, min_stock) VALUES (?, ?, ?)",
                              (barcode, name, min_stock or 0))
        elif known[1].lower() != name.lower():
            raise ValidationError(f"barcode {barcode} belongs to '{known[1]}', not '{name}'")
        elif min_stock is not None:
            self.conn.execute("UPDATE medicines SET min_stock = ? WHERE barcode = ?", (min_stock, barcode))

        supplier_id = self.supplier_id(supplier)
        old = self.conn.execute(
            "SELECT id, expiry, qty, price, supplier_id FROM lots WHERE barcode = ? AND lot_no = ?",
            (barcode, lot_no)).fetchone()

        if old is None:
            lot_id = self.conn.execute(
                """INSERT INTO lots (barcode, lot_no, expiry, qty, price, supplier_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (barcode, lot_no, expiry.isoformat(), qty, price, supplier_id)).lastrowid
            result = "added"
        else:
            lot_id, old_expiry, old_qty, old_price, old_supplier = old
            if old_expiry != expiry.isoformat():
                raise ValidationError(f"lot {lot_no} is already stored with expiry {old_expiry}")
            if old_price != price:
                raise ValidationError(f"lot {lot_no} is already stored with another price")
            if old_supplier != supplier_id:
                raise ValidationError(f"lot {lot_no} is already stored with another supplier")
            if old_qty + qty > MAX_QTY:
                raise ValidationError(f"lot {lot_no} would have more than {MAX_QTY} boxes")
            self.conn.execute("UPDATE lots SET qty = qty + ? WHERE id = ?", (qty, lot_id))
            result = "increased"

        self.record(lot_id, "ADD", qty, when, "delivery")
        return result

    def receive(self, barcode, lot_no, expiry, qty, when):
        """Quick delivery: only lot, expiry and boxes are typed.

        An existing lot keeps its expiry, price and supplier. A new lot takes the price and
        supplier of this medicine's newest delivery. Returns the saved Lot.
        """
        self.require_transaction()
        medicine = self.medicine(barcode)
        if medicine is None:
            raise StockError(f"barcode {barcode} is not a known medicine; use the full delivery form")
        old = self.find_lot(barcode, lot_no)
        if old is not None:
            price, supplier = old.price, old.supplier
            expiry = expiry or old.expiry
        else:
            if expiry is None:
                raise ValidationError(f"lot {lot_no} is new, so its expiry date is needed")
            newest = self.newest_lot(barcode)
            price, supplier = newest.price, newest.supplier
        self.add_lot(barcode, medicine[1], lot_no, expiry, qty, price, supplier, when)
        return self.find_lot(barcode, lot_no)

    def record(self, lot_id, action, qty, when, note=""):
        self.conn.execute(
            "INSERT INTO movements (lot_id, action, qty, created_at, note) VALUES (?, ?, ?, ?, ?)",
            (lot_id, action, qty, stamp(when), note))

    def sell(self, plan, when):
        """plan is a list of (lot, boxes) made by rules.plan_sale."""
        self.require_transaction()
        for lot, take in plan:
            changed = self.conn.execute(
                "UPDATE lots SET qty = qty - ? WHERE id = ? AND qty >= ?", (take, lot.id, take)).rowcount
            if changed != 1:
                raise StockError(f"lot {lot.lot_no} changed while selling; nothing was sold")
            self.record(lot.id, "SELL", take, when)

    def empty_lots(self, lots, action, when, note):
        """Takes all boxes of these lots off the shelf (action EXPIRED or RETURN)."""
        self.require_transaction()
        for lot in lots:
            self.conn.execute("UPDATE lots SET qty = 0 WHERE id = ?", (lot.id,))
            self.record(lot.id, action, lot.qty, when, note)

    def set_min_stock(self, barcode, min_stock):
        self.require_transaction()
        self.conn.execute("UPDATE medicines SET min_stock = ? WHERE barcode = ?", (min_stock, barcode))

    def delete_lot(self, lot):
        """Deletes a lot that was entered by mistake. Lots with sales keep their history."""
        self.require_transaction()
        used = self.conn.execute(
            "SELECT COUNT(*) FROM movements WHERE lot_id = ? AND action != 'ADD'", (lot.id,)).fetchone()[0]
        if used > 0:
            raise StockError(f"lot {lot.lot_no} already has sales or removals, so its history must stay")
        self.conn.execute("DELETE FROM movements WHERE lot_id = ?", (lot.id,))
        self.conn.execute("DELETE FROM lots WHERE id = ?", (lot.id,))
        self.conn.execute(
            "DELETE FROM medicines WHERE barcode = ? AND NOT EXISTS (SELECT 1 FROM lots WHERE barcode = ?)",
            (lot.barcode, lot.barcode))

    def history(self, barcode, limit):
        return self.conn.execute(
            """SELECT mv.created_at, mv.action, l.lot_no, mv.qty, mv.note
               FROM movements mv JOIN lots l ON l.id = mv.lot_id
               WHERE l.barcode = ?
               ORDER BY mv.created_at DESC, mv.id DESC
               LIMIT ?""", (barcode, limit)).fetchall()

    def monthly_totals(self):
        """(month, action, boxes, value in kuruş) for every month and action."""
        return self.conn.execute(
            """SELECT substr(mv.created_at, 1, 7) AS month, mv.action,
                      SUM(mv.qty), SUM(mv.qty * l.price)
               FROM movements mv JOIN lots l ON l.id = mv.lot_id
               GROUP BY month, mv.action
               ORDER BY month""").fetchall()

    def biggest_losses(self, month, limit=5):
        """Medicines that lost the most money to expiry in one month."""
        return self.conn.execute(
            """SELECT m.name, s.name, SUM(mv.qty), SUM(mv.qty * l.price) AS loss
               FROM movements mv
               JOIN lots l ON l.id = mv.lot_id
               JOIN medicines m ON m.barcode = l.barcode
               JOIN suppliers s ON s.id = l.supplier_id
               WHERE mv.action = 'EXPIRED' AND substr(mv.created_at, 1, 7) = ?
               GROUP BY m.barcode
               ORDER BY loss DESC
               LIMIT ?""", (month, limit)).fetchall()

    def backup_to(self, path):
        """Copies the whole database to a new file through SQLite's backup API."""
        if os.path.exists(path):
            raise DatabaseError(f"{path} already exists; choose a new file name")
        folder = os.path.dirname(os.path.abspath(path))
        if not os.path.isdir(folder):
            raise DatabaseError(f"folder {folder} does not exist")
        target = sqlite3.connect(path, autocommit=True)
        try:
            self.conn.backup(target)
        finally:
            target.close()

    def restore_from(self, source):
        """Replaces this database with the content of another PharmacyDB."""
        source.conn.backup(self.conn)
