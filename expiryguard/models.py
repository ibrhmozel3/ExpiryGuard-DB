"""The error types and the Lot class used by every other module."""


class ExpiryGuardError(Exception):
    """Base class: the CLI prints these as one clear line instead of a traceback."""


class ValidationError(ExpiryGuardError):
    """A value typed by the user or read from a file is not acceptable."""


class StockError(ExpiryGuardError):
    """The request breaks a stock rule, for example selling more than we have."""


class DatabaseError(ExpiryGuardError):
    """The database file is missing, damaged or not an ExpiryGuard database."""


class Lot:
    """One delivery of one medicine: same barcode, same lot number, same expiry date.

    price is stored in kuruş (1 TL = 100 kuruş) as a whole number,
    so money never has float rounding errors.
    """

    def __init__(self, id, barcode, name, lot_no, expiry, qty, price, supplier):
        self.id = id
        self.barcode = barcode
        self.name = name
        self.lot_no = lot_no
        self.expiry = expiry
        self.qty = qty
        self.price = price
        self.supplier = supplier

    def days_left(self, today):
        return (self.expiry - today).days

    @property
    def value(self):
        return self.qty * self.price

    def __repr__(self):
        return f"Lot({self.barcode}, {self.lot_no}, {self.expiry}, qty={self.qty})"
