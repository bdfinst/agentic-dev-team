"""Unit tests for scripts/web_prototype_inventory.py.

Behavioural. Tests that exercise the git layer (exit codes, stderr, default
branch, deleted files, the CLI flags) and one test per framework fixture run the
CLI against a throwaway repository with a `proto/x` branch. Framework fixture
apps live in tests/scripts/fixtures/web_prototype_inventory/<name>/. Every
other permutation (links, clusters, entities, routes) calls `build_report`
through an in-memory reader, which keeps the file fast.
"""

from __future__ import annotations

import difflib
import json
import os
import posixpath
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS = _REPO_ROOT / "plugins" / "dev-team" / "scripts"
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

# importlib import mode does not put this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import web_prototype_detectors as detectors
import web_prototype_inventory as inventory_module
from git_fixtures import git, init, isolate_git
from web_prototype_inventory import ChangedFile, build_report

SCRIPT = _SCRIPTS / "web_prototype_inventory.py"
PREFIX = "web_prototype_inventory: "
# The spec's values, written out: a change to a production constant fails here.
THRESHOLDS = {"routes": 3, "clusters": 2, "isolated_entities": 2}
MAX_SOURCE_CHARS = 1_000_000
MAX_BARREL_HOPS = 8
FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype_inventory"


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch, tmp_path):
    isolate_git(monkeypatch, [tmp_path])


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def make_repo(
    root: Path,
    files: dict[str, str],
    *,
    default: str = "main",
    base_files: dict[str, str] | None = None,
    delete: tuple[str, ...] = (),
) -> Path:
    """A repository whose `default` branch holds a README (and `base_files`) and
    whose `proto/x` branch adds `files` on top of it and deletes `delete`."""
    repo = root / "repo"
    repo.mkdir()
    init(repo, default)
    _write(repo, {"README.md": "base\n", **(base_files or {})})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "switch", "-q", "-c", "proto/x")
    _write(repo, files)
    for name in delete:
        (repo / name).unlink()
    if files or delete:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "prototype")
    return repo


# double-waiver: B1 — the real InventoryReader (GitReader) runs git as a subprocess
class MemReader:
    """An in-memory `InventoryReader`: `files` is HEAD, `base_files` is the base."""

    def __init__(self, files: dict[str, str], base_files: dict[str, str]) -> None:
        self._files = files
        self._base = base_files

    def read(self, path: str) -> str | None:
        return self._files.get(path)

    def exists(self, path: str) -> bool:
        return path in self._files

    def _delta(self, path: str) -> list[str]:
        old = self._base.get(path, "").splitlines()
        new = self._files.get(path, "").splitlines()
        return [
            line
            for line in difflib.unified_diff(old, new, n=0, lineterm="")
            if not line.startswith(("---", "+++", "@@"))
        ]

    def added_lines(self, base: str, path: str) -> list[str]:
        return [x[1:] for x in self._delta(path) if x.startswith("+")]

    def removed_lines(self, base: str, path: str) -> list[str]:
        return [x[1:] for x in self._delta(path) if x.startswith("-")]


def report_for(
    files: dict[str, str],
    *,
    base_files: dict[str, str] | None = None,
) -> dict:
    """The inventory report for a prototype that adds `files` on a base holding
    `base_files`, without touching git."""
    base_files = {"README.md": "base\n", **(base_files or {})}
    reader = MemReader(files, base_files)
    changed = [
        ChangedFile(
            path,
            sum(1 for line in reader._delta(path) if line.startswith("+")),
            sum(1 for line in reader._delta(path) if line.startswith("-")),
            path not in base_files,
        )
        for path in sorted(files)
        if files.get(path) != base_files.get(path)
    ]
    return build_report("main", changed, reader).to_dict()


def react_app(pages: dict[str, tuple[str, str]]) -> dict[str, str]:
    """A React Router app. `pages` maps a route path to (component name, source);
    the component lives in src/pages/<name>.tsx."""
    imports = "".join(f'import {n} from "./pages/{n}";\n' for n, _ in pages.values())
    tags = "".join(
        f'<Route path="{p}" element={{<{n} />}} />' for p, (n, _) in pages.items()
    )
    files = {
        "src/App.tsx": (
            'import { Route, Routes } from "react-router-dom";\n'
            f"{imports}export default () => <Routes>{tags}</Routes>;\n"
        ),
    }
    for name, source in pages.values():
        files[f"src/pages/{name}.tsx"] = source
    return files


def fixture_files(name: str) -> dict[str, str]:
    root = FIXTURES / name
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def run_inventory(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), *extra],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "LC_ALL": "C"},
    )


def inventory(repo: Path, *extra: str) -> dict:
    result = run_inventory(repo, *extra)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class TestUnknownStack:
    def test_lists_every_changed_file_as_unclassified(self, tmp_path):
        repo = make_repo(
            tmp_path,
            {"app/main.py": "print(1)\nprint(2)\n", "docs/notes.txt": "hello\n"},
        )

        report = inventory(repo)

        assert report["files_changed"] == 2
        assert report["loc_added"] == 3
        assert report["loc_deleted"] == 0
        assert report["loc_delta"] == 3
        assert report["unclassified"] == ["app/main.py", "docs/notes.txt"]
        assert report["stack"] == []

    def test_run_from_a_subdirectory_lists_paths_from_the_repository_root(
        self, tmp_path
    ):
        repo = make_repo(
            tmp_path,
            {"app/main.py": "print(1)\n", "docs/notes.txt": "hello\n"},
        )

        report = inventory(repo / "app")

        assert report["unclassified"] == ["app/main.py", "docs/notes.txt"]

    def test_loc_delta_is_added_minus_deleted(self, tmp_path):
        repo = make_repo(tmp_path, {}, base_files={"a.txt": "1\n2\n3\n"})
        (repo / "a.txt").write_text("x\n")
        git(repo, "commit", "-q", "-am", "shrink")

        report = inventory(repo)

        assert (report["loc_added"], report["loc_deleted"], report["loc_delta"]) == (
            1,
            3,
            -2,
        )

    def test_binary_file_counts_as_a_changed_file_with_no_lines(self, tmp_path):
        repo = make_repo(tmp_path, {})
        (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00\xff\xfe")
        git(repo, "add", "logo.png")
        git(repo, "commit", "-q", "-m", "logo")

        report = inventory(repo)

        assert report["files_changed"] == 1
        assert report["loc_delta"] == 0
        assert report["unclassified"] == ["logo.png"]

    def test_unknown_stack_reports_zero_counts_and_unavailable_scope(self):
        report = report_for({"main.py": "x = 1\n"})

        assert set(report["counts"].values()) == {0}
        assert report["scope"]["available"] is False


class TestEmptyDiff:
    def test_no_changes_gives_empty_lists_and_zero_counts(self, tmp_path):
        repo = make_repo(tmp_path, {})

        report = inventory(repo)

        assert report == {
            "base": "main",
            "files_changed": 0,
            "loc_added": 0,
            "loc_deleted": 0,
            "loc_delta": 0,
            "stack": [],
            "routes": [],
            "screens": [],
            "flows": [],
            "components": [],
            "entities": [],
            "clusters": [],
            "unclassified": [],
            "counts": {
                "routes": 0,
                "screens": 0,
                "flows": 0,
                "components": 0,
                "entities": 0,
                "isolated_entities": 0,
                "clusters": 0,
            },
            "scope": {
                "available": False,
                "over_scope": False,
                "reasons": [],
                "thresholds": THRESHOLDS,
            },
        }

    def _clone_with_upstream_ahead(self, root: Path) -> Path:
        """A clone whose proto/x branches off an origin/main that is ahead of the
        clone's own (stale) local main."""
        upstream = root / "upstream"
        upstream.mkdir()
        init(upstream)
        _write(upstream, {"README.md": "base\n"})
        git(upstream, "add", "-A")
        git(upstream, "commit", "-q", "-m", "base")
        git(root, "clone", "-q", str(upstream), "clone")
        repo = root / "clone"
        git(repo, "config", "user.email", "test@test.com")
        git(repo, "config", "user.name", "Test")
        _write(upstream, {"upstream.txt": "u\n"})
        git(upstream, "add", "-A")
        git(upstream, "commit", "-q", "-m", "upstream moved")
        git(repo, "fetch", "-q", "origin")
        git(repo, "switch", "-q", "-c", "proto/x", "origin/main")
        _write(repo, {"a.txt": "x\n"})
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "prototype")
        return repo

    def test_default_branch_is_the_one_origin_head_names(self, tmp_path):
        repo = self._clone_with_upstream_ahead(tmp_path)

        report = inventory(repo)

        assert report["base"] == "origin/main"
        assert report["unclassified"] == ["a.txt"]

    def test_a_dangling_origin_head_falls_back_to_the_local_main(self, tmp_path):
        repo = self._clone_with_upstream_ahead(tmp_path)
        git(repo, "update-ref", "-d", "refs/remotes/origin/main")

        report = inventory(repo)

        assert report["base"] == "main"

    def test_a_tag_named_like_the_default_branch_is_not_the_base(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})
        git(repo, "tag", "main", "HEAD")

        report = inventory(repo)

        assert (report["base"], report["files_changed"]) == ("main", 1)

    def test_a_local_branch_named_like_origin_head_is_not_the_base(self, tmp_path):
        repo = self._clone_with_upstream_ahead(tmp_path)
        git(repo, "branch", "origin/main", "HEAD")

        report = inventory(repo)

        assert (report["base"], report["unclassified"]) == ("origin/main", ["a.txt"])

    def test_default_branch_falls_back_to_master(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"}, default="master")

        report = inventory(repo)

        assert report["base"] == "master"
        assert report["files_changed"] == 1


class TestGitFailure:
    def test_missing_base_ref_exits_2_with_a_git_error_and_no_json(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})

        result = run_inventory(repo, "--base", "no-such-ref")

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr.startswith(f"{PREFIX}invalid base ref 'no-such-ref': ")
        assert result.stderr.count("\n") == 1

    @pytest.mark.parametrize("base", ["--output=pwned", "-x", "--stat"])
    def test_a_base_that_looks_like_a_git_option_is_rejected(self, tmp_path, base):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})

        result = run_inventory(repo, f"--base={base}")

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr.startswith(f"{PREFIX}invalid base ref {base!r}: ")
        assert not any(repo.glob("pwned*"))

    def test_no_default_branch_exits_2(self, tmp_path):
        repo = make_repo(tmp_path, {}, default="trunk")

        result = run_inventory(repo)

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr == (
            f"{PREFIX}no default branch: origin/HEAD, origin/main, origin/master,"
            " main, and master all fail to resolve\n"
        )

    def test_a_remote_main_is_the_base_when_origin_head_is_unset(self, tmp_path):
        repo = make_repo(tmp_path, {"src/app.tsx": "export {};\n"}, default="trunk")
        git(repo, "update-ref", "refs/remotes/origin/main", "trunk")

        report = inventory(repo)

        assert (report["base"], report["files_changed"]) == ("origin/main", 1)

    def test_a_remote_master_is_the_base_when_no_main_exists(self, tmp_path):
        repo = make_repo(tmp_path, {"src/app.tsx": "export {};\n"}, default="trunk")
        git(repo, "update-ref", "refs/remotes/origin/master", "trunk")

        report = inventory(repo)

        assert (report["base"], report["files_changed"]) == ("origin/master", 1)

    def test_a_remote_main_outranks_a_stale_local_main(self, tmp_path):
        repo = make_repo(tmp_path, {"src/app.tsx": "export {};\n"}, default="trunk")
        git(repo, "update-ref", "refs/remotes/origin/main", "trunk")
        git(repo, "update-ref", "refs/heads/main", "HEAD")  # stale: at the tip

        report = inventory(repo)

        assert (report["base"], report["files_changed"]) == ("origin/main", 1)

    def test_main_is_the_base_when_main_and_master_both_exist(self, tmp_path):
        repo = make_repo(tmp_path, {"src/app.tsx": "export {};\n"})
        git(repo, "update-ref", "refs/heads/master", "HEAD")

        report = inventory(repo)

        assert (report["base"], report["files_changed"]) == ("main", 1)

    def test_a_directory_that_is_not_a_repository_reports_gits_own_error(
        self, tmp_path
    ):
        result = run_inventory(tmp_path)

        assert result.returncode == 2
        assert result.stdout == ""
        assert "not a git repository" in result.stderr


class TestGitMissing:
    def test_no_git_on_path_exits_2_with_a_message(self, tmp_path):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(tmp_path)],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PATH": str(tmp_path / "empty")},
        )

        assert (result.returncode, result.stdout) == (2, "")
        assert result.stderr.startswith(PREFIX)
        assert result.stderr.count("\n") == 1


