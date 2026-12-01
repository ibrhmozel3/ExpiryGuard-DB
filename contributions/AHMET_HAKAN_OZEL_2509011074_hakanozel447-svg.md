# Ahmet Hakan Özel: database, data and desktop window

**Name:** Ahmet Hakan Özel · **Student ID:** 2509011074 · **GitHub:** [hakanozel447-svg](https://github.com/hakanozel447-svg)

## What I built

- `expiryguard/database.py`
  - The schema: four `STRICT` tables (`suppliers`, `medicines`, `lots`, `movements`) with
    `PRIMARY KEY`, `UNIQUE`, `FOREIGN KEY` and `CHECK` rules, and two indexes.
  - `PharmacyDB`: opens the file, turns on `PRAGMA foreign_keys`, creates the tables in a new
    file and refuses any `.db` file that is not ours (`PRAGMA user_version`).
  - The `Transaction` class: `BEGIN`, then `COMMIT` if everything worked or `ROLLBACK` if
    anything failed.
  - Every query: `lots` (a `JOIN` of three tables), `add_lot`, `sell`, `empty_lots`,
    `receive` (a quick delivery that copies price and supplier from `newest_lot`),
    `lot_links` (follows the foreign keys of one lot), `set_min_stock`, `delete_lot`, `history`,
    `monthly_totals` and `biggest_losses` (`GROUP BY`), `backup_to` and `restore_from`.
- `expiryguard/models.py`: the error classes and the `Lot` class (`days_left`, `value`).
- `expiryguard/demo.py`: the fictional pharmacy, loaded through the same methods as the
  real commands.
- `samples/delivery.csv` and `samples/delivery_bad.csv`
- `gui.py`: a Tkinter desktop window with a "Daily check" tab and a "Medicine" tab (sell and
  receive). Each button calls the same rules and database methods as the CLI; errors and alerts
  appear as message boxes instead of crashing the window. It uses no network.
- `tests/test_database.py` and `tests/test_gui.py`

## Decisions I made

- Every value goes into SQL with `?` placeholders, never with f-strings.
- Prices are stored as whole kuruş, so there is no float rounding.
- A sold-out lot stays in `lots` with `qty = 0`, because its movements point to it.
- Write methods refuse to run outside a transaction, so a sale can never change a lot
  without also writing its history.
