---
name: retrain
description: Refresh the export and retrain the model. Use when asked to retrain.
user-invocable: true
---

# Retrain

1. Run `scripts/fetch_export.sh` to get the latest weekly export.
2. Run `make train-all` and keep the log.
3. Run `make evaluate` and compare the metrics with the last run.
4. Summarize the comparison in the pull request description.
