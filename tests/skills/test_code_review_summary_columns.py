"""The code-review summary example must not show the retired Model Tier column."""

from pathlib import Path

FORMAT = (
    Path(__file__).resolve().parents[2]
    / "plugins/dev-team/skills/code-review/output-format.md"
)


def test_summary_table_has_no_retired_model_tier_column():
    assert "Model Tier" not in FORMAT.read_text(encoding="utf-8")
