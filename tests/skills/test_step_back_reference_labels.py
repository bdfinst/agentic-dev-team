"""Step back-references in prose must point at a real step.

A prose back-reference such as "Step 2b (locate and harvest out-of-repo
tests)" names a numbered step heading in the same document. It must resolve
to a heading that exists, and its inline label must describe that heading.
A reference to another skill's step (`/test-design` Step 3) is out of scope:
its heading lives elsewhere.
"""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT

DOCS = {
    "cd-test-architecture": PLUGIN_ROOT
    / "skills"
    / "cd-test-architecture"
    / "SKILL.md",
    "test-evaluation": PLUGIN_ROOT / "docs" / "test-evaluation.md",
    "session-review": PLUGIN_ROOT / "skills" / "session-review" / "SKILL.md",
    "docker-image-audit": PLUGIN_ROOT / "skills" / "docker-image-audit" / "SKILL.md",
}

_HEADING_RE = re.compile(r"^#{2,4} (?:Step )?(\d+[a-z]?)[.:] (.+)$", re.MULTILINE)
# A step reference, optionally labelled `(label)` or `— label`; a reference
# led by a backticked skill name belongs to that other skill.
_REFERENCE_RE = re.compile(
    r"(?P<skill>`/[\w-]+` )?\bStep (?P<id>\d+[a-z]?)\b"
    r"(?: \((?P<paren>[^)]+)\)| — (?P<dash>[^.,;)]+))?"
)
_MIN_WORD = 5


def _headings(text: str) -> dict[str, str]:
    return {step: title for step, title in _HEADING_RE.findall(text)}


def _references(text: str) -> list[re.Match[str]]:
    """Step references in the prose; the step headings themselves are not references."""
    prose = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    return [m for m in _REFERENCE_RE.finditer(prose) if not m.group("skill")]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= _MIN_WORD}


def test_step_headings_are_not_counted_as_references():
    assert _references("### Step 2: Locate\n\n## Step 3: Run\n") == []
    assert [m.group("id") for m in _references("See Step 2.\n")] == ["2"]


@pytest.mark.parametrize("name", DOCS)
def test_every_step_reference_resolves_to_a_heading_in_the_same_doc(name):
    text = DOCS[name].read_text(encoding="utf-8")
    headings = _headings(text)
    references = _references(text)

    assert headings, f"{name} has no numbered step headings"
    assert references, f"{name} has no step references"
    for ref in references:
        assert ref.group("id") in headings, ref.group(0)


@pytest.mark.parametrize("name", DOCS)
def test_a_labelled_step_reference_describes_the_heading_it_names(name):
    text = DOCS[name].read_text(encoding="utf-8")
    headings = _headings(text)
    labelled = [r for r in _references(text) if r.group("paren") or r.group("dash")]

    assert labelled, f"{name} has no labelled step references"
    for ref in labelled:
        label = ref.group("paren") or ref.group("dash")
        title = headings[ref.group("id")]
        assert _words(label) & _words(title), (
            f"{ref.group(0)!r} does not describe {title!r}"
        )
