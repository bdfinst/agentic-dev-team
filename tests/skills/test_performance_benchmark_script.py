"""The /benchmark script template must throttle the measured page and match the SKILL metrics."""

import re
from pathlib import Path

SKILL = (
    Path(__file__).resolve().parents[2]
    / "plugins/dev-team/skills/performance-benchmark"
)
SCRIPT = (SKILL / "references/benchmark-script.md").read_text(encoding="utf-8")
SKILL_MD = (SKILL / "SKILL.md").read_text(encoding="utf-8")


def _js():
    return re.search(r"```javascript\n(.*?)```", SCRIPT, re.DOTALL).group(1)


def test_throttling_attaches_to_the_measured_page():
    js = _js()
    assert "context.newCDPSession(await context.newPage())" not in js
    assert len(re.findall(r"context\.newPage\(\)", js)) == 1, "no throwaway page"
    assert js.index("const page = await context.newPage()") < js.index(
        "newCDPSession(page)"
    )


def test_median_and_p95_skip_null_samples():
    assert _js().count("v !== null") >= 2


def test_guards_are_registered_before_navigation_and_inp_has_a_fallback():
    js = _js()
    assert js.index("isNavigationRequest()") < js.index("page.goto")
    assert js.index("'dialog'") < js.index("page.goto")
    assert "keyboard.press('Shift')" in js


