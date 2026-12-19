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
- Compare each model to the logistic baseline.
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

## Release

1. Run `uv run python -m churn.train` on the latest cut.
2. Open the metrics file under `runs/`.
3. Compare the AUC to the logistic baseline.
4. Copy the model and its feature list to `models/`.
5. Update `models/current.json` to point at the new files.
6. Run `uv run python -m churn.score` on a sample.
7. Check the score histogram against the last release.
8. Tag the commit and push the tag.
