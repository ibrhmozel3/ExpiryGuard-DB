# İbrahim Özel: command line, validation and business rules

**Name:** İbrahim Özel · **Student ID:** 2509011075 · **GitHub:** [ibrhmozel3](https://github.com/ibrhmozel3)

## What I built

- `cli.py`: 16 argparse subcommands, the `COMMANDS` dictionary, a `Parser` class that prints
  one clear error line, and `main`, which turns every error into a message and an exit code.
  `import` and the other preview commands use a transaction that is rolled back on purpose
  unless `--apply` is given.
- `expiryguard/validation.py`: EAN-13 check digit, dates, quantities, prices in kuruş, text
  cleaning and reading supplier CSV files (including Turkish Excel files with `;`).
- `expiryguard/rules.py`: risk levels, FEFO (`plan_sale`), product search with Turkish letters,
  return lists, the low stock alert, `delivery_alert` and `daily_alerts`, which both the CLI
  and the desktop window use.
- `expiryguard/reports.py`: the check list, FEFO plan, history, lot links and monthly report.
- `tests/test_validation.py`, `tests/test_rules.py`, `tests/test_cli.py`
- `README.md` and `.gitignore`

## Decisions I made

- The rules work on `Lot` objects and contain no SQL, so they can be tested without a database.
- An alert always says what happened and what to do next.
- A delivery file is imported completely or not at all, and importing the same file twice
  is refused.