def _logging_git(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """An environment whose `git` logs each call's arguments, then runs git. The
    input of `cat-file` goes to `cat-file.in` beside the log."""
    bin_dir, log = tmp_path / "bin", tmp_path / "git.log"
    bin_dir.mkdir()
    real, stdin_log = shutil.which("git"), tmp_path / "cat-file.in"
    wrapper = bin_dir / "git"
    wrapper.write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\n'
        f'case "$*" in *cat-file*) tee -a "{stdin_log}" | "{real}" "$@"; exit $?;; esac\n'
        f'exec "{real}" "$@"\n'
    )
    wrapper.chmod(0o755)
    path = os.pathsep.join([str(bin_dir), os.environ.get("PATH", "")])
    return {**os.environ, "PATH": path, "LC_ALL": "C"}, log


class TestGitCalls:
    """The git work is a few calls per report, not one or two per changed file."""

    def test_sources_are_read_and_diffed_in_a_few_git_calls(self, tmp_path):
        files = _router(
            '<Route path="/" element={<Home />} />', 'import Home from "./Home";\n'
        )
        files["src/Home.tsx"] = "".join(
            f'import type {{ T{i} }} from "./types/t{i}";\nlet a{i}: T{i};\n'
            for i in range(40)
        )
        files.update(
            {f"src/types/t{i}.ts": f"export interface T{i} {{}}\n" for i in range(40)}
        )
        repo = make_repo(tmp_path, files)
        env, log = _logging_git(tmp_path)

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        assert len(json.loads(result.stdout)["entities"]) == 40
        calls = log.read_text().splitlines()
        reads = [c for c in calls if " show " in c or " cat-file " in c]
        diffs = [c for c in calls if " diff " in c]
        assert [c.split(" cat-file ")[1] for c in reads] == ["--batch"]
        assert len(diffs) == 3, diffs  # the file list, the new files, one batch

    def test_a_blob_over_the_byte_bound_is_never_read(self, tmp_path):
        limit = 4 * MAX_SOURCE_CHARS
        repo = make_repo(
            tmp_path,
            {"big.js": "x" * (limit + 1), "edge.js": "e" * limit, "ok.js": "y"},
        )
        reader = inventory_module.GitReader(str(repo))
        reader.changed(reader.verify_base("main"))

        texts = (reader.read("big.js"), reader.read("edge.js"), reader.read("ok.js"))

        assert texts == (None, "e" * limit, "y")

    def test_the_cli_never_asks_git_for_a_blob_over_the_byte_bound(self, tmp_path):
        files = fixture_files("react-router")
        files["src/big.ts"] = "x" * (4 * MAX_SOURCE_CHARS + 1)
        repo = make_repo(tmp_path, files)
        big = git(repo, "rev-parse", "HEAD:src/big.ts").strip()
        env, log = _logging_git(tmp_path)

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        assert big not in (tmp_path / "cat-file.in").read_text()
        assert big not in log.read_text()

    def test_a_batch_git_answers_short_falls_back_to_one_read_per_blob(self, tmp_path):
        files = fixture_files("react-router")
        repo = make_repo(tmp_path, files)
        expected = inventory(repo)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        wrapper = bin_dir / "git"
        wrapper.write_text(  # `cat-file --batch` answers nothing
            f'#!/bin/sh\ncase "$*" in *"cat-file --batch"*) cat > /dev/null; exit 0;; esac\n'
            f'exec "{shutil.which("git")}" "$@"\n'
        )
        wrapper.chmod(0o755)
        env = {
            **os.environ,
            "PATH": os.pathsep.join([str(bin_dir), os.environ["PATH"]]),
        }

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == expected

    def test_type_files_past_one_diff_batch_are_all_diffed(self, tmp_path):
        n = 1001  # three batches of at most 500, the last one short
        files = _router(
            '<Route path="/" element={<Home />} />', 'import Home from "./Home";\n'
        )
        files["src/Home.tsx"] = "".join(
            f'import type {{ T{i} }} from "./types/t{i}";\nlet a{i}: T{i};\n'
            for i in range(n)
        )
        files.update(
            {f"src/types/t{i}.ts": f"export interface T{i} {{}}\n" for i in range(n)}
        )
        repo = make_repo(tmp_path, files)
        env, log = _logging_git(tmp_path)

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        entities = json.loads(result.stdout)["entities"]
        assert sorted(e["name"] for e in entities if e["used_by"] == ["/"]) == sorted(
            f"T{i}" for i in range(n)
        )
        assert len([c for c in log.read_text().splitlines() if " diff " in c]) == 2 + 3

    @pytest.mark.parametrize(
        "path",
        [
            "src/my types.ts",
            'src/q"t.ts',
            "src/b\\s.ts",
            "src/\u00e9.ts",
            "src/a\tb.ts",
            "src/a\nb.ts",
        ],
    )
    def test_a_type_file_with_a_name_git_quotes_is_diffed_correctly(
        self, tmp_path, path
    ):
        before = "export interface Old { id: string }\n"
        after = (
            "export interface Old extends X { id: string }\nexport interface New {}\n"
        )
        files = react_app({"/a": ("A", "export default () => <p>A</p>;\n")})
        files.update({path: after, "src/plain.ts": after.replace("New", "Plain")})
        repo = make_repo(
            tmp_path, files, base_files={path: before, "src/plain.ts": before}
        )

        report = inventory(repo)

        assert sorted((e["name"], e["file"]) for e in report["entities"]) == [
            ("New", path),
            ("Plain", "src/plain.ts"),
        ]


class TestBlobsAreReadByObjectId:
    """The reader names each blob by its id, so a path cannot name another
    blob than the one whose size was checked."""

    def _reader(self, repo: Path):
        reader = inventory_module.GitReader(str(repo))
        reader.changed(reader.verify_base("main"))
        return reader

    def test_a_path_ending_in_a_carriage_return_reads_its_own_blob(self, tmp_path):
        repo = make_repo(
            tmp_path,
            {
                "src/a.ts\r": "export interface Small {}\n",
                "src/a.ts": "x" * (4 * MAX_SOURCE_CHARS + 1),
            },
        )

        reader = self._reader(repo)

        assert (reader.read("src/a.ts\r"), reader.read("src/a.ts")) == (
            "export interface Small {}\n",
            None,
        )

    def test_a_path_that_is_not_utf8_reads_its_own_blob(self, tmp_path):
        repo = make_repo(tmp_path, {"src/keep.ts": "export {};\n"})

        def add(path: bytes, text: str) -> None:
            oid = (
                subprocess.run(
                    ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
                    input=text.encode(),
                    capture_output=True,
                    check=True,
                )
                .stdout.decode()
                .strip()
            )
            subprocess.run(
                [
                    b"git",
                    b"-C",
                    str(repo).encode(),
                    b"update-index",
                    b"--add",
                    b"--cacheinfo",
                    b"100644," + oid.encode() + b"," + path,
                ],
                check=True,
            )

        add(b"src/b\xff.ts", "small\n")
        add("src/b\ufffd.ts".encode(), "x" * (4 * MAX_SOURCE_CHARS + 1))
        git(repo, "commit", "-q", "-m", "odd names")

        reader = self._reader(repo)

        assert (reader.read("src/b\udcff.ts"), reader.read("src/b\ufffd.ts")) == (
            "small\n",
            None,
        )

    def test_a_type_file_over_the_bound_at_the_base_is_never_diffed(self, tmp_path):
        files = react_app({"/a": ("A", "export default () => <p>A</p>;\n")})
        files["src/t.ts"] = "export interface Old {}\nexport interface New {}\n"
        repo = make_repo(
            tmp_path,
            files,
            base_files={
                "src/t.ts": "export interface Old {}\n"
                + "x" * (4 * MAX_SOURCE_CHARS + 1)
            },
        )
        env, log = _logging_git(tmp_path)

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["entities"] == []
        assert [c for c in log.read_text().splitlines() if "src/t.ts" in c] == []

    def test_sources_with_the_same_content_are_fetched_once(self, tmp_path):
        files = _router(
            '<Route path="/" element={<Home />} />', 'import Home from "./Home";\n'
        )
        files.update({f"src/same{i}.ts": "export const x = 1;\n" for i in range(30)})
        repo = make_repo(tmp_path, files)
        env, _log = _logging_git(tmp_path)

        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        assert result.returncode == 0, result.stderr
        names = (tmp_path / "cat-file.in").read_text().splitlines()
        assert len(names) == len(set(names)) == 2  # App.tsx and the one shared blob


