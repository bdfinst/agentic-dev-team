# Invoice Service

A FastAPI service that creates invoices, applies regional tax rules and exports PDF statements for the billing team.

## Architecture

- **Runtime**: Python 3.12, FastAPI, SQLAlchemy 2; entry point `app/main.py`
- **Routes**: HTTP handlers in `app/routes/`
- **Tax rules**: one module per region in `app/tax/`
- **Database**: PostgreSQL; Alembic migrations in `migrations/`
- **Tests**: pytest suites in `tests/`

## Directory Structure

- `app/main.py` — app factory and router mounting
- `app/routes/invoices.py` — invoice create route
- `app/tax/eu.py` — EU VAT calculation
- `migrations/` — Alembic migration scripts
- `scripts/export_statements.sh` — writes the statement export into a scratch or output folder
- `tests/` — pytest suites

## Commands

- `make run-all` — start the API with reload on port 8100
- `make test` — run pytest once
- `make lint` — run ruff over `app/` and `tests/`
- `make fmt` — format the code with ruff
- `make migrate` — apply pending Alembic migrations

## Coding Conventions

- Use `Decimal` for every money amount; never `float`.
- Validate request bodies with Pydantic models next to the route.
- Raise `InvoiceError` subclasses; routes translate them to HTTP codes.

## Rules

- Name each test file `test_<module>.py` and keep it under `tests/`.
- Money values are `Decimal`, never `float`, in code and in tests.
- Run `make lint` and `make test` before every commit.
- Keep each route handler under 40 lines and move extra logic into a helper function.

## Skills and Agents

- `plugins/invoice-service/skills/release/SKILL.md` — tag and publish a new invoice-service version
- `plugins/invoice-service/skills/tax-rule/SKILL.md` — add a tax rule module for a new region
- `plugins/invoice-service/agents/` — review and build subagents
