# ledger

Read a CSV ledger of dated amounts and summarise it.

The CSV file needs a header row with the columns `date` (ISO format), `category` and `amount`.

## Functions

- `parse_amount(text)` parses a money string; parentheses mean a negative amount.
- `parse_row(row)` converts one CSV row into an `Entry`.
- `load_ledger(path, delimiter=",")` reads a whole file, sorted by date.
- `balance(entries)` adds up all amounts.
- `monthly_totals(entries)` groups amounts by calendar month.
- `by_category(entries, category)` filters entries by category.
- `largest_expense(entries)` finds the most negative entry.
- `to_json(entries)` serialises entries to JSON.

## Example

```python
from pathlib import Path

from ledger import balance, by_category, load_ledger

entries = load_ledger(Path("2026.csv"), delimiter=";")
print(balance(by_category(entries, "rent")))
```