def _node(snippet: str) -> dict:
    import json
    import shutil
    import subprocess
    import tempfile

    import pytest

    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d) / "bench.js"
        lib.write_text(_js(), encoding="utf-8")
        out = subprocess.run(
            [node, "-e", f"const b=require({json.dumps(str(lib))});{snippet}"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
    return json.loads(out.stdout)


_FAKE_PLAYWRIGHT = r"""
const calls = {
  cdp: [], gotoTimeouts: [], presses: [], clicks: 0, closed: 0,
  selectedBody: false, dismissed: 0
};
globalThis.__calls = calls;
globalThis.window = globalThis;
const observers = [];
globalThis.PerformanceObserver = class {
  constructor(callback) { observers.push(callback); }
  observe() {}
};
Object.defineProperty(globalThis, 'performance', {
  value: {
    timing: { responseStart: 1, navigationStart: 0, domInteractive: 2, loadEventEnd: 3 },
    getEntriesByType: () => []
  },
  configurable: true
});
const scenario = () => globalThis.__scenario || {};

function makeDocument() {
  const attrs = {};
  if (scenario().bodyTabindex !== undefined) attrs.tabindex = scenario().bodyTabindex;
  const body = {
    attrs,
    getAttribute: (name) => (name in attrs ? attrs[name] : null),
    setAttribute: (name, value) => { attrs[name] = String(value); },
    removeAttribute: (name) => { delete attrs[name]; },
    focus: () => {}
  };
  Object.defineProperty(body, 'tabIndex', { set(value) { attrs.tabindex = String(value); } });
  return {
    body,
    // A selector part that is exactly [tabindex] matches the body while it is focusable.
    querySelector(selector) {
      const parts = selector.split(',').map((part) => part.trim());
      if ('tabindex' in attrs && parts.includes('[tabindex]')) {
        calls.selectedBody = true;
        return body;
      }
      return scenario().focusable ? { focus() {} } : null;
    }
  };
}

function makeDialog() {
  return { type: () => 'alert', dismiss: async () => { calls.dismissed += 1; } };
}

function makePage() {
  const handlers = {};
  const emit = (name, arg) => (handlers[name] || []).forEach((handler) => handler(arg));
  const mainFrame = {};
  const request = (isDocument) => ({
    isNavigationRequest: () => isDocument,
    url: () => 'http://example.test/next',
    frame: () => mainFrame
  });
  return {
    on: (name, handler) => { (handlers[name] = handlers[name] || []).push(handler); },
    mainFrame: () => mainFrame,
    addInitScript: async (fn) => { fn(); },
    goto: async (url, options) => {
      calls.gotoTimeouts.push(options.timeout);
      const s = scenario();
      if (s.gotoTimesOut) {
        const error = new Error('page.goto: Timeout exceeded');
        error.name = 'TimeoutError';
        throw error;
      }
      if (s.dialogOnLoad) emit('dialog', makeDialog());
      if (s.navigationOnLoad) emit('request', request(true));
    },
    waitForTimeout: async () => {},
    waitForFunction: async (fn) => { if (!fn()) throw new Error('timeout'); },
    evaluate: async (fn, arg) => fn(arg),
    keyboard: {
      press: async (key) => {
        calls.presses.push(key);
        const s = scenario();
        if (s.inpOnPress === key) {
          const entry = { entryType: 'event', name: 'keydown', interactionId: 1, duration: s.inpDuration };
          observers.forEach((callback) => callback({ getEntries: () => [entry] }));
        }
        if (s.dialogOnPress === key) emit('dialog', makeDialog());
        if (s.navigationOnPress) emit('request', request(s.navigationOnPress === 'document'));
      }
    },
    mouse: { click: async () => { calls.clicks += 1; } }
  };
}

module.exports = {
  chromium: {
    launch: async () => ({
      newContext: async () => {
        globalThis.document = makeDocument();
        const page = makePage();
        return {
          newPage: async () => page,
          newCDPSession: async () => ({ send: async (method, params) => { calls.cdp.push([method, params]); } })
        };
      },
      close: async () => { calls.closed += 1; }
    })
  }
};
"""


def _run_benchmark(scenario: dict, options: dict) -> dict:
    """Run the template's `benchmark()` against a fake `playwright` module that
    plays `scenario` back, and return its results, error and recorded calls."""
    import json
    import shutil
    import subprocess
    import tempfile

    import pytest

    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "bench.js").write_text(_js(), encoding="utf-8")
        fake = root / "node_modules" / "playwright"
        fake.mkdir(parents=True)
        (fake / "index.js").write_text(_FAKE_PLAYWRIGHT, encoding="utf-8")
        snippet = (
            "(async()=>{"
            f"const b=require({json.dumps(str(root / 'bench.js'))});"
            f"globalThis.__scenario={json.dumps(scenario)};"
            "let results=null,error=null;"
            f"try{{results=await b.benchmark('http://example.test',{json.dumps(options)})}}"
            "catch(e){error=e.message}"
            "console.log(JSON.stringify({results,error,calls:globalThis.__calls,"
            "bodyAttrs:globalThis.document.body.attrs}))"
            "})()"
        )
        out = subprocess.run(
            [node, "-e", snippet],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
    return json.loads(out.stdout)


def test_3g_profile_is_implemented():
    calls = _run_benchmark({}, {"runs": 1, "throttle": "3g"})["calls"]["cdp"]
    conditions = dict(calls)["Network.emulateNetworkConditions"]
    assert conditions["downloadThroughput"] == 400 * 1024 / 8
    assert conditions["uploadThroughput"] == 400 * 1024 / 8
    assert conditions["latency"] == 400
    assert dict(calls)["Emulation.setCPUThrottlingRate"] == {"rate": 4}


def test_unknown_throttle_profile_fails_clearly():
    run = _run_benchmark({}, {"runs": 1, "throttle": "56k"})
    assert run["results"] is None
    assert run["error"].startswith("Unknown throttle profile '56k'")
    assert run["calls"]["closed"] == 1, "the browser must close on the error path"


def test_inp_is_collected_by_the_script():
    scenario = {"inpOnPress": "Escape", "inpDuration": 120}
    [run] = _run_benchmark(scenario, {"runs": 1})["results"]
    assert run["vitals"]["INP"] == 120
    assert not any("INP not collected" in w for w in run["warnings"])


def test_inp_sample_is_a_guarded_keyboard_interaction():
    with_focusable = _run_benchmark({"focusable": True}, {"runs": 1})
    assert with_focusable["calls"]["presses"] == ["Escape", "Shift"]
    assert with_focusable["calls"]["clicks"] == 0
    [run] = with_focusable["results"]
    assert run["vitals"]["INP"] is None
    assert any("INP not collected" in w for w in run["warnings"])
    # Without a focusable element the fallback press never happens.
    assert _run_benchmark({}, {"runs": 1})["calls"]["presses"] == ["Escape"]


def test_fallback_does_not_select_the_temporarily_focusable_body():
    run = _run_benchmark({"focusable": True}, {"runs": 1})
    assert run["calls"]["selectedBody"] is False
    assert run["calls"]["presses"] == ["Escape", "Shift"]


def test_body_tabindex_is_restored_after_the_press():
    assert _run_benchmark({"bodyTabindex": "3"}, {"runs": 1})["bodyAttrs"] == {
        "tabindex": "3"
    }
    assert _run_benchmark({}, {"runs": 1})["bodyAttrs"] == {}


def test_only_new_document_navigations_flag_interference():
    def interfered(scenario):
        [run] = _run_benchmark(scenario, {"runs": 1})["results"]
        return run["interfered"]

    assert interfered({"navigationOnPress": "document"}) is True
    assert interfered({"navigationOnPress": "same-document"}) is False
    assert interfered({"navigationOnLoad": True}) is False


def test_every_dialog_is_recorded_and_only_one_during_the_press_flags_the_run():
    on_load = _run_benchmark({"dialogOnLoad": True}, {"runs": 1})
    [run] = on_load["results"]
    assert run["interfered"] is False
    assert any(w.startswith("dialog opened (alert)") for w in run["warnings"])
    assert on_load["calls"]["dismissed"] == 1

    on_press = _run_benchmark({"dialogOnPress": "Escape"}, {"runs": 1})
    [run] = on_press["results"]
    assert run["interfered"] is True
    assert any("dialog: alert" in w for w in run["warnings"])
    assert any("during the key press" in w for w in run["warnings"])
    assert on_press["calls"]["dismissed"] == 1


def test_goto_timeout_is_caught_scaled_by_profile_and_recorded_as_a_failed_run():
    throttled = _run_benchmark({"gotoTimesOut": True}, {"runs": 2, "throttle": "3g"})
    assert throttled["error"] is None
    assert [r["failed"] for r in throttled["results"]] == [True, True]
    assert (
        "navigation timed out under 3g throttle"
        in throttled["results"][0]["warnings"][0]
    )
    assert throttled["calls"]["gotoTimeouts"] == [120000, 120000]
    assert throttled["calls"]["closed"] == 2

    unthrottled = _run_benchmark({"gotoTimesOut": True}, {"runs": 1})
    assert unthrottled["calls"]["gotoTimeouts"] == [30000]


def test_all_null_inp_is_unmeasured_and_warns_without_failing_the_budget():
    result = _node(
        "const runs=[{vitals:{INP:null,LCP:100}},{vitals:{INP:null,LCP:120}}];"
        "const s=b.summarize(runs);"
        "console.log(JSON.stringify({inp:s.INP,budget:b.checkBudget(s,{INP:200,LCP:2500})}))"
    )
    assert result["inp"]["measured"] is False
    assert result["budget"]["status"] == "pass"
    assert result["budget"]["violations"] == []
    assert any("INP" in w and "16 ms" in w for w in result["budget"]["warnings"])


def test_measured_metrics_within_budget_pass_and_zero_is_measured():
    result = _node(
        "const s=b.summarize([{vitals:{INP:0,LCP:100}},{vitals:{INP:null,LCP:300}}]);"
        "console.log(JSON.stringify({inp:s.INP,budget:b.checkBudget(s,{INP:200,LCP:2500})}))"
    )
    assert result["inp"] == {"median": 0, "p95": 0, "measured": True}
    assert result["budget"]["status"] == "pass"


def test_retired_fid_budget_key_is_ignored_with_a_warning_and_unknown_keys_are_separate():
    result = _node(
        "const s=b.summarize([{vitals:{LCP:100,INP:50},resources:{jsSize:10}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{FID:100,Bogus:1,LCP:2500,jsSize:200000})))"
    )
    assert result["status"] == "pass"
    assert result["violations"] == []
    assert result["unknown"] == ["Bogus"]
    assert any("FID" in w and "retired" in w for w in result["warnings"])


def test_interference_flagged_runs_are_excluded_from_medians():
    result = _node(
        "const s=b.summarize([{interfered:true,vitals:{LCP:9000,INP:900}},"
        "{vitals:{LCP:100,INP:40}},{vitals:{LCP:300,INP:60}}]);"
        "console.log(JSON.stringify({lcp:s.LCP,inp:s.INP}))"
    )
    assert result["lcp"]["median"] == 200
    assert result["inp"]["median"] == 50


def test_other_unmeasured_metrics_still_fail_the_budget():
    result = _node(
        "const s=b.summarize([{vitals:{INP:null,LCP:null}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{LCP:2500})))"
    )
    assert result["status"] == "fail"
    assert result["violations"][0]["status"] == "not measured"


def test_browser_is_always_closed_and_a_failed_evaluate_after_the_press_flags_the_run():
    js = _js()
    assert "try {" in js and "finally {" in js
    assert js.index("finally {") < js.index("await browser.close()")
    assert js.count("await browser.close()") == 1
    assert "interferedWith = " in js and "context destroyed" in js


def test_guard_stays_open_through_collection_and_url_is_compared():
    js = _js()
    assert js.index("metrics = await page.evaluate") < js.rindex("interacting = false")
    assert "urlBeforePress" not in js  # same-document navigations must not flag runs


def test_summarize_carries_interfered_runs_and_unions_warnings():
    result = _node(
        "const s=b.summarize([{interfered:true,warnings:['w1'],vitals:{LCP:1}},"
        "{warnings:['w1','w2'],vitals:{LCP:3}}]);"
        "console.log(JSON.stringify({n:s.interferedRuns,w:s.warnings,lcp:s.LCP}))"
    )
    assert result["n"] == 1
    assert sorted(result["w"]) == ["w1", "w2"]
    assert result["lcp"]["median"] == 3


def test_all_interfered_runs_are_reported_as_such_not_as_not_measured():
    result = _node(
        "const s=b.summarize([{interfered:true,vitals:{LCP:9}},{interfered:true,vitals:{LCP:8}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{LCP:2500})))"
    )
    assert result["status"] == "fail"
    assert result["violations"] == [
        {
            "metric": "LCP",
            "status": "all runs interfered (page reacted to the key press)",
            "limit": 2500,
        }
    ]


def test_try_finally_body_is_indented_one_level():
    js = _js()
    body = js.split("try { // always close the browser", 1)[1].split("} finally {", 1)[
        0
    ]
    lines = [
        ln
        for ln in body.splitlines()
        if ln.strip() and not ln.lstrip().startswith("//")
    ]
    assert all(ln.startswith("      ") for ln in lines[1:]), "try body not re-indented"


def test_guard_waits_for_delayed_handlers_before_collecting():
    js = _js()
    assert js.index("delayed handlers") < js.index("metrics = await page.evaluate")


def test_budget_lookup_ignores_summary_bookkeeping_keys():
    result = _node(
        "const s=b.summarize([{vitals:{LCP:1}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{runs:1,warnings:2,LCP:2500})))"
    )
    assert sorted(result["unknown"]) == ["runs", "warnings"]
    assert result["status"] == "pass"


def test_mobile_flag_mapping_is_defined_once_and_linked():
    bench = (SKILL.parent / "benchmark/SKILL.md").read_text(encoding="utf-8")
    perf = SKILL_MD
    assert SCRIPT.count("## Flag to options mapping") == 1
    assert "device: 'mobile'" in SCRIPT and "throttle: 'mobile'" in SCRIPT
    for text in (bench, perf):
        assert "Flag to options mapping" in text
    assert "375×812, 4x CPU throttle" not in bench
    assert "(4x for mobile, 1x for desktop)" not in perf


def test_all_failed_runs_are_reported_as_failed_not_as_not_measured():
    result = _node(
        "const s=b.summarize([{failed:true,vitals:{LCP:null},warnings:['w']},{failed:true,vitals:{LCP:null}}]);"
        "console.log(JSON.stringify({f:s.failedRuns,b:b.checkBudget(s,{LCP:2500})}))"
    )
    assert result["f"] == 2
    assert (
        result["b"]["violations"][0]["status"]
        == "all runs failed (navigation timed out)"
    )


def test_unevaluated_inp_is_listed_beside_a_pass():
    result = _node(
        "const s=b.summarize([{vitals:{INP:null,LCP:100}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{INP:200,LCP:2500})))"
    )
    assert result["status"] == "pass"
    assert result["unevaluated"] == ["INP"]


#: SKILL.md's metric rows, each mapped to the field the script collects it in.
_METRIC_ROW_FIELDS = {
    "LCP": "LCP",
    "CLS": "CLS",
    "INP": "INP",
    "TTFB": "TTFB",
    "FCP": "FCP",
    "DOM Interactive": "domInteractive",
    "Load Complete": "loadComplete",
    "Total transfer size": "totalTransferSize",
    "JS bundle size": "jsSize",
    "CSS bundle size": "cssSize",
    "Image payload": "imageSize",
    "Request count": "requestCount",
    "Largest resource": "largestResource",
}
#: The one row the script collects but does not summarize per run.
_COLLECTED_ONLY = {"Largest resource"}


def test_every_metric_row_the_skill_lists_maps_to_a_script_field():
    listed = set(re.findall(r"^\| \*\*([^*]+)\*\*", SKILL_MD, flags=re.MULTILINE))
    summary = _node(
        "console.log(JSON.stringify(b.summarize([{vitals:{},resources:{}}])))"
    )
    assert listed, "SKILL.md lists no metrics"
    assert listed == set(_METRIC_ROW_FIELDS), listed ^ set(_METRIC_ROW_FIELDS)
    for row, field in _METRIC_ROW_FIELDS.items():
        if row in _COLLECTED_ONLY:
            assert f"{field}:" in _js(), f"{row}: the script never collects {field}"
        else:
            assert field in summary, f"{row}: summarize() has no {field}"


def test_report_budget_example_keys_are_ones_check_budget_returns_including_unevaluated():
    example = re.search(r'"budget":\s*\{([^}]*)\}', SKILL_MD)
    assert example, "SKILL.md shows no budget example"
    documented = set(re.findall(r'"(\w+)":', example.group(1)))
    returned = _node(
        "const s=b.summarize([{vitals:{LCP:1}}]);"
        "console.log(JSON.stringify(b.checkBudget(s,{LCP:2500})))"
    )
    assert "unevaluated" in documented
    assert documented <= set(returned), documented - set(returned)