class TestOversizedSourcesEndToEnd:
    def test_the_cli_lists_sources_over_the_caps_as_unclassified(self, tmp_path):
        files = fixture_files("react-router")
        files["src/App.tsx"] = (
            "// x\n" * (MAX_SOURCE_CHARS // 5 + 1) + files["src/App.tsx"]
        )
        files["src/types.ts"] = "export interface T {}\n" + "x" * (4 * MAX_SOURCE_CHARS)
        repo = make_repo(tmp_path, files)

        report = inventory(repo)

        assert report["routes"] == []
        assert report["entities"] == []
        assert {"src/App.tsx", "src/types.ts"} <= set(report["unclassified"])


class TestARefNamedLikeAnOption:
    """A base ref whose name is a git option is read as a ref, never as the
    option: the span passed to git diff is the resolved commit."""

    @pytest.mark.parametrize("option", ["--output=pwned", "--ext-diff", "-p"])
    def test_is_read_as_a_ref_and_writes_nothing(self, tmp_path: Path, option: str):
        repo = make_repo(tmp_path, {"src/app.tsx": "export {};\n"})
        git(repo, "update-ref", f"refs/tags/{option}", "main")
        before = sorted(p.name for p in repo.iterdir())

        report = inventory(repo, f"--base={option}")

        assert report["base"] == option
        assert report["files_changed"] == 1
        assert sorted(p.name for p in repo.iterdir()) == before


class TestNewVersusEditedFiles:
    def test_the_git_layer_tells_a_created_file_from_an_edited_one(self, tmp_path):
        files = react_app({"/a": ("A", "export default () => <p>A</p>;\n")})
        files["src/data/old.json"] = "[1]\n"
        files["src/data/fresh.json"] = "[]\n"
        files["src/types.ts"] = "export interface Old extends B { id: string }\n"
        repo = make_repo(
            tmp_path,
            files,
            base_files={
                "src/data/old.json": "[]\n",
                "src/types.ts": "export interface Old { id: string }\n",
            },
        )

        report = inventory(repo)

        assert [e["name"] for e in report["entities"]] == ["fresh"]


class TestDeletedFiles:
    def test_a_deleted_fixture_or_component_is_neither_an_entity_nor_a_component(
        self, tmp_path
    ):
        repo = make_repo(
            tmp_path,
            react_app({"/a": ("A", "export default () => <p>A</p>;\n")}),
            base_files={
                "src/data/old.json": "[]\n",
                "src/Old.tsx": "export const Old = 1;\n",
            },
            delete=("src/data/old.json", "src/Old.tsx"),
        )

        report = inventory(repo)

        assert report["entities"] == []
        assert report["components"] == []
        assert report["files_changed"] == 4
        assert report["unclassified"] == ["src/Old.tsx", "src/data/old.json"]


FRAMEWORK_CASES = [
    pytest.param(
        "react-router",
        ["/", "/login", "/orders/:id"],
        [("/login", "/"), ("/", "/orders/:id")],
        {
            "/": "src/pages/Home.tsx",
            "/login": "src/pages/Login.tsx",
            "/orders/:id": "src/pages/Order.tsx",
        },
        [],
        id="react-router",
    ),
    pytest.param(
        "next-app",
        ["/", "/login", "/orders/[id]"],
        [("/login", "/")],
        {
            "/": "app/page.tsx",
            "/login": "app/login/page.tsx",
            "/orders/[id]": "app/orders/[id]/page.tsx",
        },
        ["package.json"],
        id="next-app",
    ),
    pytest.param(
        "next-pages",
        ["/", "/login"],
        [("/login", "/")],
        {"/": "pages/index.tsx", "/login": "pages/login.tsx"},
        ["package.json", "pages/_app.tsx"],
        id="next-pages",
    ),
    pytest.param(
        "vue-router",
        ["/", "/login", "/orders/:id"],
        [("/login", "/")],
        {
            "/": "src/views/Home.vue",
            "/login": "src/views/Login.vue",
            "/orders/:id": "src/views/Order.vue",
        },
        [],
        id="vue-router",
    ),
    pytest.param(
        "angular-routes",
        ["/", "/login", "/orders/:id"],
        [("/login", "/")],
        {
            "/": "src/app/home.component.ts",
            "/login": "src/app/login.component.ts",
            "/orders/:id": "src/app/order.component.ts",
        },
        ["src/app/login.component.html"],
        id="angular-routes",
    ),
    pytest.param(
        "sveltekit",
        ["/", "/login", "/orders/[id]"],
        [("/login", "/")],
        {
            "/": "src/routes/+page.svelte",
            "/login": "src/routes/login/+page.svelte",
            "/orders/[id]": "src/routes/orders/[id]/+page.svelte",
        },
        [],
        id="sveltekit",
    ),
]


class TestFrameworks:
    @pytest.mark.parametrize(
        ("fixture", "routes", "edges", "screens", "unclassified"), FRAMEWORK_CASES
    )
    def test_reports_routes_one_screen_per_route_and_edges(
        self, tmp_path, fixture, routes, edges, screens, unclassified
    ):
        repo = make_repo(tmp_path, fixture_files(fixture))

        report = inventory(repo)

        assert report["stack"] == [fixture]
        assert [r["path"] for r in report["routes"]] == sorted(routes)
        assert {s["route"]: s["file"] for s in report["screens"]} == screens
        assert len(report["screens"]) == len(routes)
        assert sorted((f["from"], f["to"]) for f in report["flows"]) == sorted(edges)
        assert report["unclassified"] == unclassified

    def test_next_pages_app_file_is_neither_a_screen_nor_a_component(self):
        report = report_for(fixture_files("next-pages"))

        assert "pages/_app.tsx" not in {s["file"] for s in report["screens"]}
        assert report["components"] == []
        assert "pages/_app.tsx" in report["unclassified"]

    def test_angular_follows_the_template_url_of_a_screen(self):
        report = report_for(fixture_files("angular-routes"))

        assert report["flows"] == [{"from": "/login", "to": "/"}]

    def test_react_router_object_routes_and_index_routes(self):
        report = report_for(
            {
                "src/router.tsx": (
                    'import { createBrowserRouter } from "react-router-dom";\n'
                    'import Home from "./Home";\nimport About from "./About";\n'
                    "export default createBrowserRouter([\n"
                    "  { index: true, element: <Home /> },\n"
                    '  { path: "about", element: <About /> },\n'
                    "]);\n"
                ),
                "src/Home.tsx": "export default () => <p>Home</p>;\n",
                "src/About.tsx": "export default () => <p>About</p>;\n",
            },
        )

        routes = {r["path"]: r["file"] for r in report["routes"]}

        assert routes == {"/": "src/Home.tsx", "/about": "src/About.tsx"}

    def test_react_router_layout_route_is_not_a_screen_and_its_index_child_is(self):
        pages = {
            f"src/{n}.tsx": f"export default () => <p>{n}</p>;\n"
            for n in ("Layout", "Home", "Login", "AdminLayout", "Dash", "Users")
        }
        imports = "".join(
            f'import {n} from "./{n}";\n'
            for n in ("Layout", "Home", "Login", "AdminLayout", "Dash", "Users")
        )
        jsx = (
            'import { Route, Routes } from "react-router-dom";\n'
            f"{imports}export default () => (\n<Routes>\n"
            '<Route path="/" element={<Layout />}>\n'
            "  <Route index element={<Home />} />\n"
            '  <Route path="login" element={<Login />} />\n'
            '  <Route path="/admin" element={<AdminLayout />}>\n'
            "    <Route index element={<Dash />} />\n"
            '    <Route path="users" element={<Users />} />\n'
            "  </Route>\n"
            "</Route>\n</Routes>);\n"
        )
        obj = (
            'import { createBrowserRouter } from "react-router-dom";\n'
            f"{imports}export default createBrowserRouter([\n"
            '{ path: "/", element: <Layout />, children: [\n'
            "  { index: true, element: <Home /> },\n"
            '  { path: "login", element: <Login /> },\n'
            '  { path: "/admin", element: <AdminLayout />, children: [\n'
            "    { index: true, element: <Dash /> },\n"
            '    { path: "users", element: <Users /> },\n'
            "  ] },\n"
            "] }]);\n"
        )
        expected = {
            "/": "src/Home.tsx",
            "/login": "src/Login.tsx",
            "/admin": "src/Dash.tsx",
            "/admin/users": "src/Users.tsx",
        }

        found = {
            name: {
                r["path"]: r["file"]
                for r in report_for({**pages, "src/router.tsx": form})["routes"]
            }
            for name, form in (("jsx", jsx), ("object", obj))
        }

        assert found == {"jsx": expected, "object": expected}

    def test_vue_route_with_a_meta_object_before_its_component_is_found(self):
        report = report_for(
            {
                "src/router.ts": (
                    'import { createRouter } from "vue-router";\n'
                    'import Home from "./Home.vue";\n'
                    "export default createRouter({ routes: [\n"
                    '  { path: "/", meta: { auth: true }, component: Home },\n'
                    "] });\n"
                ),
                "src/Home.vue": "<template><p>Home</p></template>\n",
            },
        )

        routes = {r["path"]: r["file"] for r in report["routes"]}

        assert routes == {"/": "src/Home.vue"}

    def test_a_link_two_imports_away_still_belongs_to_the_screen(self):
        files = react_app(
            {
                "/a": (
                    "A",
                    'import Menu from "../Menu";\nexport default () => <Menu />;\n',
                ),
                "/b": ("B", "export default () => <p>B</p>;\n"),
            }
        )
        files["src/Menu.tsx"] = (
            'import Nav from "./Nav";\nexport default () => <Nav />;\n'
        )
        files["src/Nav.tsx"] = _link("/b")

        assert report_for(files)["flows"] == [{"from": "/a", "to": "/b"}]

    def test_next_intercepting_and_parallel_route_files_are_not_routes(self):
        files = fixture_files("next-app")
        for path in (
            "app/@modal/login/page.tsx",  # a parallel slot, not its own route
            "app/@sidebar/page.tsx",
            "app/feed/(.)photo/[id]/page.tsx",  # intercepting routes
            "app/feed/(..)photo/[id]/page.tsx",
            "app/(...)photo/[id]/page.tsx",
            "app/(shop)/cart/page.tsx",  # a route group is a real route
        ):
            files[path] = "export default () => <p>x</p>;\n"

        report = report_for(files)

        assert [r["path"] for r in report["routes"]] == [
            "/",
            "/cart",
            "/login",
            "/orders/[id]",
        ]

    @pytest.mark.parametrize(
        "manifest",
        [
            "[]",
            "null",
            '"next"',
            '{"dependencies": null}',
            '{"dependencies": ["next"], "devDependencies": null}',
            '{"devDependencies": "next"}',
            "{not json",
        ],
    )
    def test_a_package_json_that_is_not_a_manifest_means_not_next(self, manifest):
        files = fixture_files("next-app")
        files["package.json"] = manifest

        report = report_for(files)

        assert report["stack"] == []

    def test_a_package_json_without_a_dependencies_object_still_finds_next_in_dev(
        self,
    ):
        files = fixture_files("next-app")
        files["package.json"] = (
            '{"dependencies": null, "devDependencies": {"next": "15"}}'
        )

        assert report_for(files)["stack"] == ["next-app"]

    def test_a_screen_importing_the_router_does_not_inherit_every_views_links(self):
        report = report_for(
            {
                "src/router/index.ts": (
                    'import { createRouter } from "vue-router";\n'
                    'import Home from "@/views/Home.vue";\n'
                    'import Login from "@/views/Login.vue";\n'
                    'import Order from "@/views/Order.vue";\n'
                    "export default createRouter({ routes: [\n"
                    '  { path: "/", component: Home },\n'
                    '  { path: "/login", component: Login },\n'
                    '  { path: "/orders/:id", component: Order },\n'
                    "] });\n"
                ),
                "src/views/Home.vue": (
                    '<template><router-link to="/orders/1">o</router-link></template>\n'
                ),
                "src/views/Login.vue": (
                    '<script>import router from "@/router";\nrouter.go(0);</script>\n'
                    "<template><p>Login</p></template>\n"
                ),
                "src/views/Order.vue": "<template><p>Order</p></template>\n",
            }
        )

        assert report["flows"] == [{"from": "/", "to": "/orders/:id"}]
        assert report["clusters"] == [["/", "/orders/:id"], ["/login"]]

    def test_next_pages_in_a_project_that_is_not_next_are_not_routes(self):
        files = fixture_files("next-pages")
        del files["package.json"]

        report = report_for(files)

        assert report["stack"] == []
        assert report["routes"] == []
        assert report["unclassified"] == [
            "pages/_app.tsx",
            "pages/index.tsx",
            "pages/login.tsx",
        ]


def _fixture_with(name: str, overrides: dict[str, str | None]) -> dict[str, str]:
    """A framework fixture whose files are replaced (or, for None, removed)."""
    files = fixture_files(name)
    for path, text in overrides.items():
        if text is None:
            del files[path]
        else:
            files[path] = text
    return files


# Each case rewrites the fixture's /login screen to link to "/" through a
# programmatic call only, so the edge exists only if that call form is found.
CALL_FORM_CASES = [
    pytest.param(
        "next-app",
        {"app/login/page.tsx": 'export default () => { router.push("/"); };\n'},
        id="next-router-push",
    ),
    pytest.param(
        "vue-router",
        {
            "src/views/Login.vue": (
                '<script setup>router.push({ path: "/" });</script><template/>\n'
            )
        },
        id="vue-router-push-object",
    ),
    pytest.param(
        "vue-router",
        {"src/views/Login.vue": "<script>router.push('/');</script><template/>\n"},
        id="vue-router-push-string",
    ),
    pytest.param(
        "angular-routes",
        {
            "src/app/login.component.ts": (
                '@Component({ template: "" })\nexport class LoginComponent {\n'
                '  go() { this.router.navigate(["/"]); }\n}\n'
            ),
            "src/app/login.component.html": None,
        },
        id="angular-router-navigate-array",
    ),
    pytest.param(
        "angular-routes",
        {
            "src/app/login.component.ts": (
                '@Component({ template: "" })\nexport class LoginComponent {\n'
                '  go() { this.router.navigateByUrl("/"); }\n}\n'
            ),
            "src/app/login.component.html": None,
        },
        id="angular-router-navigate-by-url",
    ),
    pytest.param(
        "sveltekit",
        {"src/routes/login/+page.svelte": '<script>goto("/");</script>\n'},
        id="sveltekit-goto",
    ),
]


class TestCallForms:
    @pytest.mark.parametrize(("fixture", "overrides"), CALL_FORM_CASES)
    def test_a_programmatic_navigation_is_a_flow(self, fixture, overrides):
        report = report_for(_fixture_with(fixture, overrides))

        assert report["flows"] == [{"from": "/login", "to": "/"}]

    @pytest.mark.parametrize(
        ("fixture", "path", "text"),
        [
            pytest.param(
                "angular-routes",
                "src/app/login.component.ts",
                '@Component({ template: "" })\nexport class LoginComponent {\n'
                '  go(id) { this.router.navigate(["/orders", id]); }\n}\n',
                id="angular-navigate-array",
            ),
            pytest.param(
                "angular-routes",
                "src/app/login.component.html",
                "<a [routerLink]=\"['/orders', order.id]\">o</a>\n",
                id="angular-router-link-array",
            ),
            pytest.param(
                "react-router",
                "src/pages/Login.tsx",
                'export default () => navigate("/orders/" + id);\n',
                id="react-navigate-concatenation",
            ),
        ],
    )
    def test_a_link_with_a_dynamic_part_reaches_the_dynamic_route(
        self, fixture, path, text
    ):
        report = report_for({**fixture_files(fixture), path: text})

        edges = {(f["from"], f["to"]) for f in report["flows"]}
        assert ("/login", "/orders/:id") in edges


LINK_FORMS = [
    pytest.param("react-router", '<Link to="/a">x</Link>', ["/a"], id="react-link"),
    pytest.param(
        "react-router",
        "<NavLink className={c} to={`/b`}>x</NavLink>",
        ["/b"],
        id="react-navlink",
    ),
    pytest.param(
        "react-router",
        '<Navigate to="/c" replace />',
        ["/c"],
        id="react-navigate-element",
    ),
    pytest.param(
        "react-router",
        'go(); navigate("/d?x=1");',
        ["/d?x=1"],
        id="react-navigate-call",
    ),
    pytest.param("next-app", '<Link href="/a">x</Link>', ["/a"], id="next-link"),
    pytest.param(
        "next-app",
        'router.push("/b"); router.replace("/c");',
        ["/b", "/c"],
        id="next-router",
    ),
    pytest.param(
        "vue-router",
        '<router-link to="/a">x</router-link>',
        ["/a"],
        id="vue-router-link",
    ),
    pytest.param(
        "vue-router",
        "<RouterLink :to=\"'/b'\">x</RouterLink>",
        ["/b"],
        id="vue-bound-literal",
    ),
    pytest.param(
        "vue-router",
        "<router-link :to=\"{ path: '/c' }\">x</router-link>",
        ["/c"],
        id="vue-bound-object",
    ),
    pytest.param(
        "vue-router",
        "router.push('/d'); router.push({ path: '/e' });",
        ["/d", "/e"],
        id="vue-router-push",
    ),
    pytest.param(
        "angular-routes", '<a routerLink="/a">x</a>', ["/a"], id="angular-router-link"
    ),
    pytest.param(
        "angular-routes",
        "<a [routerLink]=\"['/b']\">x</a>",
        ["/b"],
        id="angular-link-array",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/c']);",
        ["/c"],
        id="angular-navigate-array",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigateByUrl('/d');",
        ["/d"],
        id="angular-navigate-by-url",
    ),
    pytest.param("sveltekit", '<a href="/a">x</a>', ["/a"], id="svelte-anchor"),
    pytest.param("sveltekit", "goto('/b');", ["/b"], id="svelte-goto"),
    pytest.param(
        "angular-routes",
        "<a [routerLink]=\"['/orders', order.id]\">x</a>",
        ["/orders/${}"],
        id="angular-link-array-with-a-param",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/orders', id, 'edit'], { replaceUrl: true });",
        ["/orders/${}/edit"],
        id="angular-navigate-array-with-a-param-and-a-literal",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/a'], { queryParams: { x: id } });",
        ["/a"],
        id="angular-navigate-extras-are-not-segments",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/', 'orders']);",
        ["/orders"],
        id="angular-navigate-array-starting-at-the-root",
    ),
    pytest.param(
        "angular-routes",
        "<a [routerLink]=\"['/', 'orders', order.id]\">x</a>",
        ["/orders/${}"],
        id="angular-link-array-starting-at-the-root",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/', id]);",
        ["/${}"],
        id="angular-navigate-array-root-then-a-param",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/']);",
        ["/"],
        id="angular-navigate-array-root-alone",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/a/', 'b']);",
        ["/a/b"],
        id="angular-navigate-array-trailing-slash-then-a-segment",
    ),
    pytest.param(
        "react-router",
        'navigate("/orders/" + id);',
        ["/orders/${}"],
        id="react-navigate-concatenation",
    ),
    pytest.param(
        "react-router",
        "navigate('/orders' + '/' + id + '/edit');",
        ["/orders/${}/edit"],
        id="react-navigate-chained-concatenation",
    ),
    pytest.param(
        "react-router",
        'navigate("/a", { replace: true });',
        ["/a"],
        id="react-navigate-options-are-not-segments",
    ),
]


class TestLinkForms:
    @pytest.mark.parametrize(("framework", "text", "expected"), LINK_FORMS)
    def test_each_framework_link_form_is_found(self, framework, text, expected):
        chosen = [fw for fw in detectors.FRAMEWORKS if fw.name == framework]

        assert detectors.extract_links(chosen, text) == expected

    def test_relative_external_and_protocol_relative_targets_are_ignored(self):
        text = '<a href="orders">a</a><a href="https://x.dev/y">b</a><a href="//cdn.dev/z">c</a>'

        assert detectors.extract_links(list(detectors.FRAMEWORKS), text) == []

    def test_another_frameworks_link_form_is_not_followed(self):
        react = [fw for fw in detectors.FRAMEWORKS if fw.name == "react-router"]

        assert detectors.extract_links(react, "router.push('/x');") == []


MATCH_ROUTES = ["/", "/orders/:id", "/orders/new", "/files/[name]"]


class TestMatchRoute:
    @pytest.mark.parametrize(
        ("target", "expected"),
        [
            ("/", "/"),
            ("/orders/42", "/orders/:id"),
            ("/orders/42?tab=items#top", "/orders/:id"),
            ("/orders/new", "/orders/new"),
            ("/orders/${id}", "/orders/:id"),
            ("/files/a.txt/", "/files/[name]"),
            ("/nowhere", None),
        ],
    )
    def test_target_resolves_to_the_most_specific_route(self, target, expected):
        assert inventory_module.match_route(target, MATCH_ROUTES) == expected

    @pytest.mark.parametrize(
        ("target", "expected"),
        [
            ("/docs/a", "/docs/[...slug]"),
            ("/docs/a/b/c", "/docs/[...slug]"),
            ("/docs", None),  # a required catch-all needs at least one segment
            ("/docs/new", "/docs/new"),  # static beats catch-all
            ("/blog", "/blog/[[...slug]]"),  # an optional catch-all takes none
            ("/blog/a/b", "/blog/[[...slug]]"),
            ("/shop/a", "/shop/[id]"),  # dynamic beats catch-all
            ("/shop/a/b", "/shop/[...rest]"),
        ],
    )
    def test_catch_all_segments_match_the_rest_of_the_path(self, target, expected):
        routes = [
            "/docs/[...slug]",
            "/docs/new",
            "/blog/[[...slug]]",
            "/shop/[id]",
            "/shop/[...rest]",
        ]

        assert inventory_module.match_route(target, routes) == expected


def _link(to: str) -> str:
    return (
        'import { Link } from "react-router-dom";\n'
        f'export default () => <Link to="{to}">go</Link>;\n'
    )


class TestClusters:
    def test_screens_linked_to_each_other_form_one_cluster(self):
        report = report_for(
            react_app(
                {
                    "/login": ("Login", _link("/")),
                    "/": ("Home", _link("/login")),
                    "/settings": ("Settings", "export default () => <p>S</p>;\n"),
                }
            ),
        )

        assert report["clusters"] == [["/", "/login"], ["/settings"]]
        assert report["counts"]["clusters"] == 2

    def test_a_one_way_link_still_joins_two_screens(self):
        report = report_for(
            react_app(
                {
                    "/a": ("A", _link("/b")),
                    "/b": ("B", "export default () => <p>B</p>;\n"),
                }
            ),
        )

        assert report["clusters"] == [["/a", "/b"]]

    def test_a_self_link_is_not_a_flow_and_joins_nothing(self):
        # Decision, documented in the module docstring: the plan tolerates a
        # self-link either way; the inventory does not report it.
        report = report_for(react_app({"/a": ("A", _link("/a"))}))

        assert report["flows"] == []
        assert report["clusters"] == [["/a"]]

    def test_a_shared_component_link_counts_for_every_screen_importing_it(self):
        page = 'import Nav from "../Nav";\nexport default () => <Nav />;\n'
        files = react_app(
            {
                "/a": ("A", page),
                "/b": ("B", page),
                "/c": ("C", "export default () => <p>C</p>;\n"),
            }
        )
        files["src/Nav.tsx"] = _link("/c")

        report = report_for(files)

        flows = sorted((f["from"], f["to"]) for f in report["flows"])
        assert flows == [("/a", "/c"), ("/b", "/c")]
        assert report["clusters"] == [["/a", "/b", "/c"]]
        assert report["components"] == [
            {"name": "Nav", "file": "src/Nav.tsx", "used_by": ["/a", "/b"]}
        ]


TYPES_TS = (
    "export interface Order { id: string }\nexport interface Coupon { code: string }\n"
)
PRICE_TAG = (
    'import type { Order } from "../types";\n'
    "export function PriceTag({ order }: { order: Order }) {\n"
    "  return <b>{order.id}</b>;\n"
    "}\n"
)
BUTTON = (
    "export interface ButtonProps { label: string }\n"
    "export function Button(p: ButtonProps) { return <button>{p.label}</button>; }\n"
)
CART = (
    'import { PriceTag } from "../components/PriceTag";\n'
    'import { Button } from "../components/Button";\n'
    "export default () => <><PriceTag /><Button /></>;\n"
)
CHECKOUT = (
    'import type { Order } from "../types";\n'
    "export default function Checkout(o: Order) { return <p>{o.id}</p>; }\n"
)


CART_WITH_FIXTURE = (
    'import orders from "../data/orders.json";\n'
    "export default () => <p>{orders.length}</p>;\n"
)


def entity_app() -> dict[str, str]:
    files = react_app({"/cart": ("Cart", CART), "/checkout": ("Checkout", CHECKOUT)})
    files.update(
        {
            "src/types.ts": TYPES_TS,
            "src/components/PriceTag.tsx": PRICE_TAG,
            "src/components/Button.tsx": BUTTON,
        }
    )
    return files


class TestEntities:
    def test_entity_used_directly_and_through_a_component(self):
        entities = {e["name"]: e for e in report_for(entity_app())["entities"]}

        assert entities["Order"]["used_by"] == ["/cart", "/checkout"]
        assert entities["Order"]["isolated"] is False
        assert entities["Order"]["kind"] == "type"

    def test_entity_used_by_no_screen_is_isolated(self):
        report = report_for(entity_app())

        coupon = next(e for e in report["entities"] if e["name"] == "Coupon")
        assert coupon["used_by"] == []
        assert coupon["isolated"] is True
        assert report["counts"]["isolated_entities"] == 1

    def test_type_used_only_inside_its_component_is_not_an_entity(self):
        names = [e["name"] for e in report_for(entity_app())["entities"]]

        assert sorted(names) == ["Coupon", "Order"]

    @pytest.mark.parametrize(
        ("body", "used_by"),
        [
            pytest.param(
                "const d: Draft = { id: '1' };\nexport default () => <p>{d.id}</p>;\n",
                ["/"],
                id="uses-it",
            ),
            pytest.param("export default () => <p>x</p>;\n", [], id="never-uses-it"),
        ],
    )
    def test_a_screen_that_declares_a_type_uses_it_only_if_it_names_it_again(
        self, body, used_by
    ):
        files = react_app(
            {"/": ("Home", "export interface Draft { id: string }\n" + body)}
        )

        entities = {e["name"]: e for e in report_for(files)["entities"]}

        assert entities["Draft"]["used_by"] == used_by

    def test_a_component_type_that_another_file_uses_is_an_entity(self):
        files = entity_app()
        files["src/pages/Checkout.tsx"] = (
            'import type { ButtonProps } from "../components/Button";\n'
            "export default (p: ButtonProps) => <p>{p.label}</p>;\n"
        )

        entities = {e["name"]: e for e in report_for(files)["entities"]}

        assert entities["ButtonProps"]["used_by"] == ["/cart", "/checkout"]

    def test_only_types_the_prototype_added_are_entities(self):
        old = "export interface Old { id: string }\n"
        files = entity_app()
        files["src/types.ts"] = old + TYPES_TS

        report = report_for(files, base_files={"src/types.ts": old})

        assert sorted(e["name"] for e in report["entities"]) == ["Coupon", "Order"]

    def test_a_story_or_test_using_a_component_type_does_not_make_it_an_entity(self):
        files = entity_app()
        for name in ("Button.stories.tsx", "Button.test.tsx", "Button.spec.tsx"):
            files[f"src/components/{name}"] = (
                'import type { ButtonProps } from "./Button";\n'
                "export const props: ButtonProps = { label: 'x' };\n"
            )

        report = report_for(files)

        assert sorted(e["name"] for e in report["entities"]) == ["Coupon", "Order"]

    def test_a_type_declared_in_a_story_is_not_an_entity(self):
        files = entity_app()
        files["src/components/Button.stories.tsx"] = (
            "export interface Args { label: string }\n"
        )

        report = report_for(files)

        assert "Args" not in [e["name"] for e in report["entities"]]

    def test_a_type_reexported_through_a_barrel_is_still_used_by_its_screens(self):
        files = react_app({"/checkout": ("Checkout", CHECKOUT)})
        files["src/types/order.ts"] = "export interface Order { id: string }\n"
        files["src/types/index.ts"] = 'export * from "./order";\n'

        entities = {e["name"]: e for e in report_for(files)["entities"]}

        assert entities["Order"]["used_by"] == ["/checkout"]
        assert entities["Order"]["isolated"] is False

    @pytest.mark.parametrize(
        "config",
        [
            ".vscode/settings.json",
            ".eslintrc.json",
            ".prettierrc.json",
            "vercel.json",
            "nx.json",
            "project.json",
            "turbo.json",
            "apps/web/.angular/cache.json",
            "src/app/tsconfig.app.json",
            "vite.config.json",
            "node_modules/pkg/data.json",
            "package-lock.json",
            "jsconfig.json",
            "angular.json",
            "components.json",
            "lerna.json",
            "firebase.json",
            "renovate.json",
            "biome.json",
            "deno.json",
            "composer.json",
            "ngsw-config.json",
            "wrangler.json",
            "workspace.json",
            "manifest.json",
            "eslint-config.json",
        ],
    )
    def test_tooling_json_is_not_a_fixture(self, config):
        files = react_app({"/cart": ("Cart", CART_WITH_FIXTURE)})
        files["src/data/orders.json"] = "[]\n"
        files[config] = "{}\n"

        report = report_for(files)

        assert [e["name"] for e in report["entities"]] == ["orders"]
        assert config in report["unclassified"]

    def test_a_modified_json_fixture_is_not_an_entity(self):
        files = react_app({"/cart": ("Cart", CART_WITH_FIXTURE)})
        files["src/data/orders.json"] = "[1]\n"
        files["src/data/fresh.json"] = "[]\n"

        report = report_for(files, base_files={"src/data/orders.json": "[]\n"})

        assert [e["name"] for e in report["entities"]] == ["fresh"]

    def test_a_changed_type_declaration_is_not_a_new_entity(self):
        files = entity_app()
        files["src/types.ts"] = (
            "export interface Order extends Base { id: string }\n"
            "export interface Coupon { code: string }\n"
        )
        base_files = {"src/types.ts": "export interface Order { id: string }\n"}

        report = report_for(files, base_files=base_files)

        assert [e["name"] for e in report["entities"]] == ["Coupon"]

    def test_json_fixture_is_an_entity_used_by_the_screens_that_import_it(self):
        files = react_app({"/cart": ("Cart", CART_WITH_FIXTURE)})
        files["src/data/orders.json"] = "[]\n"
        files["src/data/unused.json"] = "[]\n"
        files["package.json"] = "{}\n"

        report = report_for(files)

        fixtures = {e["name"]: e for e in report["entities"]}
        assert fixtures["orders"]["kind"] == "fixture"
        assert fixtures["orders"]["used_by"] == ["/cart"]
        assert fixtures["unused"]["isolated"] is True
        assert "package" not in fixtures
        assert report["unclassified"] == ["package.json"]


class TestScopeCheck:
    @pytest.mark.parametrize(
        ("over_by", "over"),
        [
            pytest.param({}, False, id="at-every-limit"),
            pytest.param({"routes": 1}, True, id="routes"),
            pytest.param({"clusters": 1}, True, id="clusters"),
            pytest.param({"isolated_entities": 1}, True, id="isolated-entities"),
        ],
    )
    def test_over_scope_only_when_a_count_is_strictly_greater(self, over_by, over):
        counts = {key: limit + over_by.get(key, 0) for key, limit in THRESHOLDS.items()}

        check = inventory_module.scope_check(
            {"stack": ["react-router"], "counts": counts}
        )

        assert check["over_scope"] is over

    def test_reasons_name_every_count_over_its_limit_in_order(self):
        counts = {key: limit + 1 for key, limit in THRESHOLDS.items()}

        check = inventory_module.scope_check(
            {"stack": ["react-router"], "counts": counts}
        )

        assert check["reasons"] == ["clusters", "isolated_entities", "routes"]

    def test_unrecognised_stack_is_unavailable_and_never_over_scope(self):
        counts = {key: limit + 1 for key, limit in THRESHOLDS.items()}

        check = inventory_module.scope_check({"stack": [], "counts": counts})

        assert (check["available"], check["over_scope"], check["reasons"]) == (
            False,
            False,
            [],
        )

    @pytest.mark.parametrize("key", sorted(THRESHOLDS))
    def test_one_count_past_its_limit_is_the_only_reason(self, key):
        counts = {**THRESHOLDS, key: THRESHOLDS[key] + 1}

        check = inventory_module.scope_check({"stack": ["x"], "counts": counts})

        assert (check["over_scope"], check["reasons"]) == (True, [key])
        assert check["thresholds"] == THRESHOLDS

    def test_cli_scope_flag_prints_only_stack_counts_and_scope(self, tmp_path):
        n = THRESHOLDS["routes"] + 1
        pages = {
            f"/p{i}": (f"P{i}", "export default () => <p>x</p>;\n") for i in range(n)
        }
        repo = make_repo(tmp_path, react_app(pages))

        out = inventory(repo, "--scope")

        assert sorted(out) == ["counts", "scope", "stack"]
        assert out["counts"]["routes"] == n
        assert out["scope"]["over_scope"] is True
        assert out["scope"]["reasons"] == ["clusters", "routes"]  # 4 unlinked pages


# -- hostile input (adversarial run) --------------------------------------------


def _home_app() -> dict[str, str]:
    return react_app(
        {
            "/": ("Home", "export default () => <p>home</p>;\n"),
            "/login": ("Login", _link("/")),
        }
    )


class TestRunFromASubdirectory:
    def test_an_app_folder_reports_what_the_repository_root_reports(self, tmp_path):
        files = {f"web/{path}": text for path, text in _home_app().items()}
        files["web/src/types.ts"] = "export interface Order { id: string }\n"
        repo = make_repo(tmp_path, files)

        from_root = inventory(repo)
        from_app = inventory(repo / "web")
        git(repo, "config", "diff.relative", "true")
        from_app_relative = inventory(repo / "web")

        assert from_app == from_root
        assert from_app_relative == from_root
        assert [r["path"] for r in from_root["routes"]] == ["/", "/login"]
        assert [e["name"] for e in from_root["entities"]] == ["Order"]


class TestFileNamesAreLiteralPaths:
    def test_a_bracket_folder_does_not_take_a_sibling_files_types(self, tmp_path):
        files = _home_app()
        files["app/i/types.ts"] = "export interface Old {}\nexport interface Ghost {}\n"
        # [id] already declares Ghost, so a diff that leaked i's lines would
        # report Ghost as new in [id].
        files["app/[id]/types.ts"] = (
            "export interface Ghost {}\nexport interface Real {}\n"
        )
        repo = make_repo(
            tmp_path,
            files,
            base_files={
                "app/i/types.ts": "export interface Old {}\n",
                "app/[id]/types.ts": "export interface Ghost {}\n",
            },
        )

        entities = {(e["name"], e["file"]) for e in inventory(repo)["entities"]}

        assert entities == {("Ghost", "app/i/types.ts"), ("Real", "app/[id]/types.ts")}

    @pytest.mark.parametrize("name", [":!x.ts", ":(bad)x.ts", "lib/*.ts"])
    def test_a_name_git_would_read_as_pathspec_magic_is_one_file(self, tmp_path, name):
        files = _home_app()
        # The file already declares Other, so a diff that leaked lib/other.ts's
        # lines would report Other as new here too.
        files[name] = "export interface Other {}\nexport interface Mine {}\n"
        files["lib/other.ts"] = "export interface Other {}\n"
        repo = make_repo(
            tmp_path, files, base_files={name: "export interface Other {}\n"}
        )

        entities = {(e["name"], e["file"]) for e in inventory(repo)["entities"]}

        assert entities == {("Mine", name), ("Other", "lib/other.ts")}

    def test_a_non_ascii_file_name_is_reported_as_written(self, tmp_path):
        files = _home_app()
        files["lib/ü.ts"] = "export interface Mine {}\n"
        files["docs/ä.txt"] = "x\n"
        repo = make_repo(tmp_path, files)

        report = inventory(repo)

        assert {(e["name"], e["file"]) for e in report["entities"]} == {
            ("Mine", "lib/ü.ts")
        }
        assert report["unclassified"] == ["docs/ä.txt"]


class TestDiffRenderingSettings:
    @pytest.mark.parametrize(
        ("config", "attributes"),
        [
            pytest.param(("diff.external", "false"), None, id="external-diff"),
            pytest.param(None, "*.ts -diff\n", id="no-diff-attribute"),
            pytest.param(None, "*.ts binary\n", id="binary-attribute"),
            pytest.param(("color.ui", "always"), None, id="color-always"),
            pytest.param(
                ("diff.upper.textconv", "tr a-z A-Z"),
                "*.ts diff=upper\n",
                id="textconv",
            ),
        ],
    )
    def test_the_users_diff_settings_do_not_change_the_report(
        self, tmp_path, config, attributes
    ):
        files = _home_app()
        files["src/types.ts"] = "export interface Order { id: string }\n"
        if attributes:
            files[".gitattributes"] = attributes
        repo = make_repo(tmp_path, files)
        if config:
            git(repo, "config", *config)

        report = inventory(repo)

        assert [e["name"] for e in report["entities"]] == ["Order"]
        assert report["loc_added"] > 0


def _bounded(code: str, seconds: float = 30) -> str:
    """Run `code` with the scripts importable; fail instead of hanging past `seconds`."""
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=seconds,
        check=False,
        env={
            "PYTHONPATH": os.pathsep.join([str(_SCRIPTS), str(_SCRIPTS / "lib")]),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": os.environ.get("PATH", ""),
        },
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _bounded_report(setup: str, show: str, seconds: float = 30) -> str:
    """`show` printed for the report of the `files` that `setup` defines, built
    through `report_for` in a child process that fails past `seconds`."""
    tests = Path(__file__).resolve().parent
    return _bounded(
        f"import sys\nsys.path[:0] = [{str(tests.parent)!r}, {str(tests)!r}]\n"
        "from test_web_prototype_inventory import report_for\n"
        f"{setup}\nreport = report_for(files)\nprint({show})\n",
        seconds,
    )


class TestPathologicalInput:
    def test_a_deeply_nested_package_json_is_not_a_next_app(self):
        files = fixture_files("sveltekit")
        files["package.json"] = "[" * 100_000

        report = report_for(files)

        assert report["stack"] == ["sveltekit"]

    def test_a_very_long_route_matches_without_recursion(self):
        route = "/" + "/".join(f"s{i}" for i in range(1500))

        assert inventory_module.match_route(route, [route]) == route

    def test_many_catch_alls_match_in_bounded_time(self):
        out = _bounded(
            "import web_prototype_inventory as m\n"
            "route = '/' + '/'.join(f'[...p{i}]' for i in range(12))\n"
            "print(m.match_route('/' + '/'.join(['x'] * 40), [route]) == route)\n"
        )

        assert out == "True"

    def test_many_unclosed_link_tags_are_read_in_bounded_time(self):
        out = _bounded(
            "import web_prototype_detectors as d\n"
            "text = '<Link to=\"/a\"\\n' * 40_000\n"
            "rr = [f for f in d.FRAMEWORKS if f.name == 'react-router']\n"
            "print(d.extract_links(rr, text))\n"
        )

        assert out == "['/a']"

    def test_a_tag_that_never_closes_is_read_in_bounded_time(self):
        out = _bounded(
            "import web_prototype_detectors as d\n"
            "text = '<Link to={\\n' * 40_000\n"
            "rr = [f for f in d.FRAMEWORKS if f.name == 'react-router']\n"
            "print(d.extract_links(rr, text))\n"
        )

        assert out == "[]"

    def test_a_route_tag_that_never_closes_is_read_in_bounded_time(self):
        out = _bounded_report(
            "files = {'src/App.tsx': 'react-router <Route path={\\n' * 35_000}\n",
            "report['routes']",
        )

        assert out == "[]"

    def test_many_exported_types_in_one_file_are_matched_in_bounded_time(self):
        out = _bounded_report(
            "n = 35_000\n"
            "files = {\n"
            "    'src/types.ts': ''.join(f'export interface T{i} {{}}\\n' for i in range(n)),\n"
            "    'src/Home.tsx': 'import type * as t from \"./types\";\\n'\n"
            "    + ''.join(f'let a{i}: T{i};\\n' for i in range(n)),\n"
            "    'src/App.tsx': 'import { Route, Routes } from \"react-router-dom\";\\n'\n"
            "    'import Home from \"./Home\";\\n'\n"
            "    'export default () => <Routes><Route path=\"/\" element={<Home />} /></Routes>;\\n',\n"
            "}\n",
            "sum(e['used_by'] == ['/'] for e in report['entities'])",
        )

        assert out == "35000"

    @pytest.mark.parametrize(
        "setup",
        [
            pytest.param("app = APP + '<!--' * 240_000", id="unclosed-html-comments"),
            pytest.param(
                "app = APP.replace('</Routes>',"
                " '<Route path=\"/x\" element={<X' + ' ' * 900_000 + '} /></Routes>')",
                id="jsx-tag-with-no-end",
            ),
            pytest.param(
                "app = APP + '{' * 300_000 + \"{path:''}\" * 70_000",
                id="routes-under-deep-braces",
            ),
            pytest.param(
                "files['src/pages/Home.tsx'] = 'import {' * 120_000",
                id="unclosed-imports",
            ),
            pytest.param(
                "files['src/pages/index.ts'] += 'export{' * 140_000",
                id="unclosed-reexports",
            ),
            pytest.param(
                "files['src/router.ts'] = (\n"
                "    'import { createRouter } from \"vue-router\";\\n' + \"path:''\" * 120_000\n"
                ")",
                id="paths-with-no-component",
            ),
        ],
    )
    def test_a_megabyte_of_hostile_input_is_read_in_bounded_time(self, setup):
        out = _bounded_report(
            "APP = (\n"
            "    'import { Route, Routes } from \"react-router-dom\";\\n'\n"
            "    'import { Home } from \"./pages\";\\n'\n"
            "    'export default () => <Routes><Route path=\"/\" element={<Home />} /></Routes>;\\n'\n"
            ")\n"
            "app = APP\n"
            "files = {\n"
            "    'src/pages/index.ts': 'export { Home } from \"./Home\";\\n',\n"
            "    'src/pages/Home.tsx': 'export function Home() { return null; }\\n',\n"
            "}\n"
            f"{setup}\n"
            "files['src/App.tsx'] = app\n",
            "report['stack']",
        )

        assert out == "['react-router']"

    def test_many_routes_in_one_file_resolve_their_screens_in_bounded_time(self):
        out = _bounded_report(
            "n = 20_000\n"
            "routes = ''.join(f'<Route path=\"/a{i}\" element={{<Home />}} />' for i in range(n))\n"
            "files = {\n"
            "    'src/App.tsx': 'import { Route, Routes } from \"react-router-dom\";\\n'\n"
            "    'import { Home } from \"./pages\";\\n'\n"
            "    f'export default () => <Routes>{routes}</Routes>;\\n',\n"
            "    'src/pages/index.ts': 'export { Home } from \"./Home\";\\n',\n"
            "    'src/pages/Home.tsx': 'export function Home() { return null; }\\n',\n"
            "}\n",
            "{s['file'] for s in report['screens']}, len(report['screens'])",
        )

        assert out == "{'src/pages/Home.tsx'} 20000"

    def test_many_screens_linking_to_one_route_match_it_in_bounded_time(self):
        out = _bounded_report(
            "n = 12_000\n"
            'files = {\'package.json\': \'{"dependencies": {"next": "14"}}\'}\n'
            "files.update({\n"
            "    f'pages/p{i}.tsx': 'import Link from \"next/link\";\\n'\n"
            "    'export default () => <Link href=\"/p0\">home</Link>;\\n'\n"
            "    for i in range(n)\n"
            "})\n",
            "len(report['flows'])",
        )

        assert out == "11999"

    def test_many_type_files_used_by_one_screen_are_matched_in_bounded_time(self):
        out = _bounded_report(
            "n = 8_000\n"
            "files = {f'src/types/t{i}.ts': f'export interface T{i} {{}}\\n' for i in range(n)}\n"
            "files['src/Home.tsx'] = ''.join(\n"
            "    f'import type {{ T{i} }} from \"./types/t{i}\";\\nlet a{i}: T{i};\\n' for i in range(n)\n"
            ")\n"
            "files['src/App.tsx'] = (\n"
            "    'import { Route, Routes } from \"react-router-dom\";\\n'\n"
            "    'import Home from \"./Home\";\\n'\n"
            "    'export default () => <Routes><Route path=\"/\" element={<Home />} /></Routes>;\\n'\n"
            ")\n",
            "sum(e['used_by'] == ['/'] for e in report['entities'])",
        )

        assert out == "8000"


class TestCommentedOutCode:
    def test_a_commented_jsx_route_is_no_route(self):
        files = _home_app()
        app = files["src/App.tsx"]
        files["src/App.tsx"] = app.replace(
            "</Routes>", '{/* <Route path="/old" element={<Home />} /> */}</Routes>'
        )
        assert files["src/App.tsx"] != app

        assert [r["path"] for r in report_for(files)["routes"]] == ["/", "/login"]

    def test_a_line_commented_jsx_route_is_no_route(self):
        files = _home_app()
        app = files["src/App.tsx"]
        files["src/App.tsx"] = app.replace(
            "</Routes>", '\n// <Route path="/old" element={<Home />} />\n</Routes>'
        )
        assert files["src/App.tsx"] != app

        assert [r["path"] for r in report_for(files)["routes"]] == ["/", "/login"]

    def test_an_html_comment_in_a_svelte_page_is_no_edge(self):
        files = fixture_files("sveltekit")
        files["src/routes/login/+page.svelte"] = (
            '<!-- <a href="/">Home</a> -->\n<p>x</p>\n'
        )

        assert report_for(files)["flows"] == []

    def test_a_commented_vue_route_is_no_route(self):
        files = fixture_files("vue-router")
        router = files["src/router.ts"]
        files["src/router.ts"] = router.replace(
            "  ],", '    // { path: "/old", component: Home },\n  ],'
        )
        assert files["src/router.ts"] != router

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/", "/login", "/orders/:id"]

    @pytest.mark.parametrize(
        "login",
        [
            '// <Link to="/">old</Link>\nexport default () => <p>x</p>;\n',
            '/* <a href="/">old</a> */\nexport default () => <p>x</p>;\n',
        ],
    )
    def test_a_commented_link_is_no_edge(self, login):
        files = _home_app()
        files["src/pages/Login.tsx"] = (
            'import { Link } from "react-router-dom";\n' + login
        )

        assert report_for(files)["flows"] == []

    def test_an_html_comment_in_a_vue_template_is_no_edge(self):
        files = fixture_files("vue-router")
        files["src/views/Login.vue"] = (
            '<template><!-- <router-link to="/">Home</router-link> --></template>\n'
        )

        assert report_for(files)["flows"] == []


class TestEmptyBase:
    def test_an_empty_base_is_an_error_not_the_default_branch(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})

        result = run_inventory(repo, "--base", "")

        assert result.returncode == 2
        assert result.stdout == ""
        assert "invalid base ref" in result.stderr


