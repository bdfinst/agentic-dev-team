"""pytest_durations.py sums a junit report into seconds per test file."""

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "pytest_durations.py"

REPORT = """<testsuites><testsuite>
<testcase classname="tests.scripts.test_pytest_shard" name="a" time="1.25"/>
<testcase classname="tests.scripts.test_pytest_shard.TestThing" name="b" time="2.5"/>
<testcase classname="tests.scripts.test_pytest_durations" name="c" time="0.5"/>
<testcase classname="no.such.module" name="d" time="9"/>
</testsuite></testsuites>"""


def _run(report: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(report), "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_it_sums_each_file_including_class_tests_and_names_what_it_skips(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text(REPORT)
    out = tmp_path / "durations.json"

    result = _run(report, out)

    assert result.returncode == 0, result.stderr
    assert json.loads(out.read_text()) == {
        "tests/scripts/test_pytest_durations.py": 0.5,
        "tests/scripts/test_pytest_shard.py": 3.8,
    }
    assert "no.such.module" in result.stderr


def test_a_report_with_no_test_cases_exits_2(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text("<testsuites/>")

    assert _run(report, tmp_path / "out.json").returncode == 2
