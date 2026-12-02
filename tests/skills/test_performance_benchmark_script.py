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


def test_inp_sample_is_a_guarded_keyboard_interaction():
    js = _js()
    assert "mouse.click" not in js
    assert "keyboard.press" in js
    assert "framenavigated" in js and "'dialog'" in js
    assert "waitForFunction" in js and "?? null" in js
    assert "INP not collected" in js


def test_median_and_p95_skip_null_samples():
    assert _js().count("v !== null") >= 2


def test_unknown_throttle_profile_fails_clearly():
    assert "Unknown throttle profile" in _js()


def test_guards_are_registered_before_navigation_and_inp_has_a_fallback():
    js = _js()
    assert js.index("framenavigated") < js.index("page.goto")
    assert js.index("'dialog'") < js.index("page.goto")
    assert "keyboard.press('Shift')" in js


def test_fallback_does_not_select_the_temporarily_focusable_body():
    assert "[tabindex]:not(body)" in _js()
    assert "clicks a point" not in SKILL_MD