class TestHtmlCommentMarkersInStrings:
    def test_code_between_two_strings_holding_the_markers_is_kept(self):
        text = (
            'const open = "<!--";\n'
            'export const Home = () => <Link to="/orders" />;\n'
            'const close = "-->";\n'
        )

        assert detectors.strip_comments(text) == text

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                'const r = /^<!--/;\nexport const x = <Link to="/a" />;\n', id="regex"
            ),
            pytest.param("if (a<!--b) go();\nexport const x = 1;\n", id="comparison"),
        ],
    )
    def test_an_unclosed_marker_is_code_not_a_comment(self, text):
        assert detectors.strip_comments(text) == text

    def test_a_line_comment_ends_at_a_lone_cr(self):
        assert detectors.strip_comments("a // c\rb\r").endswith("\rb\r")

    def test_a_quote_that_does_not_close_ends_at_a_lone_cr(self):
        text = "x = 'don\r/* c */ y"

        assert detectors.strip_comments(text) == "x = 'don\r  y"

    def test_a_real_html_comment_is_still_blanked(self):
        text = '<!-- <a href="/old">x</a>\n -->\n<a href="/new">y</a>\n'

        assert detectors.strip_comments(text) == '\n\n<a href="/new">y</a>\n'


class TestCommentsInTypesAndStrings:
    @pytest.mark.parametrize(
        "commented",
        [
            "/*\nexport interface Draft { id: string }\n*/\n",
            "// export interface Draft { id: string }\n",
        ],
        ids=["block", "line"],
    )
    def test_a_type_declared_inside_a_comment_is_no_entity(self, commented):
        files = _home_app()
        files["src/types.ts"] = "export interface Order { id: string }\n" + commented

        assert [e["name"] for e in report_for(files)["entities"]] == ["Order"]

    def test_a_link_inside_a_string_is_kept(self):
        files = _home_app()
        files["src/pages/Login.tsx"] = (
            'import { Link } from "react-router-dom";\n'
            'const note = "glob /*";\n'
            'export default () => <Link to="/">home</Link>;\n'
        )

        assert report_for(files)["flows"] == [{"from": "/login", "to": "/"}]


