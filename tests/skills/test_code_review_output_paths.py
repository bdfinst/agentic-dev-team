"""code-review names ./corrections/ as its output directory and --json as
stdout output."""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT

CODE_REVIEW = (PLUGIN_ROOT / "skills" / "code-review" / "SKILL.md").read_text(
    encoding="utf-8"
)


# contract-pin: command: /code-review --json prints the aggregated JSON to stdout; the /pr quality gate captures it with RESULT=$(...) and CI callers parse it
def test_json_flag_row_documents_stdout_output():
    assert re.search(
        r"`--json` \| Output aggregated JSON to \*\*stdout\*\*", CODE_REVIEW
    )


# contract-pin: path: ./corrections/ directory /code-review writes correction prompts to in the target repository and /apply-fixes reads
def test_corrections_output_directory_is_the_repo_relative_corrections_path():
    assert "./corrections/" in CODE_REVIEW
