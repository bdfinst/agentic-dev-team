"""The /benchmark script template must throttle the measured page and match the SKILL metrics."""

import re
from pathlib import Path

SKILL = (
    Path(__file__).resolve().parents[2]
    / "plugins/dev-team/skills/performance-benchmark"
)
SCRIPT = (SKILL / "references/benchmark-script.md").read_text()
SKILL_MD = (SKILL / "SKILL.md").read_text()


def _js():
    return re.search(r"```javascript\n(.*?)```", SCRIPT, re.DOTALL).group(1)


def test_throttling_attaches_to_the_measured_page():
    js = _js()
    assert "context.newCDPSession(await context.newPage())" not in js
    assert len(re.findall(r"context\.newPage\(\)", js)) == 1, "no throwaway page"
    assert js.index("const page = await context.newPage()") < js.index(
        "newCDPSession(page)"
    )


def test_inp_is_collected_by_the_script():
    assert "INP" in _js()
    assert "interactionId" in _js()


def test_retired_fid_is_not_listed():
    assert "FID" not in SKILL_MD
    assert "first-input" not in SKILL_MD + SCRIPT


def test_3g_profile_is_implemented():
    js = _js()
    assert "3g" in js
    assert "400 * 1024 / 8" in js


def test_inp_sample_cannot_navigate_and_null_inp_warns():
    js = _js()
    assert 'keyboard.press("Shift")' not in js
    assert "elementFromPoint" in js and "mouse.click(safePoint" in js
    assert "INP not collected" in js


def test_unknown_throttle_profile_fails_clearly():
    assert "Unknown throttle profile" in _js()
