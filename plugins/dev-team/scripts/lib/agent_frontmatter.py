"""plugins/dev-team/scripts/lib/agent_frontmatter.py — read an agent file's `model:`.

The one reader of the `model:` key in an agent file's YAML frontmatter, shared
by `tier_ladder.parse_agent_model` (which treats a missing model as an error) and
`verify_tier.py` (which treats it as `inherit`). The reader returns the declared
value as written, so every model name passes through, `fable` included; each
caller decides which names it accepts.
"""

from __future__ import annotations

import re

FRONTMATTER_DELIMITER = "---"
_MODEL_LINE = re.compile(r"^model:\s*(?P<value>.*?)\s*$")
_QUOTES = "\"'"


def read_model(agent_markdown: str) -> str | None:
    """The top-level `model:` value of the frontmatter, quotes removed, or None
    when the file has no frontmatter or no non-empty `model:` line in it."""
    lines = agent_markdown.splitlines()
    if not lines or lines[0].strip() != FRONTMATTER_DELIMITER:
        return None
    for line in lines[1:]:
        if line.strip() == FRONTMATTER_DELIMITER:
            break
        match = _MODEL_LINE.match(line)
        if match:
            declared = match.group("value").strip(_QUOTES)
            if declared:
                return declared
    return None
