"""pytest_shard.py splits the CI suite into disjoint, complete shards."""

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "pytest_shard.py"
# The directory list and ignores chk_hook_units runs, read from ci-local.sh.
CI_LOCAL = (REPO / "scripts" / "ci-local.sh").read_text()


def _run(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name, size in {
        "a/test_big.py": 900,
        "a/test_mid.py": 500,
        "b/test_small.py": 100,
        "b/test_tiny.py": 10,
        "b/helper.py": 5000,
        "b/test_skip.py": 50,
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#" * size)
    return tmp_path


def _shard(tree: Path, spec: str) -> set[str]:
    result = _run("--shard", spec, "a", "b", "--ignore", "b/test_skip.py", cwd=tree)
    assert result.returncode == 0, result.stderr
    return set(result.stdout.split())


def test_shards_are_disjoint_and_cover_every_test_file(tree):
    shards = [_shard(tree, f"{i}/3") for i in (1, 2, 3)]
    everything = {"a/test_big.py", "a/test_mid.py", "b/test_small.py", "b/test_tiny.py"}
    assert set().union(*shards) == everything
    assert sum(len(s) for s in shards) == len(everything)


def test_the_largest_file_gets_a_shard_to_itself_first(tree):
    assert _shard(tree, "1/3") == {"a/test_big.py"}


def test_the_split_is_deterministic(tree):
    assert _shard(tree, "2/3") == _shard(tree, "2/3")


@pytest.mark.parametrize("spec", ["0/3", "4/3", "x", "1/0", "1-3"])
def test_a_bad_shard_spec_exits_2(tree, spec):
    result = _run("--shard", spec, "a", cwd=tree)
    assert result.returncode == 2
    assert "shard" in result.stderr


def test_an_empty_shard_exits_2(tree):
    result = _run("--shard", "5/5", "a", cwd=tree)
    assert result.returncode == 2
    assert "holds no test files" in result.stderr


def test_real_suite_shards_partition_what_pytest_would_collect():
    dirs = [
        "plugins/dev-team/tests",
        "tests/repo",
        "tests/agents",
        "tests/commands",
        "tests/docs",
        "tests/knowledge",
        "tests/stack_aware",
        "tests/skills",
        "tests/scripts",
        "tests/hooks",
    ]
    ignores = [
        "tests/scripts/test_csharp_stryker_net_wrapper.py",
        "tests/scripts/test_csharp_stryker_net_status_loop.py",
    ]
    flags = [x for p in ignores for x in ("--ignore", p)]
    seen: list[str] = []
    for i in (1, 2, 3, 4):
        out = _run("--shard", f"{i}/4", *dirs, *flags, cwd=REPO)
        assert out.returncode == 0, out.stderr
        seen += out.stdout.split()
    assert len(seen) == len(set(seen)), "a file is in two shards"
    expected = {
        str(p.relative_to(REPO)) for d in dirs for p in (REPO / d).rglob("test_*.py")
    }
    expected -= set(ignores)
    assert set(seen) == expected


def test_ci_local_shards_only_through_this_script():
    assert "scripts/pytest_shard.py" in CI_LOCAL


# -- balancing by measured seconds -------------------------------------------


def _durations_file(tree: Path, seconds: dict[str, float]) -> Path:
    import json

    path = tree / "durations.json"
    path.write_text(json.dumps(seconds))
    return path


def _timed_shard(tree: Path, spec: str, durations: Path) -> set[str]:
    result = _run(
        "--shard",
        spec,
        "a",
        "b",
        "--ignore",
        "b/test_skip.py",
        "--durations",
        str(durations),
        cwd=tree,
    )
    assert result.returncode == 0, result.stderr
    return set(result.stdout.split())


def test_a_small_but_slow_file_gets_a_shard_to_itself(tree):
    slow_small = _durations_file(
        tree, {"b/test_tiny.py": 900.0, "a/test_big.py": 1.0, "a/test_mid.py": 1.0}
    )

    assert _timed_shard(tree, "1/3", slow_small) == {"b/test_tiny.py"}


def test_a_file_without_a_measurement_weighs_its_size_at_the_measured_rate(tree):
    # test_big (900 bytes) measured at 90s makes 0.1s per byte, so the
    # unmeasured test_mid (500 bytes) weighs 50s and outranks test_small.
    measured = _durations_file(tree, {"a/test_big.py": 90.0})

    assert _timed_shard(tree, "2/3", measured) == {"a/test_mid.py"}


@pytest.mark.parametrize("content", ["[1, 2]", '{"a/test_big.py": "slow"}', "{"])
def test_a_malformed_durations_file_exits_2(tree, content):
    bad = tree / "bad.json"
    bad.write_text(content)

    result = _run("--shard", "1/2", "a", "--durations", str(bad), cwd=tree)

    assert result.returncode == 2


def test_the_committed_durations_split_into_shards_within_15_percent_of_the_mean(
    monkeypatch,
):
    """Balance by the recorded seconds. It does not catch a new slow file, which
    the durations file does not list yet: regenerate it when shard times drift."""
    monkeypatch.chdir(REPO)
    sys.path.insert(0, str(REPO / "scripts"))
    import pytest_shard

    durations = pytest_shard.load_durations(pytest_shard.DURATIONS_FILE)
    assert durations, "scripts/pytest-durations.json is missing or empty"
    files = [Path(name) for name in durations if Path(name).is_file()]

    shards = pytest_shard.assign(files, 4, durations)

    loads = [sum(durations[f.as_posix()] for f in shard) for shard in shards]
    assert max(loads) <= 1.15 * (sum(loads) / 4), loads
