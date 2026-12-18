.PHONY: run test lint fmt migrate

run:
	uvicorn app.main:app --reload --port 8100

test:
	pytest -q

lint:
	ruff check app tests

fmt:
	ruff format app tests

migrate:
	alembic upgrade head
