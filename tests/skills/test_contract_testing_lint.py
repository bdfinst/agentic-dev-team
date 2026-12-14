"""The REST lint rules of the contract-testing skill.

`references/rest/lint-rules.md` defines each rule and holds the ruleset that the
skill writes to the user's repo. The skill runs the real linter against that
ruleset; these tests check only that the documented rules and fix hints agree
with the tool-stacks table.
"""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT, h2_section, table_rows

LINT_RULES = (
    PLUGIN_ROOT
    / "skills"
    / "contract-testing"
    / "references"
    / "rest"
    / "lint-rules.md"
)

# Each rule, the fixture that breaks only that rule, the locations of its
# findings, and the keyword its fix hint must name.


# The strict-request exception (P-6).


def test_the_spec_lint_row_names_the_requirements_of_the_rules():
    profile = (
        PLUGIN_ROOT
        / "skills"
        / "contract-testing"
        / "references"
        / "profiles"
        / "rest.md"
    ).read_text(encoding="utf-8")
    (lint_row,) = [
        row
        for row in table_rows(h2_section(profile, "Test types"))
        if row["Test type"] == "Spec lint"
    ]
    row_ids = {i.strip() for i in lint_row["Requirements"].split(",")}
    rule_rows = table_rows(h2_section(DOC_TEXT, "Rules"))
    assert row_ids == {row["Requirement"] for row in rule_rows}


# The documented rules and the shipped ruleset.

DOC_TEXT = LINT_RULES.read_text(encoding="utf-8")
