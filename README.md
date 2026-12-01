# ExpiryGuard DB: pharmacy expiry tracking with SQLite

Pharmacies keep the same medicine in several **lots**, and each lot has its own expiry date
(*"miad"* in Turkish). Expired boxes are a direct financial loss, and suppliers only take
boxes back while there is still time left on them. So boxes must be sold **FEFO**
(First Expiry, First Out): the lot that expires first is sold first.

ExpiryGuard DB is a command-line tool that keeps the pharmacy's stock in an **SQLite
database** and every day answers:

1. What has **expired** and must leave the shelf?
2. What should be **returned to the supplier** while it is still possible?
3. What should be **sold first**?
4. Which medicines are **below their minimum stock** and must be reordered?

Each answer is printed as an `ALERT:` line that also says the next step.

Only the Python standard library is used. **Python 3.12 or newer** is required
(the code uses `sqlite3.connect(..., autocommit=True)`).
On macOS and Linux type `python3` instead of `python`.

## Why SQLite

One pharmacy has one computer at the counter, and one person uses it at a time.
SQLite runs inside the Python program, so there is no server to install or manage,
and the whole stock is one file that the `backup` command can copy.
A pharmacy chain where several branches change the same stock at the same time
would need a server database such as PostgreSQL instead.

## Quick start

```
git clone https://github.com/ibrhmozel3/ExpiryGuard-DB.git
cd ExpiryGuard-DB
python cli.py demo
python cli.py check
python cli.py sell parasetamol 500 --qty 16
python cli.py check
```

`demo` fills `data/pharmacy.db` with a fictional pharmacy (20 lots, 3 months of history).
All demo dates are relative to today, so every risk level always appears.

## Commands

| Command | What it does | Changes data? |
|---|---|---|
| `demo` | Fills an empty database with a fictional pharmacy | yes |
| `check [--all]` | Lists lots by risk (expired / return / sell first) and prints the alerts | no |
| `add BARCODE --name --lot --expiry --qty --price --supplier [--min-stock]` | Adds a delivered lot, or more boxes of the same lot | yes |
| `receive PRODUCT --lot L --qty N [--expiry DATE]` | Quick delivery of a known medicine: price and supplier are copied from its last delivery; expiry is needed only for a new lot | yes |
| `sell PRODUCT --qty N [--dry-run]` | Sells in FEFO order, never from an expired lot, then checks the minimum stock | yes (not with `--dry-run`) |
| `fefo PRODUCT` | Shows the order in which the lots of one medicine must be sold | no |
| `remove-expired [--apply]` | Takes expired lots off the shelf and records the loss | only with `--apply` |
| `returns [--supplier S] [--apply]` | Lists lots that expire within 90 days; `--apply` records them as returned | only with `--apply` |
| `import FILE [--apply]` | Imports a supplier's CSV delivery. One bad line stops the whole file | only with `--apply` |
| `set-min PRODUCT --min-stock N` | Sets the stock level that triggers a reorder alert | yes |
| `delete-lot BARCODE --lot L` | Deletes a lot entered by mistake (only if nothing was sold from it) | yes |
| `history PRODUCT [--limit N]` | Shows the movements of one medicine, newest first | no |
| `lot PRODUCT --lot L` | Follows the links of one lot: `lots.barcode` to its medicine, `lots.supplier_id` to its supplier, and every movement with this `lot_id` | no |
| `report [--month YYYY-MM]` | Delivered, sold, returned and expired boxes, loss rate, biggest losses | no |
| `backup FILE.db` | Copies the database to a new file | no |
| `restore FILE.db [--apply]` | Replaces the database with a backup | only with `--apply` |

`PRODUCT` is a barcode or words of the name: `parasetamol 500`, `insulin`, `b12`.
Turkish letters are optional (`selcuk` finds `Selçuk`). If the words match more than one
medicine, the tool lists them and asks for more words instead of guessing.

Options for every command:

- `--db FILE.db` uses another database file (default `data/pharmacy.db`)
- `--today YYYY-MM-DD` pretends today is another date (for testing)
- `--no-color` prints without colors

## Desktop window (optional)

`gui.py` shows the same database in a desktop window made with Tkinter, which is part of Python.
It uses no network: it only opens the database file. It has no logic of its own: every button
calls the same functions as `cli.py` (`rules.plan_sale`, `db.sell`, `db.receive`,
`rules.stock_alert`, `rules.daily_alerts`), so a sale in the window follows exactly the same
FEFO rule, transaction and alert as a sale in the terminal.

```
python cli.py demo
python gui.py
```

- **Daily check** tab: the alerts and every lot, colored by risk. Double-click a lot to open its medicine.
- **Medicine** tab: choose a medicine, then sell (FEFO) or receive a delivery (lot, expiry, boxes).
  It shows the FEFO order and the last 10 movements. Alerts and refused inputs appear as message boxes.

