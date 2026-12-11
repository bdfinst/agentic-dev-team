"""The REST lint rules of the contract-testing skill.

`references/rest/lint-rules.md` defines each rule and holds the ruleset that the
skill writes to the user's repo. The skill runs the real linter against that
ruleset; these tests check only that the documented rules and fix hints agree
with the tool-stacks table.
"""

from __future__ import annotations

import json
import re

from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, h2_section, table_rows

LINT_RULES = (
    PLUGIN_ROOT
    / "skills"
    / "contract-testing"
    / "references"
    / "rest"
    / "lint-rules.md"
)
FIXTURES = (
    REPO_ROOT / "tests" / "skills" / "fixtures" / "contract_testing" / "rest-lint"
)
SPECTRAL_TIMEOUT_SECONDS = 120

# Each rule, the fixture that breaks only that rule, the locations of its
# findings, and the keyword its fix hint must name.
REASON = "The payment partner requires strict request validation."
NEW_ORDER = "#/components/schemas/NewOrder"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# The strict-request exception (P-6).


def new_order(doc: dict) -> dict:
    return doc["components"]["schemas"]["NewOrder"]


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
FENCE = re.compile(r'^```(\w+) title="([^"]+)"\n(.*?)^```$', re.MULTILINE | re.DOTALL)
RULE_KEY = re.compile(r"^  ([a-z0-9-]+):$", re.MULTILINE)


def shipped_files() -> dict[str, str]:
    """The files the skill writes to the user's repo, by relative path."""
    return {title: body for _lang, title, body in FENCE.findall(DOC_TEXT)}


def documented_rule_names() -> set[str]:
    return {
        row["Rule"].strip("`")
        for row in table_rows(DOC_TEXT[DOC_TEXT.index("## Rules") :])
    }


def ruleset_rule_names() -> set[str]:
    ruleset = shipped_files()[".spectral.yaml"]
    return set(RULE_KEY.findall(ruleset[ruleset.index("\nrules:") :]))


def honored_exception_row() -> dict[str, str]:
    (row,) = table_rows(h2_section(DOC_TEXT, "Honored exceptions"))
    return row