class TestGitDiffShape:
    def test_commits_on_the_base_after_branching_are_not_the_prototypes(self, tmp_path):
        repo = make_repo(tmp_path, {"proto.txt": "x\n"})
        git(repo, "switch", "-q", "main")
        _write(repo, {"later-on-main.txt": "y\n"})
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "main moves on")
        git(repo, "switch", "-q", "proto/x")

        report = inventory(repo)

        assert (report["files_changed"], report["unclassified"]) == (1, ["proto.txt"])

    def test_a_renamed_file_counts_as_a_delete_and_an_add(self, tmp_path):
        repo = make_repo(tmp_path, {}, base_files={"old.txt": "a\nb\n"})
        git(repo, "mv", "old.txt", "new.txt")
        git(repo, "commit", "-q", "-m", "rename")

        report = inventory(repo)

        assert report["files_changed"] == 2
        assert (report["loc_added"], report["loc_deleted"]) == (2, 2)
        assert report["unclassified"] == ["new.txt", "old.txt"]


class TestCountsMatchTheLists:
    def test_every_count_is_the_length_of_its_list(self):
        files = entity_app()
        files["src/components/ToCheckout.tsx"] = _link("/checkout")
        files["src/pages/Cart.tsx"] = (
            'import ToCheckout from "../components/ToCheckout";\n'
            + files["src/pages/Cart.tsx"]
        )

        report = report_for(files)

        assert report["counts"] == {
            "routes": 2,
            "screens": 2,
            "flows": 1,
            "components": 3,
            "entities": 2,
            "isolated_entities": 1,
            "clusters": 1,
        }

    def test_each_route_names_the_file_that_declares_it(self):
        report = report_for(entity_app())

        assert {r["defined_in"] for r in report["routes"]} == {"src/App.tsx"}


