---
name: tax-rule
description: Add a tax rule module for a new region. Use when asked to add a country.
user-invocable: true
---

# Tax Rule

1. Copy `app/tax/eu.py` as the template for the new region.
2. Add the rates as `Decimal` values in the new module.
3. Add a test in `tests/` named `test_tax_<region>.py`.
4. Run `make lint-all` and fix every finding.
