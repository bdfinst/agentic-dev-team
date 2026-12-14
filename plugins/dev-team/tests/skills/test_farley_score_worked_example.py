"""farley-score/SKILL.md's worked example is arithmetically correct.

The correct example's per-property rows use the weights from the property
table, and its stated weighted sum, total weight, score, and rating follow from
those rows and from the score-interpretation table.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "farley-score" / "SKILL.md"


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"heading not found: {start!r}"
    return text.split(start, 1)[1].split(end, 1)[0]


def test_worked_example_weights_sum_score_and_rating_follow_from_its_rows() -> None:
    text = SKILL.read_text(encoding="utf-8")
    weights = dict(
        re.findall(
            r"^\| \d \| \*\*(\w+)\*\* \| ([\d.]+) \|",
            _section(text, "## The 8 Properties", "### Scoring anchors"),
            re.MULTILINE,
        )
    )
    example = _section(text, "### Correct scoring output", "### Incorrect")
    rows = re.findall(r"^\| ([A-Za-z]+) \| (\d+) \| ([\d.]+) \|", example, re.MULTILINE)
    stated = re.search(r"= ([\d.]+) / ([\d.]+) = \*\*([\d.]+) \((\w+)\)\*\*", example)
    bands = re.findall(
        r"^\| ([\d.]+) - ([\d.]+) \| (\w+) \|",
        _section(text, "### Score interpretation", "### Suite-level score"),
        re.MULTILINE,
    )
    assert len(weights) == 8
    assert len(rows) == 8
    assert stated
    assert bands
    for name, _score, weight in rows:
        assert weights[name] == weight, f"{name} weight differs from the table"
    weighted_sum = sum(int(score) * float(weight) for _, score, weight in rows)
    total_weight = sum(float(weight) for _, _, weight in rows)
    numerator, denominator, score, rating = stated.groups()
    assert float(numerator) == round(weighted_sum, 1)
    assert float(denominator) == round(total_weight, 1)
    assert float(score) == round(weighted_sum / total_weight, 1)
    (band_rating,) = [
        label for low, high, label in bands if float(low) <= float(score) <= float(high)
    ]
    assert rating == band_rating
