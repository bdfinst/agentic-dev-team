# Churn Pipeline

Python 3.12 batch pipeline that trains and scores a customer churn model.

## Commands

- Install: `uv sync`
- Test: `uv run pytest`
- Lint: `uv run ruff check .`
- Train: `uv run python -m churn.train`

## Data

- Read raw files from `data/raw` only.
- Write derived tables to `data/derived` as Parquet.
- Never commit files under `data/`.
- Validate each table schema before training.

## Modeling

- Fix the random seed in every experiment.
- Log metrics to `runs/` as JSON lines.
- Compare each model to the logistic baseline on the same split, with the same metrics, and report the difference in the run log, so that a gain is always measured against a known reference and never against an earlier run that used other data.
- Save the model with its feature list.

## Code

- Use type hints on public functions.
- Keep notebooks out of `src/`.
- Raise `ValueError` for bad input.
- Keep functions under 40 lines.

## Testing

- Test feature code with small in-memory frames.
- Mark slow tests with `@pytest.mark.slow`.
- Run `uv run pytest` before every push.
