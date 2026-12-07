"""Unit tests for scripts/web_prototype_inventory.py (epic #2555, slice 6).

Behavioural: a git repository with a prototype branch goes in; the inventory's
JSON, exit code, and stderr come out. Framework fixture apps live in
tests/scripts/fixtures/web_prototype_inventory/<name>/ and are committed onto
a `proto/x` branch of a throwaway repository.
"""

from __future__ import annotations

import json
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

SCRIPT = _SCRIPTS / "web_prototype_inventory.py"
FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype_inventory"


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch, tmp_path):
    isolate_git(monkeypatch, [tmp_path])


def make_repo(root: Path, files: dict[str, str], *, default: str = "main") -> Path:
    """A repository whose `default` branch holds a README and whose `proto/x`
    branch adds `files` on top of it."""
    repo = root / "repo"
    repo.mkdir()
    init(repo, default)
    (repo / "README.md").write_text("base\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "switch", "-q", "-c", "proto/x")
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    if files:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "prototype")
    return repo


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

    def test_loc_delta_is_added_minus_deleted(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "1\n2\n3\n"})
        (repo / "a.txt").write_text("1\n")
        git(repo, "commit", "-q", "-am", "shrink")

        report = inventory(repo)

        assert (report["loc_added"], report["loc_deleted"]) == (1, 0)
        assert report["loc_delta"] == 1

    def test_binary_file_counts_as_a_changed_file_with_no_lines(self, tmp_path):
        repo = make_repo(tmp_path, {})
        (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00\xff\xfe")
        git(repo, "add", "logo.png")
        git(repo, "commit", "-q", "-m", "logo")

        report = inventory(repo)

        assert report["files_changed"] == 1
        assert report["loc_delta"] == 0
        assert report["unclassified"] == ["logo.png"]


class TestEmptyDiff:
    def test_no_changes_gives_zero_counts_and_empty_lists(self, tmp_path):
        repo = make_repo(tmp_path, {})

        report = inventory(repo)

        assert report["files_changed"] == 0
        assert report["loc_delta"] == 0
        assert report["unclassified"] == []
        assert report["stack"] == []

    def test_default_branch_falls_back_to_master(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"}, default="master")

        report = inventory(repo)

        assert report["base"] == "master"
        assert report["files_changed"] == 1


class TestGitFailure:
    def test_missing_base_ref_exits_2_with_git_error_and_no_json(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})

        result = run_inventory(repo, "--base", "no-such-ref")

        assert result.returncode == 2
        assert result.stdout == ""
        assert "no-such-ref" in result.stderr or "unknown revision" in result.stderr

    def test_no_default_branch_exits_2(self, tmp_path):
        repo = make_repo(tmp_path, {}, default="trunk")

        result = run_inventory(repo)

        assert result.returncode == 2
        assert result.stdout == ""
        assert "main" in result.stderr


FRAMEWORK_CASES = [
    pytest.param(
        "react-router",
        ["/", "/login", "/orders/:id"],
        [("/login", "/"), ("/", "/orders/:id")],
        id="react-router",
    ),
    pytest.param(
        "next-app",
        ["/", "/login", "/orders/[id]"],
        [("/login", "/")],
        id="next-app",
    ),
    pytest.param("next-pages", ["/", "/login"], [("/login", "/")], id="next-pages"),
    pytest.param(
        "vue-router",
        ["/", "/login", "/orders/:id"],
        [("/login", "/")],
        id="vue-router",
    ),
    pytest.param(
        "angular-routes",
        ["/", "/login", "/orders/:id"],
        [("/login", "/")],
        id="angular-routes",
    ),
    pytest.param(
        "sveltekit",
        ["/", "/login", "/orders/[id]"],
        [("/login", "/")],
        id="sveltekit",
    ),
]


class TestFrameworks:
    @pytest.mark.parametrize(("fixture", "routes", "edges"), FRAMEWORK_CASES)
    def test_reports_routes_one_screen_per_route_and_edges(
        self, tmp_path, fixture, routes, edges
    ):
        repo = make_repo(tmp_path, fixture_files(fixture))

        report = inventory(repo)

        assert report["stack"] == [fixture]
        assert [r["path"] for r in report["routes"]] == sorted(routes)
        assert sorted(s["route"] for s in report["screens"]) == sorted(routes)
        assert sorted((f["from"], f["to"]) for f in report["flows"]) == sorted(edges)

    def test_screens_point_at_their_files(self, tmp_path):
        repo = make_repo(tmp_path, fixture_files("react-router"))

        screens = {s["route"]: s["file"] for s in inventory(repo)["screens"]}

        assert screens == {
            "/": "src/pages/Home.tsx",
            "/login": "src/pages/Login.tsx",
            "/orders/:id": "src/pages/Order.tsx",
        }

    def test_route_files_are_not_unclassified(self, tmp_path):
        repo = make_repo(tmp_path, fixture_files("next-pages"))

        report = inventory(repo)

        assert report["unclassified"] == ["package.json", "pages/_app.tsx"]

    def test_angular_follows_the_template_url_of_a_screen(self, tmp_path):
        repo = make_repo(tmp_path, fixture_files("angular-routes"))

        flows = inventory(repo)["flows"]

        assert flows == [{"from": "/login", "to": "/"}]

    def test_react_router_object_routes_and_index_routes(self, tmp_path):
        repo = make_repo(
            tmp_path,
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

        routes = {r["path"]: r["file"] for r in inventory(repo)["routes"]}

        assert routes == {"/": "src/Home.tsx", "/about": "src/About.tsx"}

    def test_next_pages_in_a_project_that_is_not_next_are_not_routes(self, tmp_path):
        files = fixture_files("next-pages")
        del files["package.json"]
        repo = make_repo(tmp_path, files)

        report = inventory(repo)

        assert report["stack"] == []
        assert report["routes"] == []
        assert len(report["unclassified"]) == 3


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
        "<a [routerLink]=\"['/b', id]\">x</a>",
        ["/b"],
        id="angular-link-array",
    ),
    pytest.param(
        "angular-routes",
        "this.router.navigate(['/c', id]);",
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
