"""ExpiryGuard as a desktop window (Tkinter). No network: it only opens the local database file.

Run:   python gui.py                (uses data/pharmacy.db, create it first with: python cli.py demo)
       python gui.py --db FILE.db

The window has no rules of its own. Every button calls the same functions as cli.py:
rules.plan_sale, db.sell, db.receive, rules.stock_alert and rules.daily_alerts.
"""

import argparse
import sqlite3
import sys
from datetime import date, datetime

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ImportError:
    print("error: this Python has no Tkinter. On macOS with Homebrew run: brew install python-tk@3.13",
          file=sys.stderr)
    sys.exit(1)

from cli import DEFAULT_DB, argument_type, db_path_type
from expiryguard import reports, rules
from expiryguard.database import PharmacyDB
from expiryguard.models import ExpiryGuardError
from expiryguard.validation import clean_text, parse_date, parse_qty

RISK_COLORS = {rules.EXPIRED: "#b00000", rules.RETURN: "#b06000", rules.SELL_FIRST: "#0060c0", rules.OK: "#007000"}


class App:
    """The main window: a 'Daily check' tab and a 'Medicine' tab."""

    def __init__(self, root, db, today):
        self.root = root
        self.db = db
        self.today = today
        self.barcodes = {}
        root.title(f"ExpiryGuard - {db.path}")
        root.geometry("980x620")

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self.notebook = notebook
        self.check_tab = ttk.Frame(notebook, padding=10)
        self.medicine_tab = ttk.Frame(notebook, padding=10)
        notebook.add(self.check_tab, text="Daily check")
        notebook.add(self.medicine_tab, text="Medicine")

        self.build_check_tab()
        self.build_medicine_tab()
        self.refresh()

    def table(self, parent, columns, widths, height):
        tree = ttk.Treeview(parent, columns=columns, show="headings", height=height)
        for column, width in zip(columns, widths):
            tree.heading(column, text=column)
            tree.column(column, width=width, anchor="w")
        return tree

    def build_check_tab(self):
        ttk.Label(self.check_tab, text=f"Expiry check for {self.today}", font=("", 14, "bold")).pack(anchor="w")
        self.alert_box = tk.Text(self.check_tab, height=6, fg="#b00000", wrap="word", relief="flat",
                                 font="TkDefaultFont", background="#fde8e8")
        self.alert_box.pack(fill="x", pady=8)

        columns = ["Risk", "Medicine", "Lot", "Expiry", "Days left", "Boxes", "Supplier"]
        self.check_table = self.table(self.check_tab, columns, [110, 240, 80, 100, 80, 60, 120], 16)
        self.check_table.pack(fill="both", expand=True)
        for risk, color in RISK_COLORS.items():
            self.check_table.tag_configure(risk, foreground=color)
        self.check_table.bind("<Double-1>", self.open_selected_lot)
        ttk.Label(self.check_tab, text="Double-click a lot to open its medicine.").pack(anchor="w", pady=4)

    def build_medicine_tab(self):
        top = ttk.Frame(self.medicine_tab)
        top.pack(fill="x")
        ttk.Label(top, text="Medicine:").pack(side="left")
        self.medicine_choice = ttk.Combobox(top, state="readonly", width=40)
        self.medicine_choice.pack(side="left", padx=6)
        self.medicine_choice.bind("<<ComboboxSelected>>", lambda event: self.show_medicine())
        self.info = ttk.Label(top, text="")
        self.info.pack(side="left", padx=12)

        forms = ttk.Frame(self.medicine_tab)
        forms.pack(fill="x", pady=10)

        sell = ttk.LabelFrame(forms, text="Sell", padding=8)
        sell.pack(side="left", fill="y")
        ttk.Label(sell, text="Boxes").grid(row=0, column=0, sticky="w")
        self.sell_qty = ttk.Entry(sell, width=6)
        self.sell_qty.grid(row=0, column=1, padx=4)
        ttk.Button(sell, text="Sell (FEFO)", command=self.on_sell).grid(row=0, column=2)

        receive = ttk.LabelFrame(forms, text="Receive", padding=8)
        receive.pack(side="left", fill="y", padx=16)
        ttk.Label(receive, text="Lot").grid(row=0, column=0, sticky="w")
        self.receive_lot = ttk.Combobox(receive, width=10)
        self.receive_lot.grid(row=0, column=1, padx=4)
        ttk.Label(receive, text="Expiry").grid(row=0, column=2, sticky="w")
        self.receive_expiry = ttk.Entry(receive, width=11)
        self.receive_expiry.grid(row=0, column=3, padx=4)
        ttk.Label(receive, text="Boxes").grid(row=0, column=4, sticky="w")
        self.receive_qty = ttk.Entry(receive, width=6)
        self.receive_qty.grid(row=0, column=5, padx=4)
        ttk.Button(receive, text="Receive", command=self.on_receive).grid(row=0, column=6)
        self.receive_hint = ttk.Label(receive, text="", foreground="#555")
        self.receive_hint.grid(row=1, column=0, columnspan=7, sticky="w", pady=(4, 0))

        ttk.Label(self.medicine_tab, text="FEFO order", font=("", 12, "bold")).pack(anchor="w")
        columns = ["Order", "Lot", "Expiry", "Days left", "Boxes", "Supplier"]
        self.fefo_table = self.table(self.medicine_tab, columns, [110, 90, 100, 80, 70, 140], 5)
        self.fefo_table.pack(fill="x", pady=(0, 10))

        ttk.Label(self.medicine_tab, text="History (last 10)", font=("", 12, "bold")).pack(anchor="w")
        columns = ["Time", "Action", "Lot", "Boxes", "Note"]
        self.history_table = self.table(self.medicine_tab, columns, [150, 80, 90, 70, 200], 8)
        self.history_table.pack(fill="both", expand=True)

        self.status = ttk.Label(self.medicine_tab, text="")
        self.status.pack(anchor="w", pady=4)

    def refresh(self):
        """Reads everything again from the database, so the window always shows what is saved."""
        lots = self.db.lots()
        suppliers = {}
        self.barcodes = {}
        for barcode, name, _ in self.db.medicines():
            suppliers[barcode] = self.db.last_supplier(barcode)
            self.barcodes[name] = barcode

        alerts = rules.daily_alerts(lots, self.db.medicines(), suppliers, self.today)
        self.alert_box.configure(state="normal")
        self.alert_box.delete("1.0", "end")
        self.alert_box.insert("end", "\n".join("ALERT: " + text for text in alerts) or "No alerts.")
        self.alert_box.configure(state="disabled")

        self.check_table.delete(*self.check_table.get_children())
        groups = rules.group_by_risk(lots, self.today)
        for risk in rules.RISK_LEVELS:
            for lot in groups[risk]:
                self.check_table.insert("", "end", tags=(risk,), values=(
                    risk, lot.name, lot.lot_no, lot.expiry, lot.days_left(self.today), lot.qty, lot.supplier))

        names = sorted(self.barcodes)
        self.medicine_choice.configure(values=names)
        if self.medicine_choice.get() not in self.barcodes and names:
            self.medicine_choice.set(names[0])
        self.show_medicine()

    def selected_barcode(self):
        return self.barcodes.get(self.medicine_choice.get())

    def show_medicine(self):
        barcode = self.selected_barcode()
        if barcode is None:
            return
        _, _, min_stock = self.db.medicine(barcode)
        lots = self.db.lots(barcode)
        boxes = rules.sellable_qty(lots, self.today)
        self.info.configure(text=f"barcode {barcode} · minimum {min_stock} · sellable boxes {boxes}")

        self.fefo_table.delete(*self.fefo_table.get_children())
        number = 0
        for lot in lots:
            if lot.days_left(self.today) < 0:
                order = "never (expired)"
            else:
                number += 1
                order = number
            self.fefo_table.insert("", "end", values=(
                order, lot.lot_no, lot.expiry, lot.days_left(self.today), lot.qty, lot.supplier))

        self.history_table.delete(*self.history_table.get_children())
        for row in self.db.history(barcode, 10):
            self.history_table.insert("", "end", values=row)

        self.receive_lot.configure(values=[lot.lot_no for lot in lots])
        newest = self.db.newest_lot(barcode)
        if newest is not None:
            self.receive_hint.configure(text=f"Price and supplier come from the last delivery: "
                                             f"{reports.money(newest.price)}, {newest.supplier}. "
                                             f"Expiry can stay empty for a lot already in stock.")

    def open_selected_lot(self, event):
        selected = self.check_table.selection()
        if not selected:
            return
        name = self.check_table.item(selected[0], "values")[1]
        self.medicine_choice.set(name)
        self.show_medicine()
        self.notebook.select(self.medicine_tab)

    def now(self):
        clock = datetime.now().replace(second=0, microsecond=0)
        return datetime.combine(self.today, clock.time())

    def run_action(self, action):
        """Runs one button's work. Any rule or input error becomes a message box, never a crash."""
        try:
            message, alert = action()
        except ExpiryGuardError as error:
            messagebox.showerror("Not saved", str(error))
            return
        except sqlite3.Error as error:
            messagebox.showerror("Database error", str(error))
            return
        self.status.configure(text=message)
        self.refresh()
        if alert:
            messagebox.showwarning("ALERT", alert)

    def on_sell(self):
        def sell():
            barcode = self.selected_barcode()
            qty = parse_qty(self.sell_qty.get())
            plan = rules.plan_sale(self.db.lots(barcode), qty, self.today)
            with self.db.transaction():
                self.db.sell(plan, self.now())
            self.sell_qty.delete(0, "end")
            parts = ", ".join(f"{take} from lot {lot.lot_no}" for lot, take in plan)
            _, name, min_stock = self.db.medicine(barcode)
            alert = rules.stock_alert(name, rules.sellable_qty(self.db.lots(barcode), self.today),
                                      min_stock, self.db.last_supplier(barcode))
            return f"Sold {qty} boxes in FEFO order: {parts}.", alert
        self.run_action(sell)

    def on_receive(self):
        def receive():
            barcode = self.selected_barcode()
            lot_no = clean_text(self.receive_lot.get(), "lot")
            expiry_text = self.receive_expiry.get().strip()
            expiry = parse_date(expiry_text) if expiry_text else None
            qty = parse_qty(self.receive_qty.get())
            with self.db.transaction():
                lot = self.db.receive(barcode, lot_no, expiry, qty, self.now())
                alert = rules.delivery_alert(lot.lot_no, lot.expiry, lot.supplier, self.today)
            for entry in (self.receive_lot, self.receive_expiry, self.receive_qty):
                entry.delete(0, "end")
            return f"Received {qty} boxes of lot {lot.lot_no} (expires {lot.expiry}) from {lot.supplier}.", alert
        self.run_action(receive)


def main():
    if sys.version_info < (3, 12):
        print("error: ExpiryGuard needs Python 3.12 or newer", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(prog="gui.py", description="ExpiryGuard desktop window.")
    parser.add_argument("--db", type=db_path_type, default=DEFAULT_DB, help="database file")
    parser.add_argument("--today", type=argument_type(lambda text: parse_date(text, "date")),
                        default=date.today(), help="pretend today is YYYY-MM-DD")
    args = parser.parse_args()
    try:
        db = PharmacyDB(args.db)
    except ExpiryGuardError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    try:
        root = tk.Tk()
    except tk.TclError:
        print("error: no screen is available to open the window", file=sys.stderr)
        db.close()
        return 1
    App(root, db, args.today)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
