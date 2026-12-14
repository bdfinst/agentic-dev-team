# Churn Pipeline

A Python pipeline that trains and evaluates a churn model from weekly customer exports.

## Architecture

- **Runtime**: Python 3.11, scikit-learn, pandas; entry point `pipeline/run.py`
- **Steps**: one module per step in `pipeline/steps/`
- **Config**: seed and input path in `config/pipeline.yaml`
- **Reports**: an accuracy line printed after each evaluation
- **Tests**: pytest suites in `tests/`

## Directory Structure

- `pipeline/run.py` — runs the steps in order
- `pipeline/config.py` — loads `config/pipeline.yaml`
- `pipeline/evaluate.py` — scores the saved model on the hold-out set
- `pipeline/steps/features.py` — builds model features from the export
- `pipeline/steps/train.py` — fits the model
- `config/pipeline.yaml` — seed, input path and model parameters
- `scripts/fetch_export.sh` — downloads the latest weekly export
- `tests/` — pytest suites

## Commands

- `make train` — run the pipeline from export to `model.joblib`
- `make evaluate` — score `model.joblib` on `holdout.csv`
- `make test` — run pytest once
- `make lint` — run ruff over `pipeline/` and `tests/`

## Coding Conventions

- Set a random seed in every pipeline step.
- Read all parameters from `config/pipeline.yaml`; keep no constants in step code.
- Log the row count at the start and end of every step.

## Rules

- Name each test file `test_<module>.py` and keep it under `tests/`.
- Every step leaves its random seed unset so each run uses a different split.
- Run `make lint` and `make test` before every commit.
- Keep each step module under 120 lines and split it when it grows past that.

## Skills and Agents

- `plugins/churn-pipeline/skills/add-step/SKILL.md` — add a pipeline step with its seed and config
- `plugins/churn-pipeline/skills/retrain/SKILL.md` — refresh the export and retrain the model
- `plugins/churn-pipeline/agents/` — review and build subagents
