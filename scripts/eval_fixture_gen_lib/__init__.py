"""Deterministic fixture generator: mutate a clean seed into a labelled fixture."""

from . import (
    mutations_code,  # noqa: F401  (registers the code-defect mutations)
    mutations_plan,  # noqa: F401  (registers the plan-critic mutations)
    mutations_spec,  # noqa: F401  (registers the spec and Gherkin mutations)
)
from .core import MutationError, generate, write_generated

__all__ = ["MutationError", "generate", "write_generated"]
