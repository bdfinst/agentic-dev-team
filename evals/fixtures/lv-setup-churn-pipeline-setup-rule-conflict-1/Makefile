.PHONY: train evaluate test lint

train:
	python -m pipeline.run

evaluate:
	python -m pipeline.evaluate

test:
	pytest -q

lint:
	ruff check pipeline tests
