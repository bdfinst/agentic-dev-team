---
name: add-step
description: Add a pipeline step with its seed and config. Use when asked for a new step.
user-invocable: true
---

# Add Step

1. Copy `pipeline/steps/features.py` as the starting point.
2. Read the seed from `config/pipeline.yaml` and pass it to every random call.
3. Add a repeatability test in `tests/`.
4. Run `make test` and confirm it passes.
