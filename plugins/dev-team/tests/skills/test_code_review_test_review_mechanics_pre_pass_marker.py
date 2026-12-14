"""code-review/SKILL.md step 2b's static-analysis pre-pass calls scripts that
exist.

`test_review_mechanics.py` is only useful if something invokes it.
`agents/test-review.md`'s Protocol Phase 0 expects the *caller* dispatching
test-review to run it per file and supply the result as context, since no
`*-review.md` agent has a Bash tool. `/code-review` step 2b is the established
home for this kind of pre-pass, next to `repo_invariants.py` and
`internal_double_detector.py`.
"""

from __future__ import annotations

import re
from pathlib import Path

from skill_doc_helpers import PLUGIN_ROOT

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "SKILL.md"

_MARKER = "### 2b. Static analysis pre-pass"
_CALL = re.compile(r'python3 "\$CLAUDE_PLUGIN_ROOT/([^"]+\.py)"')


def _step_2b_section() -> str:
    text = SKILL.read_text(encoding="utf-8")
    assert _MARKER in text, "step 2b heading not found"
    section = text.split(_MARKER, 1)[1].split("\n### ", 1)[0]
    return section


def test_step_2b_calls_the_three_pre_pass_scripts_and_they_exist() -> None:
    called = {Path(script).name: script for script in _CALL.findall(_step_2b_section())}
    assert {
        "repo_invariants.py",
        "internal_double_detector.py",
        "test_review_mechanics.py",
    } <= set(called)
    for script in called.values():
        assert (PLUGIN_ROOT / script).is_file(), f"step 2b calls missing {script}"
