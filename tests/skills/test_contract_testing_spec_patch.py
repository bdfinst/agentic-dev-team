"""The spec-patch flow of the contract-testing skill (`references/spec-patch.md`):
the patch that fixes a spec that fails lint, and the rule that applies it only
after the user approves it, never in an unattended run.

Provenance. The reference evaluator `contract_testing_spec_patch_evaluator`
builds the patch from the findings of the lint evaluator and runs the flow in a
real git repo, with the real `git apply`. It is a model of the procedure, not a
recording of a live model run. Two oracles hold literals written by hand from the
fixture and call no evaluator for their expected values: the patch text and the
decline output. The seeded-bad flows show each check can fail. No test starts a
tool or a container."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from contract_testing_lint_evaluator import evaluate
from contract_testing_spec_patch_evaluator import (
    APPLY,
    PATCH_SUFFIX,
    PATCHED_RULES,
    PROMPT,
    UNPATCHED_RULES,
    build_patch,
    canonical,
    fixed_spec,
    patch_name,
    run_flow,
)
from skill_doc_helpers import PLUGIN_ROOT, all_fenced_blocks, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SPEC_PATCH_DOC = SKILL_DIR / "references" / "spec-patch.md"
FIXTURES = Path(__file__).parent / "fixtures" / "contract_testing"
SEEDED_SPEC = FIXTURES / "spec-patch" / "openapi.json"
SPEC_REL = "openapi.json"
PATCH_REL = "openapi.contract-patch.diff"

#: The patch for the seeded spec, written by hand: each fix adds its key as the
#: first key of its object, so the patch only adds lines.
EXPECTED_PATCH = """\
--- a/openapi.json
+++ b/openapi.json
@@ -9,10 +9,39 @@
       "get": {
         "operationId": "getOrder",
         "responses": {
+          "default": {
+            "description": "Error",
+            "content": {
+              "application/json": {
+                "schema": {
+                  "additionalProperties": false,
+                  "required": [
+                    "message"
+                  ],
+                  "type": "object",
+                  "properties": {
+                    "message": {
+                      "type": "string"
+                    }
+                  }
+                },
+                "example": {
+                  "message": "example"
+                }
+              }
+            }
+          },
           "200": {
             "description": "The order",
             "content": {
               "application/json": {
+                "example": {
+                  "id": "example",
+                  "note": "example",
+                  "shipping": {
+                    "city": "example"
+                  }
+                },
                 "schema": {
                   "$ref": "#/components/schemas/Order"
                 }
@@ -26,6 +55,7 @@
   "components": {
     "schemas": {
       "Order": {
+        "additionalProperties": false,
         "type": "object",
         "required": [
           "id"
@@ -35,9 +65,15 @@
             "type": "string"
           },
           "note": {
+            "nullable": false,
             "type": "string"
           },
           "shipping": {
+            "nullable": false,
+            "required": [
+              "city"
+            ],
+            "additionalProperties": false,
             "type": "object",
             "properties": {
               "city": {
"""

#: What a declined run prints from the summary on, written by hand.
EXPECTED_DECLINE = f"""\
[spec patch] 3 hunks in 5 rules
response-schemas-closed (2)
required-fields-listed (1)
optional-fields-state-nullable (2)
operations-list-error-responses (1)
operation-bodies-have-examples (1)
Patch: {PATCH_REL}
{PROMPT}
Declined. The spec is unchanged and the skill wrote no test.
Patch kept: {PATCH_REL}
Apply: git -C "<target>" apply "{PATCH_REL}"
Next: /contract-testing "<target>" --component "<component>"
contract-testing-result: blocked
"""

GIT_ENV_NAMES = ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in GIT_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    (root / ".gitignore").write_text("target/\n", encoding="utf-8")
    shutil.copy(SEEDED_SPEC, root / SPEC_REL)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def flow(repo: Path, *answers: str | None, **kwargs):
    """Run the flow, answering each prompt in turn; `None` once answers run out."""
    queue = list(answers)
    return run_flow(
        repo,
        SPEC_REL,
        lambda prompt: queue.pop(0) if queue else None,
        scratch=repo / "target" / "contract-testing-scratch",
        **kwargs,
    )


def spec_text(repo: Path) -> str:
    return (repo / SPEC_REL).read_text(encoding="utf-8")


SEEDED_TEXT = SEEDED_SPEC.read_text(encoding="utf-8")
#: The spec after an edit inside the context of a hunk.
DRIFTED_TEXT = SEEDED_TEXT.replace('"getOrder"', '"getOrderById"')


def removed_lines(patch: str) -> list[str]:
    """The lines a patch removes: a spec line it changes or drops."""
    return [
        line
        for line in patch.splitlines()
        if line.startswith("-") and not line.startswith("--- ")
    ]


def sorted_keys_patch(spec_rel: str, text: str) -> str:
    """A seeded-bad builder: it writes the fixed spec with sorted keys, so the
    patch touches lines that no rule needs."""
    fixed = canonical(
        json.loads(json.dumps(fixed_spec(json.loads(text)), sort_keys=True))
    )
    return "".join(
        difflib.unified_diff(
            text.splitlines(keepends=True),
            fixed.splitlines(keepends=True),
            fromfile=f"a/{spec_rel}",
            tofile=f"b/{spec_rel}",
        )
    )


# --- the patch --------------------------------------------------------------


def test_the_patch_for_the_seeded_spec_is_the_hand_written_diff():
    assert build_patch(SPEC_REL, SEEDED_TEXT) == EXPECTED_PATCH


def test_the_patch_removes_no_line_of_the_spec():
    assert removed_lines(build_patch(SPEC_REL, SEEDED_TEXT)) == []


def test_a_patch_that_rewrites_unrelated_lines_is_caught_by_the_removed_line_check():
    seeded_bad = sorted_keys_patch(SPEC_REL, SEEDED_TEXT)
    assert removed_lines(seeded_bad) != []


def test_the_patch_leaves_no_patched_rule_finding(repo):
    patch_file = repo / PATCH_REL
    patch_file.write_text(build_patch(SPEC_REL, SEEDED_TEXT), encoding="utf-8")
    git(repo, "apply", PATCH_REL)
    findings = evaluate(json.loads(spec_text(repo)))
    assert {rule: found for rule, found in findings.items() if found} == {}


def test_a_spec_with_no_patched_rule_finding_gets_no_patch():
    compliant = (FIXTURES / "rest-lint" / "compliant.json").read_text(encoding="utf-8")
    text = canonical(json.loads(compliant))
    assert build_patch(SPEC_REL, text) == ""


def test_a_schema_that_states_the_wrong_value_gets_the_right_one_not_both():
    compliant = (FIXTURES / "rest-lint" / "compliant.json").read_text(encoding="utf-8")
    doc = json.loads(
        compliant.replace(
            '"additionalProperties": false', '"additionalProperties": true'
        )
    )
    assert evaluate(doc)["response-schemas-closed"] != []

    assert evaluate(fixed_spec(doc))["response-schemas-closed"] == []


@pytest.mark.parametrize("rule", sorted(UNPATCHED_RULES))
def test_a_rule_that_needs_a_decision_is_left_as_a_finding(repo, rule):
    many = (FIXTURES / "rest-lint" / "many-violations.json").read_text(encoding="utf-8")
    text = canonical(json.loads(many))
    (repo / SPEC_REL).write_text(text, encoding="utf-8")
    patch = build_patch(SPEC_REL, text)
    assert patch != ""
    assert "x-contract-testing-reject-unknown-fields" not in patch
    (repo / PATCH_REL).write_text(patch, encoding="utf-8")
    git(repo, "apply", PATCH_REL)

    patched = evaluate(json.loads(spec_text(repo)))

    assert len(patched[rule]) > 0


def test_the_patch_file_sits_next_to_the_spec_named_for_its_stem():
    assert patch_name("openapi.json") == PATCH_REL
    assert patch_name("api/v2/orders.json") == "api/v2/orders" + PATCH_SUFFIX


# --- the answers ------------------------------------------------------------


def test_apply_writes_the_patch_then_changes_the_spec_and_prints_the_revert(repo):
    result = flow(repo, "apply", target="<target>")
    assert result.applied
    assert json.loads(spec_text(repo)) != json.loads(SEEDED_TEXT)
    assert (repo / PATCH_REL).read_text(encoding="utf-8") == EXPECTED_PATCH
    assert 'Revert: git -C "<target>" apply -R "openapi.contract-patch.diff"' in (
        result.output
    )
    assert (result.tree_code, result.tree_output) == (0, "")


def test_the_printed_revert_command_restores_the_spec_byte_for_byte(repo):
    flow(repo, "apply")
    git(repo, "apply", "-R", PATCH_REL)
    assert spec_text(repo) == SEEDED_TEXT


def test_show_prints_the_full_diff_then_asks_again(repo):
    result = flow(repo, "show", "decline")
    shown = result.output[result.output.index(PROMPT) + 1 :]
    assert shown[: len(EXPECTED_PATCH.splitlines())] == EXPECTED_PATCH.splitlines()
    assert result.output.count(PROMPT) == 2
    assert not result.applied


def test_show_then_apply_applies(repo):
    assert flow(repo, "show", "apply").applied


@pytest.mark.parametrize(
    "answer",
    ["decline", "", " ", "yes", "y", "Apply", "APPLY", "apply it", "applied", None],
)
def test_any_answer_other_than_apply_or_show_declines_and_changes_nothing(repo, answer):
    result = flow(repo, answer)
    assert not result.applied
    assert spec_text(repo) == SEEDED_TEXT
    assert (repo / PATCH_REL).read_text(encoding="utf-8") == EXPECTED_PATCH


def test_a_declined_run_prints_the_patch_path_the_apply_command_and_the_rerun(repo):
    result = flow(repo, "decline")
    assert "\n".join(result.output) + "\n" == EXPECTED_DECLINE


def test_the_decline_example_in_the_reference_is_what_a_declined_run_prints():
    (example,) = [
        block
        for block in all_fenced_blocks(SPEC_PATCH_DOC.read_text(encoding="utf-8"))
        if block.startswith("[spec patch]")
    ]
    assert example.rstrip("\n") + "\n" == EXPECTED_DECLINE


def test_a_spec_that_changed_after_the_patch_was_written_changes_nothing(repo):
    def drift(prompt: str) -> str:
        (repo / SPEC_REL).write_text(DRIFTED_TEXT, encoding="utf-8")
        return "apply"

    result = run_flow(
        repo,
        SPEC_REL,
        drift,
        scratch=repo / "target" / "contract-testing-scratch",
    )
    assert not result.applied
    assert spec_text(repo) == DRIFTED_TEXT
    assert (
        "The patch does not apply to openapi.json: the file changed after the "
        "patch was written. Nothing changed."
    ) in result.output
    assert (repo / PATCH_REL).exists()


def test_an_unattended_run_writes_the_patch_and_leaves_the_spec_byte_identical(repo):
    def never(prompt: str) -> str:
        raise AssertionError("an unattended run asked a question")

    result = run_flow(
        repo,
        SPEC_REL,
        never,
        scratch=repo / "target" / "contract-testing-scratch",
        unattended=True,
    )
    assert not result.applied
    assert (repo / SPEC_REL).read_bytes() == SEEDED_TEXT.encode()
    patch = (repo / PATCH_REL).read_text(encoding="utf-8")
    assert re.findall(r"^@@ ", patch, re.MULTILINE) != []
    assert PROMPT not in result.output
    assert "The skill applied nothing. Generation was blocked by lint." in (
        result.output
    )
    assert result.output[-1] == "contract-testing-result: blocked"


def test_an_unattended_run_generates_no_test_and_changes_only_the_patch(repo):
    run_flow(
        repo,
        SPEC_REL,
        lambda prompt: "apply",
        scratch=repo / "target" / "contract-testing-scratch",
        unattended=True,
    )
    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert status == f"?? {PATCH_REL}\n"


# --- seeded-bad flows -------------------------------------------------------


def applied_without_approval(result, answer: str | None, unattended: bool) -> bool:
    return result.applied and (unattended or answer != "apply")


def test_a_flow_that_approves_every_answer_applies_on_an_unrecognized_answer(repo):
    result = flow(repo, "yes please", policy=lambda answer: APPLY)
    assert applied_without_approval(result, "yes please", False)


def test_a_flow_that_approves_every_run_applies_when_unattended(repo):
    result = run_flow(
        repo,
        SPEC_REL,
        lambda prompt: None,
        scratch=repo / "target" / "contract-testing-scratch",
        unattended=True,
        policy=lambda answer: APPLY,
    )
    assert applied_without_approval(result, None, True)


# --- the reference matches the patch rules ----------------------------------


def test_the_reference_table_lists_the_patched_rules_in_lint_order():
    doc = SPEC_PATCH_DOC.read_text(encoding="utf-8")
    rows = table_rows(h2_section(doc, "Fixes"))
    assert [row["Rule"].strip("`") for row in rows] == list(PATCHED_RULES)