def _routes_app(routes_jsx: str, pages: tuple[str, ...]) -> dict[str, str]:
    imports = "".join(f'import {p} from "./pages/{p}";\n' for p in pages)
    files = {
        "src/App.tsx": (
            'import { Navigate, Route, Routes } from "react-router-dom";\n'
            'import { Suspense } from "react";\n'
            'import RequireAuth from "./RequireAuth";\n'
            f"{imports}export default () => <Routes>{routes_jsx}</Routes>;\n"
        ),
        "src/RequireAuth.tsx": "export default ({ children }) => children;\n",
    }
    for page in pages:
        files[f"src/pages/{page}.tsx"] = "export default () => <p>x</p>;\n"
    return files


class TestWhatARouteRenders:
    def test_a_redirect_route_is_no_route(self):
        files = _routes_app(
            '<Route path="/" element={<Home />} />'
            '<Route path="*" element={<Navigate to="/" replace />} />',
            ("Home",),
        )

        assert [r["path"] for r in report_for(files)["routes"]] == ["/"]

    def test_an_object_redirect_route_is_no_route(self):
        files = _routes_app("", ("Home",))
        files["src/routes.tsx"] = (
            'import { Navigate } from "react-router-dom";\n'
            'import Home from "./pages/Home";\n'
            "export const routes = [\n"
            '  { path: "/", element: <Home /> },\n'
            '  { path: "*", element: <Navigate to="/" /> },\n'
            "];\n"
        )

        assert [r["path"] for r in report_for(files)["routes"]] == ["/"]

    @pytest.mark.parametrize(
        "element",
        [
            "<RequireAuth><Orders /></RequireAuth>",
            "<Suspense fallback={<Home />}><Orders /></Suspense>",
        ],
    )
    def test_the_screen_is_the_wrapped_element_not_the_wrapper(self, element):
        files = _routes_app(
            f'<Route path="/orders" element={{{element}}} />', ("Home", "Orders")
        )

        screens = report_for(files)["screens"]

        assert screens == [{"route": "/orders", "file": "src/pages/Orders.tsx"}]

    def test_the_screen_is_the_wrapped_element_in_an_object_route(self):
        files = _routes_app("", ("Orders",))
        files["src/routes.tsx"] = (
            'import { Route } from "react-router-dom";\n'
            'import RequireAuth from "./RequireAuth";\n'
            'import Orders from "./pages/Orders";\n'
            "export const routes = [\n"
            '  { path: "/orders", element: <RequireAuth><Orders /></RequireAuth> },\n'
            "];\n"
        )

        screens = report_for(files)["screens"]

        assert screens == [{"route": "/orders", "file": "src/pages/Orders.tsx"}]

    def test_a_screen_imported_through_a_barrel_is_its_own_file(self):
        files = {
            "src/App.tsx": (
                'import { Route, Routes } from "react-router-dom";\n'
                'import { Home, Orders } from "./pages";\n'
                'export default () => <Routes><Route path="/" element={<Home />} />'
                '<Route path="/orders" element={<Orders />} /></Routes>;\n'
            ),
            "src/pages/index.ts": (
                'export { Home } from "./Home";\nexport * from "./Orders";\n'
            ),
            "src/pages/Home.tsx": "export function Home() { return <p>h</p>; }\n",
            "src/pages/Orders.tsx": (
                'import { Link } from "react-router-dom";\n'
                'export const Orders = () => <Link to="/">home</Link>;\n'
            ),
        }

        report = report_for(files)

        assert report["screens"] == [
            {"route": "/", "file": "src/pages/Home.tsx"},
            {"route": "/orders", "file": "src/pages/Orders.tsx"},
        ]
        assert report["flows"] == [{"from": "/orders", "to": "/"}]

    def test_a_barrel_cycle_ends_at_the_last_file_it_reached(self):
        files = {
            "src/App.tsx": (
                'import { Route, Routes } from "react-router-dom";\n'
                'import { Orders } from "./pages";\n'
                "export default () => <Routes>"
                '<Route path="/orders" element={<Orders />} /></Routes>;\n'
            ),
            "src/pages/index.ts": 'export { Orders } from "./more";\n',
            "src/pages/more.ts": 'export { Orders } from "./index";\n',
        }

        report = report_for(files)

        assert report["screens"] == [{"route": "/orders", "file": "src/pages/more.ts"}]


