"""`/code-review` wires `focus_payload.py` into step 4 and reports a failure in step 7.

The opt-in, scope, base, and fallback decisions live in `focus_payload.py` and
are behavior-tested in `plugins/dev-team/tests/scripts/test_focus_payload.py`.
These checks cover only the seams between that script and the docs: the scopes
step 4 passes, the unavailable sentence step 7 and `output-format.md` print, and
the variable the process doc names.
"""

from __future__ import annotations

import re
import sys

from skill_doc_helpers import section

from _repo_root import REPO_ROOT

SKILL_DIR = REPO_ROOT / "plugins/dev-team/skills/code-review"
SKILL = SKILL_DIR / "SKILL.md"
OUTPUT_FORMAT = SKILL_DIR / "output-format.md"
PROCESS_DOC = REPO_ROOT / "plugins/dev-team/docs/code-review-process.md"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import focus_payload

SCOPE_TOKEN_RE = re.compile(r"--scope ([a-z]+)\b")
FENCED_BLOCK_RE = re.compile(r"^```.*?^```[^\n]*$", re.DOTALL | re.MULTILINE)


DETAIL_PLACEHOLDER = "<detail>"


def _skill_step(number: int) -> str:
    return section(
        SKILL.read_text(encoding="utf-8"),
        rf"^### {number}\. ",
        boundary_pattern=r"^### ",
    )


def _one_line(text: str) -> str:
    return " ".join(text.split())


# contract-pin: command: the --scope values step 4 passes to focus_payload.py are the script's own SCOPES
def test_step_4_passes_exactly_the_scopes_focus_payload_accepts() -> None:
    step_4 = _skill_step(4)
    assert step_4, "SKILL.md has no step 4"
    assert "focus_payload.py" in step_4
    assert set(SCOPE_TOKEN_RE.findall(step_4)) == set(focus_payload.SCOPES)


# contract-pin: command: the step 4 paragraph that names focus_payload.py also names correctness-review, the only lens it feeds
def test_step_4_focus_paragraph_names_correctness_review() -> None:
    prose = FENCED_BLOCK_RE.sub("", _skill_step(4))
    paragraphs = [p for p in re.split(r"\n\s*\n", prose) if "focus_payload.py" in p]
    assert paragraphs, "step 4 has no prose paragraph naming focus_payload.py"
    assert all("correctness-review" in p for p in paragraphs)


# contract-pin: command: step 7 prints focus_payload.unavailable_sentence verbatim
def test_step_7_prints_the_scripts_unavailable_sentence() -> None:
    step_7 = _skill_step(7)
    assert step_7, "SKILL.md has no step 7"
    expected = focus_payload.unavailable_sentence(DETAIL_PLACEHOLDER)
    assert expected in _one_line(step_7)


# contract-pin: command: output-format.md documents focus_payload.unavailable_sentence verbatim
def test_output_format_documents_the_scripts_unavailable_sentence() -> None:
    text = _one_line(OUTPUT_FORMAT.read_text(encoding="utf-8"))
    expected = focus_payload.unavailable_sentence(DETAIL_PLACEHOLDER)
    assert expected in text


# contract-pin: anchor: the Focus list paragraph points at the step 4 opt-in that runs it
def test_focus_list_paragraph_points_at_the_step_4_opt_in() -> None:
    step_3 = _skill_step(3)
    assert step_3, "SKILL.md has no step 3"
    paragraph = next(
        (p for p in re.split(r"\n\s*\n", step_3) if p.startswith("**Focus list.**")),
        "",
    )
    assert paragraph, "step 3 has no Focus list paragraph"
    assert "Step 4" in paragraph


# contract-pin: command: the process doc names DEV_TEAM_REVIEW_FOCUS in its Invocation and step 4 sections
def test_process_doc_names_the_focus_variable_in_invocation_and_step_4() -> None:
    text = PROCESS_DOC.read_text(encoding="utf-8")
    invocation = section(text, r"^## Invocation", boundary_pattern=r"^## ")
    step_4 = section(text, r"^### 4\. ", boundary_pattern=r"^### ")
    assert invocation, "process doc has no Invocation section"
    assert step_4, "process doc has no step 4 section"
    assert focus_payload.ENV_VAR in invocation
    assert focus_payload.ENV_VAR in step_4