Python from python.org already includes Tkinter. With Homebrew's Python on macOS, install it once
with `brew install python-tk@3.13`.

## Business rules

| Rule | Where |
|---|---|
| Expired: the day after the expiry date. Return to supplier: 90 days or less left. Sell first: 180 days or less left | `rules.classify` |
| A sale takes boxes from the lot that expires first and can be split over several lots. Expired boxes are never sold | `rules.plan_sale` |
| After a sale, if the sellable boxes are at or below the medicine's minimum, an alert names the supplier to reorder from | `rules.stock_alert` |
| A delivery that is already expired is refused. A delivery with 90 days or less left is saved with an alert | `rules.delivery_alert` |
| The same barcode cannot have two names, and the same lot cannot have two expiry dates, prices or suppliers | `database.add_lot` |
| A lot with sales or removals cannot be deleted, so its history stays | `database.delete_lot` |

## Database

```
suppliers (id PK, name UNIQUE)
medicines (barcode PK, name UNIQUE, min_stock CHECK >= 0)
lots      (id PK, barcode FK -> medicines, lot_no, expiry, qty CHECK >= 0,
           price in kuruş, supplier_id FK -> suppliers, UNIQUE (barcode, lot_no))
movements (id PK, lot_id FK -> lots, action ADD/SELL/EXPIRED/RETURN, qty CHECK > 0,
           created_at, note)
```

- `python cli.py lot parasetamol 500 --lot A2231` follows these links for one real lot.
- Tables are `STRICT`, and `PRAGMA foreign_keys = ON` is set on every connection.
- Prices are whole kuruş (`4550` = 45,50 TL), so money has no float rounding.
- Every change runs inside `with db.transaction():`. If anything fails (also Ctrl+C), `ROLLBACK`
  undoes the whole change: a sale never updates a lot without writing its history.
- Every value is passed with `?` placeholders, so text like `x'); DROP TABLE lots; --` is stored
  as a normal name.
- `PRAGMA user_version` marks our databases: the tool refuses to open any other `.db` file.
- Sold, empty lots stay in the table with `qty = 0`, because their history points to them.

## Safety

- Every argument is checked by argparse with our own parse functions. Bad input gives one
  `error:` line and exit code 2; a broken rule or a database problem gives exit code 1.
  The tool never prints a Python traceback.
- Barcodes are checked with the EAN-13 check digit. Dates, quantities and prices are checked
  character by character (`-5`, `1e9`, `NaN`, `1,000`, `2026-02-30` are refused).
- `check`, `sell` and the other read commands never create a database: a wrong `--db` path is
  reported, not silently created.
- The database file must end with `.db`; delivery files must be `.csv`, at most 1 MB.
- Changes that remove stock (`remove-expired`, `returns`, `import`, `restore`) show a preview
  and need `--apply`.
- The tool runs no shell commands and uses no `eval`.

## Project structure

```
cli.py                    command-line interface: argparse commands and error handling
gui.py                    optional desktop window (Tkinter) that uses the same rules and database
expiryguard/
    __init__.py           marks the folder as a package
    models.py             error classes and the Lot class
    database.py           SQLite schema, Transaction class and every SQL query
    validation.py         parses and checks every input value and delivery CSV files
    rules.py              business rules: risk levels, FEFO, product search, alerts
    reports.py            formats results for the terminal
    demo.py               fictional demo pharmacy
samples/
    delivery.csv          a valid delivery (Turkish Excel format with ';')
    delivery_bad.csv      a delivery with four broken lines, to show the import checks
tests/                    unit tests (unittest)
contributions/            one file per team member
```

`data/` is created by the program and is not part of the repository.

## Tests

```
python -m unittest -v
```

The tests use an in-memory database (`":memory:"`) and temporary files, so they never touch
`data/`. The desktop window tests are skipped when Tkinter or a screen is not available.

## Example: try to break it

```
python cli.py check --db missing.db
python cli.py sell parasetamol 500 --qty -5
python cli.py add 8690000000013 --name X --lot L --expiry 2027-01 --qty 1 --price 1 --supplier S
python cli.py import samples/delivery_bad.csv --apply
python cli.py import samples/delivery.csv --apply
python cli.py import samples/delivery.csv --apply
```

## Team

Group **Python Z**

| Name | Student ID | GitHub | Part |
|---|---|---|---|
| Ahmet Hakan Özel | 2509011074 | [hakanozel447-svg](https://github.com/hakanozel447-svg) | database, models, demo data, samples, desktop window |
| İbrahim Özel | 2509011075 | [ibrhmozel3](https://github.com/ibrhmozel3) | CLI, validation, business rules, reports |

Details are in the `contributions/` folder.