class TestTwoFrameworksInOnePrototype:
    def test_routes_merge_and_the_first_framework_wins_a_shared_path(self):
        # Both routers serve / and /login; only the pages router serves /about.
        files = {**fixture_files("next-app"), **fixture_files("next-pages")}
        files["pages/about.tsx"] = "export default () => null;\n"

        report = report_for(files)

        assert report["stack"] == ["next-app", "next-pages"]
        assert [(r["path"], r["file"]) for r in report["routes"]] == [
            ("/", "app/page.tsx"),
            ("/about", "pages/about.tsx"),
            ("/login", "app/login/page.tsx"),
            ("/orders/[id]", "app/orders/[id]/page.tsx"),
        ]


class TestApostropheInMarkup:
    def test_an_apostrophe_in_jsx_text_does_not_hide_later_routes(self):
        files = _routes_app(
            "<p>Don't miss</p>"
            "\n<Route path='/' element={<Home />} />"
            "\n<Route path='/orders' element={<Orders />} />"
            "\n<Route path='/*' element={<Orders />} />",
            ("Home", "Orders"),
        )

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/", "/*", "/orders"]


class TestApostropheInsideARouteElement:
    def test_jsx_text_in_an_element_does_not_hide_later_routes(self):
        files = _routes_app(
            '<Route path="/about" element={<p>We\'re hiring</p>} />'
            '<Route path="/" element={<Home />} />'
            '<Route path="/orders" element={<Orders />} />',
            ("Home", "Orders"),
        )

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/", "/orders"]

    def test_jsx_text_in_an_object_route_does_not_nest_the_next_route(self):
        files = _routes_app("", ("Home", "Orders"))
        files["src/routes.tsx"] = (
            'import { Navigate } from "react-router-dom";\n'
            'import Home from "./pages/Home";\n'
            'import Orders from "./pages/Orders";\n'
            "export const routes = [\n"
            "  { path: '/', element: <Home title={<p>We're hiring</p>} /> },\n"
            "  { path: 'orders', element: <Orders /> },\n"
            "];\n"
        )

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/", "/orders"]


class TestLazyRoutes:
    @pytest.mark.parametrize(
        "route",
        [
            "{ path: '/orders', lazy: () => import('./pages/Orders') }",
            "<Route path=\"/orders\" lazy={() => import('./pages/Orders')} />",
        ],
        ids=["object", "jsx"],
    )
    def test_a_lazy_route_is_a_route_with_its_module_as_screen(self, route):
        files = {
            "src/App.tsx": (
                'import { Route, createBrowserRouter } from "react-router-dom";\n'
                f"export const r = [{route}];\n"
            ),
            "src/pages/Orders.tsx": "export default () => <p>x</p>;\n",
        }

        screens = report_for(files)["screens"]

        assert screens == [{"route": "/orders", "file": "src/pages/Orders.tsx"}]


class TestSvelteKitOptionalParameter:
    @pytest.mark.parametrize(
        ("target", "expected"),
        [
            ("/about", "/[[lang]]/about"),
            ("/en/about", "/[[lang]]/about"),
            ("/en/fr/about", None),
        ],
    )
    def test_an_optional_parameter_takes_zero_or_one_segment(self, target, expected):
        assert inventory_module.match_route(target, ["/[[lang]]/about"]) == expected


class TestRegexLiterals:
    def test_an_escaped_slash_in_a_regex_starts_no_comment(self):
        files = _home_app()
        files["src/pages/Login.tsx"] = (
            'import { useNavigate } from "react-router-dom";\n'
            "export default () => { if (/^\\/\\//.test(u)) navigate('/'); };\n"
        )

        assert report_for(files)["flows"] == [{"from": "/login", "to": "/"}]


class TestTestFolders:
    @pytest.mark.parametrize(
        "path",
        [
            "tests/fixtures/orders.json",
            "cypress/fixtures/example.json",
            "src/__mocks__/orders.json",
            "src/__tests__/fixtures/cart.json",
        ],
    )
    def test_json_under_a_test_folder_is_no_fixture(self, path):
        files = _home_app()
        files[path] = "[]\n"
        files["src/data/menu.json"] = "[]\n"

        names = [e["name"] for e in report_for(files)["entities"]]

        assert names == ["menu"]


class TestQuoteThatDoesNotCloseOnItsLine:
    def test_a_quote_in_markup_text_does_not_turn_a_later_path_into_a_comment(self):
        files = _routes_app(
            "<p>'Hi</p>"
            "\n<Route path='/' element={<Home />} />"
            "\n<Route path='/*' element={<Orders />} />",
            ("Home", "Orders"),
        )

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/", "/*"]

    def test_a_quote_in_an_element_ends_at_its_line(self):
        files = _routes_app(
            '<Route path="/about" element={<p>\'Hi</p>'
            "\n} />"
            '\n<Route path="/" element={<Home />} />',
            ("Home",),
        )

        paths = [r["path"] for r in report_for(files)["routes"]]

        assert paths == ["/"]


class TestFrameworkSpecialFiles:
    @pytest.mark.parametrize(
        ("name", "overrides"),
        [
            ("next-pages", {"pages/_document.tsx": "export default () => null;\n"}),
            ("sveltekit", {"src/routes/+layout.svelte": "<nav /><slot />\n"}),
            ("sveltekit", {"src/routes/+error.svelte": "<p>oops</p>\n"}),
        ],
        ids=["next-document", "sveltekit-layout", "sveltekit-error"],
    )
    def test_a_special_file_is_no_component(self, name, overrides):
        report = report_for(_fixture_with(name, overrides))

        assert report["components"] == []
        assert set(overrides) <= set(report["unclassified"])


class TestIndexSegments:
    """Only Next's pages router treats a file named index as its folder's
    route; elsewhere a folder named index is the route /index."""

    @pytest.mark.parametrize(
        ("fixture", "path", "routes"),
        [
            (
                "next-app",
                "app/index/page.tsx",
                ["/", "/index", "/login", "/orders/[id]"],
            ),
            (
                "next-app",
                "app/blog/index/page.tsx",
                ["/", "/blog/index", "/login", "/orders/[id]"],
            ),
            (
                "sveltekit",
                "src/routes/index/+page.svelte",
                ["/", "/index", "/login", "/orders/[id]"],
            ),
            ("next-pages", "pages/blog/index.tsx", ["/", "/blog", "/login"]),
            ("next-pages", "pages/index/index.tsx", ["/", "/index", "/login"]),
        ],
    )
    def test_index_maps_to_the_route_its_router_gives(self, fixture, path, routes):
        files = fixture_files(fixture)
        files[path] = "export default () => null;\n"

        report = report_for(files)

        assert [r["path"] for r in report["routes"]] == routes


# double-waiver: B1 — the real InventoryReader (GitReader) runs git as a subprocess
class _CountingReader(MemReader):
    def __init__(self, files: dict[str, str], base_files: dict[str, str]) -> None:
        super().__init__(files, base_files)
        self.reads: dict[str, int] = {}
        self.diffed: set[str] = set()

    def read(self, path: str) -> str | None:
        self.reads[path] = self.reads.get(path, 0) + 1
        return super().read(path)

    def added_lines(self, base: str, path: str) -> list[str]:
        self.diffed.add(path)
        return super().added_lines(base, path)

    def removed_lines(self, base: str, path: str) -> list[str]:
        self.diffed.add(path)
        return super().removed_lines(base, path)


def _changed(files: dict[str, str]) -> list[ChangedFile]:
    return [ChangedFile(path, 1, 0, True) for path in sorted(files)]


class TestEachSourceIsReadOnce:
    def test_every_file_is_read_once_per_report(self):
        files = fixture_files("react-router")
        reader = _CountingReader(files, {"README.md": "base\n"})

        build_report("main", _changed(files), reader)

        assert reader.reads
        assert max(reader.reads.values()) == 1

    def test_only_files_that_declare_an_exported_type_are_diffed(self):
        files = entity_app()
        reader = _CountingReader(files, {"README.md": "base\n"})

        build_report("main", _changed(files), reader)

        assert reader.diffed == {"src/types.ts", "src/components/Button.tsx"}


class TestOversizedSources:
    def test_a_source_over_the_cap_is_skipped(self):
        files = fixture_files("react-router")
        assert report_for(files)["routes"]
        filler = "// x\n" * (MAX_SOURCE_CHARS // 5 + 1)
        files["src/App.tsx"] = filler + files["src/App.tsx"]

        report = report_for(files)

        assert report["routes"] == []
        assert "src/App.tsx" in report["unclassified"]

    def test_a_type_file_over_the_cap_declares_no_entity(self):
        files = entity_app()
        files["src/types.ts"] = "// x\n" * (MAX_SOURCE_CHARS // 5 + 1) + TYPES_TS

        report = report_for(files)

        assert report["entities"] == []
        assert report["unclassified"] == ["src/types.ts"]

    def test_a_screen_over_the_cap_is_not_scanned_for_what_it_uses(self):
        files = entity_app()
        files["src/pages/Cart.tsx"] = "// x\n" * (MAX_SOURCE_CHARS // 5 + 1) + CART

        report = report_for(files)

        order = next(e for e in report["entities"] if e["name"] == "Order")
        assert order["used_by"] == ["/checkout"]

    def test_a_source_at_the_cap_is_read(self):
        files = fixture_files("react-router")
        app = files["src/App.tsx"]
        files["src/App.tsx"] = " " * (MAX_SOURCE_CHARS - len(app)) + app

        assert report_for(files)["routes"]


class TestAFreshReport:
    def test_scope_check_reads_counts_a_fresh_report_already_has(self):
        fresh = inventory_module.Report(base="main").to_dict()

        scope = inventory_module.scope_check({**fresh, "stack": ["react-router"]})

        assert (scope["available"], scope["over_scope"]) == (True, False)

    def test_counts_follow_the_lists(self):
        report = inventory_module.Report(base="main")
        report.routes.append({"path": "/a"})

        assert report.to_dict()["counts"]["routes"] == 1


class TestWindows:
    def test_stops_before_reading_anything(self, tmp_path: Path, capsys):
        code = inventory_module.main(["--repo", str(tmp_path)], platform="win32")

        captured = capsys.readouterr()
        assert code == 2
        assert "not supported yet" in captured.err
        assert "not a git repository" not in captured.err
        assert captured.out == ""


class TestDiffLinesWithLineLikeCharacters:
    @pytest.mark.parametrize("char", ["\r", "\x0c", "\x1c", "\u2028", "\x85"])
    def test_a_line_holding_one_stays_one_line(self, tmp_path: Path, char: str):
        line = f"const a = 'x{char}y';"
        repo = make_repo(
            tmp_path, {"src/a.ts": line + "\n", "src/b.ts": "const b = 1;\n"}
        )
        reader = inventory_module.GitReader(str(repo))
        base = reader.verify_base("main")
        reader.changed(base)  # both files then share one batched diff

        assert (
            reader.added_lines(base, "src/a.ts"),
            reader.added_lines(base, "src/b.ts"),
        ) == (
            [line],
            ["const b = 1;"],
        )


class TestCarriageReturnLineEndings:
    @pytest.mark.parametrize("ending", ["\r", "\r\n"])
    def test_every_type_in_the_file_is_an_entity(self, tmp_path: Path, ending: str):
        files = _home_app()
        files["src/types.ts"] = ending.join(
            ["export interface A {}", "export interface B {}", ""]
        )
        repo = make_repo(tmp_path, files)

        report = inventory(repo)

        assert [e["name"] for e in report["entities"]] == ["A", "B"]


class TestImportAliases:
    def test_next_at_alias_without_src_reaches_the_root(self):
        files = _fixture_with(
            "next-app",
            {
                "app/page.tsx": (
                    'import OrderList from "@/components/OrderList";\n'
                    "export default () => <OrderList />;\n"
                ),
                "components/OrderList.tsx": (
                    'import Link from "next/link";\n'
                    'export default () => <Link href="/orders/1">o</Link>;\n'
                ),
            },
        )

        report = report_for(files)

        assert {"from": "/", "to": "/orders/[id]"} in report["flows"]
        assert report["components"] == [
            {"name": "OrderList", "file": "components/OrderList.tsx", "used_by": ["/"]}
        ]

    def test_sveltekit_lib_alias_reaches_src_lib(self):
        files = _fixture_with(
            "sveltekit",
            {
                "src/routes/+page.svelte": (
                    "<script>import Card from '$lib/Card.svelte';</script><Card />\n"
                ),
                "src/lib/Card.svelte": '<a href="/login">login</a>\n',
            },
        )

        report = report_for(files)

        assert {"from": "/", "to": "/login"} in report["flows"]
        assert report["components"] == [
            {"name": "Card", "file": "src/lib/Card.svelte", "used_by": ["/"]}
        ]


class TestLazyComponentBindings:
    @pytest.mark.parametrize(
        "binding",
        [
            "const Orders = lazy(() => import('./pages/Orders'));",
            "const Orders = React.lazy(() => import('./pages/Orders'));",
        ],
        ids=["lazy", "react-lazy"],
    )
    def test_a_react_lazy_screen_resolves_to_its_module(self, binding):
        files = {
            "src/App.tsx": (
                'import { Route, Routes } from "react-router-dom";\n'
                f"{binding}\n"
                'export default () => <Routes><Route path="/orders" '
                "element={<Orders />} /></Routes>;\n"
            ),
            "src/pages/Orders.tsx": "export default () => <p>x</p>;\n",
        }

        report = report_for(files)

        assert report["screens"] == [
            {"route": "/orders", "file": "src/pages/Orders.tsx"}
        ]
        assert report["components"] == []

    def test_a_vue_component_bound_to_a_dynamic_import_resolves(self):
        files = fixture_files("vue-router")
        router = files["src/router.ts"]
        files["src/router.ts"] = router.replace(
            'import Order from "./views/Order.vue";',
            'const Order = () => import("./views/Order.vue");',
        )
        assert files["src/router.ts"] != router

        screens = {s["route"]: s["file"] for s in report_for(files)["screens"]}

        assert screens["/orders/:id"] == "src/views/Order.vue"

    def test_a_lazy_binding_exported_from_another_module_resolves(self):
        files = {
            "src/App.tsx": (
                'import { Route, Routes } from "react-router-dom";\n'
                'import { Orders } from "./pages/lazy";\n'
                'export default () => <Routes><Route path="/orders" '
                "element={<Orders />} /></Routes>;\n"
            ),
            "src/pages/lazy.ts": (
                'import { lazy } from "react";\n'
                'export const Orders = lazy(() => import("./Orders"));\n'
            ),
            "src/pages/Orders.tsx": "export default () => <p>x</p>;\n",
        }

        screens = report_for(files)["screens"]

        assert screens == [{"route": "/orders", "file": "src/pages/Orders.tsx"}]


def _router(routes: str, imports: str = "", **files: str) -> dict[str, str]:
    """A React Router app whose `<Routes>` holds `routes`. `files` maps a path
    under src/ to its source; a path with no extension gets `.tsx`."""
    return {
        "src/App.tsx": (
            'import { Route, Routes } from "react-router-dom";\n'
            f"{imports}export default () => <Routes>{routes}</Routes>;\n"
        ),
        **{
            f"src/{name}" + ("" if "." in posixpath.basename(name) else ".tsx"): text
            for name, text in files.items()
        },
    }


_SCREEN = "export default function S() { return <p>s</p>; }\n"


class TestRouteDetectorBranches:
    def test_component_prop_names_the_screen(self):
        files = _router(
            '<Route path="/o" Component={Orders} />',
            'import Orders from "./Orders";\n',
            Orders=_SCREEN,
        )

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/Orders.tsx"}
        ]

    def test_component_key_in_a_route_object_names_the_screen(self):
        files = {
            "src/router.tsx": (
                'import { createBrowserRouter } from "react-router-dom";\n'
                'import Orders from "./Orders";\n'
                'export default createBrowserRouter([{ path: "/o", Component: Orders }]);\n'
            ),
            "src/Orders.tsx": _SCREEN,
        }

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/Orders.tsx"}
        ]

    def test_a_route_that_renders_redirect_is_no_screen(self):
        files = _router(
            '<Route path="/new" element={<New />} />'
            '<Route path="/old" element={<Redirect to="/new" />} />',
            'import New from "./New";\n',
            New=_SCREEN,
        )

        assert [s["route"] for s in report_for(files)["screens"]] == ["/new"]

    def test_a_pathless_layout_route_is_no_route(self):
        files = {
            "src/router.tsx": (
                'import { createBrowserRouter } from "react-router-dom";\n'
                'import A from "./A";\nimport Shell from "./Shell";\n'
                "export default createBrowserRouter([{ element: <Shell />, children: [\n"
                '  { path: "/a", element: <A /> },\n'
                "] }]);\n"
            ),
            "src/A.tsx": _SCREEN,
            "src/Shell.tsx": _SCREEN,
        }

        assert [r["path"] for r in report_for(files)["routes"]] == ["/a"]

    def test_a_route_with_neither_path_nor_index_is_no_route(self):
        files = _router(
            '<Route path="/a" element={<A />} /><Route element={<Stray />} />',
            'import A from "./A";\nimport Stray from "./Stray";\n',
            A=_SCREEN,
            Stray=_SCREEN,
        )

        assert [r["path"] for r in report_for(files)["routes"]] == ["/a"]

    def test_an_aliased_import_names_its_module(self):
        files = _router(
            '<Route path="/o" element={<O />} />',
            'import { Orders as O } from "./Orders";\n',
            Orders="export function Orders() { return null; }\n",
        )

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/Orders.tsx"}
        ]

    def test_an_aliased_reexport_leads_to_its_source(self):
        files = _router(
            '<Route path="/o" element={<Orders />} />',
            'import { Orders } from "./pages";\n',
            **{
                "pages/index.ts": 'export { Inner as Orders } from "./Inner";\n',
                "pages/Inner": "export function Inner() { return null; }\n",
            },
        )

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/pages/Inner.tsx"}
        ]

    def test_an_aliased_import_from_a_barrel_leads_to_the_declaring_file(self):
        files = _router(
            '<Route path="/o" element={<OrdersPage />} />',
            'import { Orders as OrdersPage } from "./pages";\n',
            **{
                "pages/index.ts": 'export { Orders } from "./Orders";\n',
                "pages/Orders": "export function Orders() { return null; }\n",
            },
        )

        report = report_for(files)

        assert report["screens"] == [{"route": "/o", "file": "src/pages/Orders.tsx"}]
        assert report["components"] == []

    def test_a_renamed_reexport_is_followed_under_its_source_name(self):
        files = _router(
            '<Route path="/o" element={<Orders />} />',
            'import { Orders } from "./pages";\n',
            **{
                "pages/index.ts": 'export { Inner as Orders } from "./more";\n',
                "pages/more.ts": 'export { Inner } from "./Inner";\n',
                "pages/Inner": "export function Inner() { return null; }\n",
            },
        )

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/pages/Inner.tsx"}
        ]

    @pytest.mark.parametrize(
        ("imported", "barrel", "orders"),
        [
            (
                "import Orders",
                "export { default } from './Orders';\n",
                "export default function Orders() { return null; }\n",
            ),
            (
                "import Orders",
                "export { Orders as default } from './Orders';\n",
                "export function Orders() { return null; }\n",
            ),
            (
                "import { default as Orders }",
                "export { default } from './Orders';\n",
                "export default function Orders() { return null; }\n",
            ),
        ],
        ids=["default-reexport", "aliased-to-default", "named-default-import"],
    )
    def test_a_default_import_through_a_barrel_leads_to_the_declaring_file(
        self, imported, barrel, orders
    ):
        files = _router(
            '<Route path="/o" element={<Orders />} />', f'{imported} from "./pages";\n'
        )
        files["src/pages/index.ts"] = barrel
        files["src/pages/Orders.tsx"] = orders

        report = report_for(files)

        assert report["screens"] == [{"route": "/o", "file": "src/pages/Orders.tsx"}]
        assert report["components"] == []

    def test_a_default_reexport_is_followed_under_the_imported_name(self):
        files = _router(
            '<Route path="/o" element={<Orders />} />',
            'import { Orders } from "./pages";\n',
            **{
                "pages/index.ts": 'export { default as Orders } from "./Orders";\n',
                "pages/Orders": "export default function Orders() { return null; }\n",
            },
        )

        assert report_for(files)["screens"] == [
            {"route": "/o", "file": "src/pages/Orders.tsx"}
        ]

    def test_a_barrel_chain_is_followed_only_so_far(self):
        hops = MAX_BARREL_HOPS
        chain = {
            f"src/b{i}.ts": f'export {{ X }} from "./b{i + 1}";\n'
            for i in range(hops + 2)
        }
        files = _router(
            '<Route path="/x" element={<X />} />', 'import { X } from "./b0";\n'
        )
        files.update(chain)

        assert report_for(files)["screens"] == [
            {"route": "/x", "file": f"src/b{hops}.ts"}
        ]

    def test_a_screen_whose_component_is_not_found_has_no_file(self):
        files = _router('<Route path="/g" element={<Ghost />} />')

        report = report_for(files)

        assert report["screens"] == [{"route": "/g", "file": None}]
        assert report["components"] == []


class TestWhatAScreenOwns:
    def test_a_screen_does_not_own_what_another_screen_it_imports_links_to(self):
        files = react_app(
            {
                "/a": ("A", 'import B from "./B";\nexport default () => <B />;\n'),
                "/b": ("B", _link("/c")),
                "/c": ("C", "export default () => <p>c</p>;\n"),
            }
        )

        assert report_for(files)["flows"] == [{"from": "/b", "to": "/c"}]

    def test_a_fixture_named_in_a_string_is_used_by_that_screen(self):
        files = react_app(
            {"/": ("Home", 'fetch("/data/orders.json");\nexport default () => null;\n')}
        )
        files["public/data/orders.json"] = "[]\n"

        entities = {e["name"]: e for e in report_for(files)["entities"]}

        assert entities["orders"]["used_by"] == ["/"]


class TestFilesThatAreNotComponents:
    @pytest.mark.parametrize(
        "path",
        [
            "src/main.jsx",
            "pages/_error.tsx",
            "src/pages/_app.tsx",
            "app/global-error.tsx",
            "src/app/default.tsx",
            "app/x/not-found.tsx",
            "src/routes/a/+error.svelte",
            "src/__snapshots__/A.tsx",
            "e2e/A.tsx",
            "playwright/A.tsx",
            "test/A.tsx",
            "src/A.story.tsx",
            "src/main.tsx",
            "src/components/Button.test.tsx",
            "src/components/Button.spec.jsx",
            "src/components/Button.stories.tsx",
            "src/components/__tests__/Price.tsx",
            "app/layout.tsx",
            "app/loading.tsx",
            "app/error.tsx",
            "app/not-found.tsx",
            "app/template.tsx",
            "app/orders/[id]/layout.tsx",
        ],
    )
    def test_is_no_component(self, path):
        files = _home_app()
        files[path] = "export default () => <p>x</p>;\n"
        files["src/Card.tsx"] = "export default () => <p>card</p>;\n"

        files_of = [c["file"] for c in report_for(files)["components"]]

        assert path not in files_of
        assert "src/Card.tsx" in files_of
