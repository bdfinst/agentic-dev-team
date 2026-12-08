"""Behavior tests for skills/code-review/scripts/change_focus.py.

Each test builds a real git repository, edits the working tree, and runs the
script as a subprocess, so the diff parsing, blob lookups, and exit codes are
exercised exactly as `/code-review` will use them.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
_SCRIPT = _SCRIPTS_DIR / "change_focus.py"
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_TESTS_LIB))

import change_focus
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

EXIT_OK = 0
EXIT_ERROR = 2
GIT_ENV = hermetic_git_env()

PRICING_WITH_GUARD = (
    "def apply_discount(total, rate):\n"
    "    if total < 0:\n"
    '        raise ValueError("negative total")\n'
    "    return total * (1 - rate)\n"
)
GUARD_LINES = ["    if total < 0:", '        raise ValueError("negative total")']


def _git(repo, *args):
    subprocess.run(
        ["git", *args], cwd=repo, env=GIT_ENV, check=True, capture_output=True
    )


def _write(repo, name, content):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "wb" if isinstance(content, bytes) else "w"
    with open(path, mode) as handle:
        handle.write(content)


def _make_repo(tmp_path, files, directory="repo"):
    repo = tmp_path / directory
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    for name, content in files.items():
        _write(repo, name, content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _run(repo, *args, env=GIT_ENV):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _focus(repo, base="HEAD"):
    result = _run(repo, "--base", base)
    assert result.returncode == EXIT_OK, result.stderr
    return json.loads(result.stdout)


def _body_lines(count):
    return [f"    step_{n}()" for n in range(count)]


def _function_source(body):
    return "".join(
        ["def process():\n", "    setup()\n", *[f"{line}\n" for line in body]]
    )


class TestGuard:
    def test_guard_deleted_from_top_level_function_lists_its_exact_lines(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})
        _write(
            repo,
            "pricing.py",
            "def apply_discount(total, rate):\n    return total * (1 - rate)\n",
        )

        assert _focus(repo)["removed"] == [
            {
                "file": "pricing.py",
                "oldStart": 2,
                "oldEnd": 3,
                "function": "apply_discount",
                "lines": GUARD_LINES,
                "truncated": False,
            }
        ]

    def test_guard_deleted_from_method_names_the_method_not_the_class(self, tmp_path):
        source = (
            "class Cart:\n"
            "    def checkout(self, total):\n"
            "        if total < 0:\n"
            '            raise ValueError("negative total")\n'
            "        return total\n"
        )
        repo = _make_repo(tmp_path, {"cart.py": source})
        _write(
            repo,
            "cart.py",
            "class Cart:\n    def checkout(self, total):\n        return total\n",
        )

        [hunk] = _focus(repo)["removed"]
        assert hunk["function"] == "checkout"
        assert hunk["lines"] == [
            "        if total < 0:",
            '            raise ValueError("negative total")',
        ]

    def test_guard_replaced_lists_only_the_old_lines(self, tmp_path):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})
        _write(
            repo,
            "pricing.py",
            PRICING_WITH_GUARD.replace("total < 0", "total <= 0"),
        )

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == GUARD_LINES[:1]

    def test_guard_removed_from_renamed_file_reports_the_new_path(self, tmp_path):
        untouched = "".join(f"def helper_{n}():\n    return {n}\n" for n in range(20))
        repo = _make_repo(tmp_path, {"pricing.py": untouched + PRICING_WITH_GUARD})
        _git(repo, "mv", "pricing.py", "discounts.py")
        _write(
            repo,
            "discounts.py",
            untouched
            + "def apply_discount(total, rate):\n    return total * (1 - rate)\n",
        )

        focus = _focus(repo)
        assert [(hunk["file"], hunk["function"]) for hunk in focus["removed"]] == [
            ("discounts.py", "apply_discount")
        ]
        assert focus["unclassified"] == []

    def test_guard_removed_from_file_without_trailing_newline_ignores_the_marker(
        self, tmp_path
    ):
        repo = _make_repo(
            tmp_path,
            {"pricing.py": "def f(x):\n    keep()\n    if x:\n        return 1"},
        )
        _write(repo, "pricing.py", "def f(x):\n    keep()\n")

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == ["    if x:", "        return 1"]

    def test_guard_removed_with_file_deleted_lists_every_line_under_first_definition(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})
        (repo / "pricing.py").unlink()

        [hunk] = _focus(repo)["removed"]
        assert (hunk["file"], hunk["function"]) == ("pricing.py", "apply_discount")
        assert hunk["lines"] == PRICING_WITH_GUARD.rstrip("\n").split("\n")

    def test_lines_added_inside_a_function_are_neither_removed_nor_unclassified(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})
        _write(
            repo,
            "pricing.py",
            PRICING_WITH_GUARD.replace(
                "    return total", "    audit(total)\n    return total"
            ),
        )

        focus = _focus(repo)
        assert (focus["removed"], focus["unclassified"]) == ([], [])


class TestUnclassified:
    MODULE = "def helper():\n    return 1\nRATE = 3\n"

    def test_unclassified_lists_a_module_level_constant_change(self, tmp_path):
        repo = _make_repo(tmp_path, {"config.py": self.MODULE})
        _write(repo, "config.py", self.MODULE.replace("RATE = 3", "RATE = 5"))

        focus = _focus(repo)
        assert focus["removed"] == []
        assert focus["unclassified"] == [
            {
                "file": "config.py",
                "oldStart": 3,
                "oldEnd": 3,
                "newStart": 3,
                "newEnd": 3,
                "lines": ["-RATE = 3", "+RATE = 5"],
                "truncated": False,
            }
        ]

    def test_unclassified_lists_a_module_level_removal_with_no_new_side(self, tmp_path):
        repo = _make_repo(tmp_path, {"config.py": self.MODULE})
        _write(repo, "config.py", "def helper():\n    return 1\n")

        focus = _focus(repo)
        [hunk] = focus["unclassified"]
        assert focus["removed"] == []
        assert (hunk["oldStart"], hunk["oldEnd"]) == (3, 3)
        assert (hunk["newStart"], hunk["newEnd"]) == (None, None)
        assert hunk["lines"] == ["-RATE = 3"]

    def test_unclassified_lists_a_module_level_pure_addition_with_no_old_side(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"config.py": self.MODULE})
        _write(repo, "config.py", self.MODULE + "LIMIT = 9\n")

        focus = _focus(repo)
        [hunk] = focus["unclassified"]
        assert focus["removed"] == []
        assert (hunk["oldStart"], hunk["oldEnd"]) == (None, None)
        assert (hunk["newStart"], hunk["newEnd"]) == (4, 4)
        assert hunk["lines"] == ["+LIMIT = 9"]

    def test_unclassified_lists_a_newly_added_file(self, tmp_path):
        repo = _make_repo(tmp_path, {"keep.py": "x = 1\n"})
        _write(repo, "added.py", "LIMIT = 9\n")
        _git(repo, "add", "added.py")

        [hunk] = _focus(repo)["unclassified"]
        assert (hunk["file"], hunk["lines"]) == ("added.py", ["+LIMIT = 9"])

    def test_unclassified_block_under_a_main_guard_does_not_borrow_the_function_above(
        self, tmp_path
    ):
        source = 'def main():\n    work()\nif __name__ == "__main__":\n    setup()\n'
        repo = _make_repo(tmp_path, {"cli.py": source})
        _write(repo, "cli.py", 'def main():\n    work()\nif __name__ == "__main__":\n')

        focus = _focus(repo)
        assert focus["removed"] == []
        assert [hunk["lines"] for hunk in focus["unclassified"]] == [["-    setup()"]]

    def test_unclassified_entry_in_an_object_literal_does_not_borrow_the_function_above(
        self, tmp_path
    ):
        source = "function a() {\n  return 1;\n}\nmodule.exports = {\n  a,\n  b,\n};\n"
        repo = _make_repo(tmp_path, {"index.js": source})
        _write(repo, "index.js", source.replace("  b,\n", ""))

        focus = _focus(repo)
        assert focus["removed"] == []
        assert [hunk["lines"] for hunk in focus["unclassified"]] == [["-  b,"]]


class TestGitError:
    def test_git_error_for_a_nonexistent_ref_exits_2_with_git_text_on_stderr(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"a.py": "x = 1\n"})

        result = _run(repo, "--base", "no-such-ref")

        assert result.returncode == EXIT_ERROR
        assert result.stdout == ""
        assert "no-such-ref" in result.stderr

    @pytest.mark.parametrize("argv", [["--base", "-x"], ["--base=-x"]])
    def test_git_error_usage_for_an_option_like_base_exits_2(self, tmp_path, argv):
        repo = _make_repo(tmp_path, {"a.py": "x = 1\n"})

        result = _run(repo, *argv)

        assert result.returncode == EXIT_ERROR
        assert result.stdout == ""
        assert "--base" in result.stderr

    def test_git_error_outside_a_repository_exits_2(self, tmp_path):
        plain = tmp_path / "plain"
        plain.mkdir()
        env = {**GIT_ENV, "GIT_CEILING_DIRECTORIES": str(tmp_path)}

        result = _run(plain, "--base", "HEAD", env=env)

        assert result.returncode == EXIT_ERROR
        assert result.stdout == ""
        assert "not a git repository" in result.stderr


class TestCap:
    @pytest.mark.parametrize(
        "name", ["MAX_REMOVED_LINES_PER_HUNK", "MAX_CALL_SITES_PER_SYMBOL"]
    )
    def test_cap_constants_are_positive_ints(self, name):
        value = getattr(change_focus, name)
        assert type(value) is int
        assert value > 0

    def test_cap_truncates_a_hunk_with_one_line_over_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        body = _body_lines(maximum + 1)
        repo = _make_repo(tmp_path, {"job.py": _function_source(body)})
        _write(repo, "job.py", _function_source([]))

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == body[:maximum]
        assert hunk["truncated"] is True

    def test_cap_does_not_truncate_a_hunk_with_exactly_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        body = _body_lines(maximum)
        repo = _make_repo(tmp_path, {"job.py": _function_source(body)})
        _write(repo, "job.py", _function_source([]))

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == body
        assert hunk["truncated"] is False

    def test_cap_truncates_an_unclassified_hunk_over_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        constants = [f"VALUE_{n} = {n}" for n in range(maximum + 1)]
        repo = _make_repo(tmp_path, {"consts.py": "\n".join(constants) + "\n"})
        _write(repo, "consts.py", "")

        [hunk] = _focus(repo)["unclassified"]
        assert hunk["lines"] == [f"-{line}" for line in constants[:maximum]]
        assert hunk["truncated"] is True


ENCLOSING_CASES = [
    pytest.param(
        ["def price(total):", "    audit(total)", "    return total"],
        1,
        "price",
        id="python-def",
    ),
    pytest.param(
        ["async def price(total):", "    audit(total)", "    return total"],
        1,
        "price",
        id="python-async-def",
    ),
    pytest.param(
        ["class Pricing:", "    RATE = 1", "    LIMIT = 2"],
        2,
        "Pricing",
        id="python-class",
    ),
    pytest.param(
        ["function price(total) {", "  audit(total);", "  return total;", "}"],
        1,
        "price",
        id="js-function",
    ),
    pytest.param(
        ["const price = (total) => {", "  audit(total);", "  return total;", "};"],
        1,
        "price",
        id="js-arrow",
    ),
    pytest.param(
        [
            "const price = function (total) {",
            "  audit(total);",
            "  return total;",
            "};",
        ],
        1,
        "price",
        id="js-function-expression",
    ),
    pytest.param(
        [
            "class Cart {",
            "  price(total) {",
            "    audit(total);",
            "    return total;",
            "  }",
            "}",
        ],
        2,
        "price",
        id="js-method",
    ),
    pytest.param(
        [
            "class Cart {",
            "  async price(total) {",
            "    audit(total);",
            "    return total;",
            "  }",
            "}",
        ],
        2,
        "price",
        id="js-async-method",
    ),
    pytest.param(
        [
            "function price(total) {",
            "  if (total < 0) {",
            "    audit(total);",
            "  }",
            "  return total;",
            "}",
        ],
        2,
        "price",
        id="js-nested-block",
    ),
    pytest.param(
        ["def foo(", "    a,", "):", "    old()"],
        3,
        "foo",
        id="python-multi-line-signature",
    ),
    pytest.param(
        ["def foo(", "    a,", ") -> int:", "    old()"],
        3,
        "foo",
        id="python-multi-line-signature-with-return-type",
    ),
    pytest.param(
        ["function foo(", "  a,", ") {", "  old();", "}"],
        3,
        "foo",
        id="js-multi-line-signature",
    ),
]

NOT_DEFINITION_LINES = [
    '  it("adds", function () {',
    "$(document).ready(function () {",
    "withRetry(async function () {",
]

DEFINITION_FILE_CASES = [
    pytest.param(
        "price.py",
        "def price(total):\n    audit(total)\n    return total\n",
        "def price(total):\n    return total\n",
        "    audit(total)",
        id="python",
    ),
    pytest.param(
        "method.js",
        "class Cart {\n  price(total) {\n    audit(total);\n    return total;\n  }\n}\n",
        "class Cart {\n  price(total) {\n    return total;\n  }\n}\n",
        "    audit(total);",
        id="js-method",
    ),
]


class TestDefinition:
    @pytest.mark.parametrize(("lines", "changed_index", "expected"), ENCLOSING_CASES)
    def test_definition_form_is_named_as_the_enclosing_function(
        self, lines, changed_index, expected
    ):
        changed = [lines[changed_index]]

        assert (
            change_focus.enclosing_function(lines, changed_index, changed) == expected
        )

    @pytest.mark.parametrize("line", NOT_DEFINITION_LINES)
    def test_definition_name_ignores_a_call_that_passes_a_function_expression(
        self, line
    ):
        assert change_focus.definition_name(line) is None

    @pytest.mark.parametrize(
        ("filename", "old_source", "new_source", "removed_line"), DEFINITION_FILE_CASES
    )
    def test_definition_form_in_a_changed_file_names_the_function(
        self, tmp_path, filename, old_source, new_source, removed_line
    ):
        repo = _make_repo(tmp_path, {filename: old_source})
        _write(repo, filename, new_source)

        [hunk] = _focus(repo)["removed"]
        assert hunk["function"] == "price"
        assert hunk["lines"] == [removed_line]

    def test_definition_line_itself_removed_names_that_definition(self, tmp_path):
        source = "def keep():\n    return 1\ndef price(total):\n    return total\n"
        repo = _make_repo(tmp_path, {"price.py": source})
        _write(repo, "price.py", "def keep():\n    return 1\n")

        [hunk] = _focus(repo)["removed"]
        assert hunk["function"] == "price"
        assert hunk["lines"] == ["def price(total):", "    return total"]

    def test_definition_before_a_module_constant_still_names_an_edit_inside_it(
        self, tmp_path
    ):
        source = "def helper():\n    return 1\nRATE = 3\n"
        repo = _make_repo(tmp_path, {"config.py": source})
        _write(repo, "config.py", source.replace("return 1", "return 2"))

        focus = _focus(repo)
        assert [hunk["function"] for hunk in focus["removed"]] == ["helper"]
        assert focus["unclassified"] == []


PRICE_JS = "function price(total) {\n  return total * 2;\n}\n"
PRICE_JS_NEW_SIGNATURE = PRICE_JS.replace("price(total)", "price(total, rate)")
CALLER_A = "const a = price(10);\n"
CALLER_B = "function b(total) {\n  return price(total) + 1;\n}\n"


def _price_repo(tmp_path, **extra_files):
    files = {"pricing.js": PRICE_JS, "a.js": CALLER_A, "b.js": CALLER_B, **extra_files}
    return _make_repo(tmp_path, files)


def _callers(repo, base="HEAD"):
    return _focus(repo, base)["callers"]


class TestCallSites:
    def test_call_site_lists_each_hit_outside_the_diff_untrimmed(self, tmp_path):
        repo = _price_repo(tmp_path)
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        assert _callers(repo) == [
            {
                "symbol": "price",
                "sites": [
                    {"file": "a.js", "line": 1, "text": "const a = price(10);"},
                    {"file": "b.js", "line": 2, "text": "  return price(total) + 1;"},
                ],
                "truncated": False,
            }
        ]

    def test_call_site_lists_callers_for_a_body_only_change(self, tmp_path):
        repo = _price_repo(tmp_path)
        _write(repo, "pricing.js", PRICE_JS.replace("total * 2", "total * 3"))

        [entry] = _callers(repo)
        assert entry["symbol"] == "price"
        assert [site["file"] for site in entry["sites"]] == ["a.js", "b.js"]

    def test_call_site_added_inside_the_diff_is_not_listed(self, tmp_path):
        repo = _price_repo(tmp_path)
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)
        _write(repo, "a.js", CALLER_A + "const c = price(5, 2);\n")

        [entry] = _callers(repo)
        assert [(site["file"], site["line"]) for site in entry["sites"]] == [
            ("a.js", 1),
            ("b.js", 2),
        ]

    def test_call_site_definition_of_the_symbol_in_another_file_is_not_listed(
        self, tmp_path
    ):
        repo = _price_repo(
            tmp_path, **{"legacy.js": "function price(x) {\n  return x;\n}\n"}
        )
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        [entry] = _callers(repo)
        assert [site["file"] for site in entry["sites"]] == ["a.js", "b.js"]

    def test_call_site_symbols_are_sorted_and_listed_once(self, tmp_path):
        source = (
            "function zeta() {\n  one();\n  two();\n  three();\n}\n"
            "function alpha() {\n  one();\n}\n"
        )
        repo = _make_repo(tmp_path, {"lib.js": source})
        _write(
            repo,
            "lib.js",
            source.replace("  one();\n  two();", "  uno();\n  two();", 1)
            .replace("  three();", "  tres();")
            .replace("function alpha() {\n  one();", "function alpha() {\n  uno();"),
        )

        assert [entry["symbol"] for entry in _callers(repo)] == ["alpha", "zeta"]

    def test_call_site_lists_both_names_when_a_definition_is_renamed(self, tmp_path):
        repo = _price_repo(tmp_path)
        _write(repo, "pricing.js", PRICE_JS.replace("price", "cost"))

        by_symbol = {entry["symbol"]: entry for entry in _callers(repo)}
        assert set(by_symbol) == {"price", "cost"}
        assert len(by_symbol["price"]["sites"]) == 2
        assert by_symbol["cost"]["sites"] == []

    def test_call_site_that_passes_a_function_expression_is_listed(self, tmp_path):
        retry = "function withRetry(fn) {\n  return fn();\n}\n"
        caller = "withRetry(async function () {\n  work();\n});\n"
        repo = _make_repo(tmp_path, {"retry.js": retry, "use.js": caller})
        _write(repo, "retry.js", retry.replace("fn()", "fn(1)"))

        [entry] = _callers(repo)
        assert entry["sites"] == [
            {"file": "use.js", "line": 1, "text": "withRetry(async function () {"}
        ]

    @pytest.mark.parametrize(
        ("key", "value"),
        [("grep.column", "true"), ("color.grep", "always")],
    )
    def test_call_site_output_ignores_the_users_git_grep_config(
        self, tmp_path, key, value
    ):
        repo = _price_repo(tmp_path)
        _git(repo, "config", key, value)
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        [entry] = _callers(repo)
        assert entry["sites"] == [
            {"file": "a.js", "line": 1, "text": "const a = price(10);"},
            {"file": "b.js", "line": 2, "text": "  return price(total) + 1;"},
        ]


class TestTruncation:
    @staticmethod
    def _focus_with_callers(tmp_path, count, new_pricing=PRICE_JS_NEW_SIGNATURE):
        callers = {f"callers/c{n:03d}.js": f"run(price({n}));\n" for n in range(count)}
        repo = _make_repo(tmp_path, {"pricing.js": PRICE_JS, **callers})
        _write(repo, "pricing.js", new_pricing)
        [entry] = _callers(repo)
        return entry

    def test_truncation_is_false_for_exactly_the_maximum_call_sites(self, tmp_path):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL

        entry = self._focus_with_callers(tmp_path, maximum)

        assert len(entry["sites"]) == maximum
        assert entry["truncated"] is False

    def test_truncation_keeps_the_first_maximum_sites_when_one_more_exists(
        self, tmp_path
    ):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL

        entry = self._focus_with_callers(tmp_path, maximum + 1)

        assert [site["file"] for site in entry["sites"]] == [
            f"callers/c{n:03d}.js" for n in range(maximum)
        ]
        assert entry["truncated"] is True

    def test_truncation_ignores_a_hit_the_diff_added_when_counting_the_maximum(
        self, tmp_path
    ):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL
        recursive = PRICE_JS_NEW_SIGNATURE.replace(
            "  return total * 2;", "  return price(total - 1, rate) * 2;"
        )

        entry = self._focus_with_callers(tmp_path, maximum, new_pricing=recursive)

        assert len(entry["sites"]) == maximum
        assert entry["truncated"] is False


class TestNoMatch:
    def test_no_match_for_a_function_nobody_calls_gives_empty_sites(self, tmp_path):
        repo = _make_repo(tmp_path, {"pricing.js": PRICE_JS})
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        assert _callers(repo) == [{"symbol": "price", "sites": [], "truncated": False}]


class TestBinary:
    def test_binary_file_calling_the_symbol_is_not_listed_as_a_call_site(
        self, tmp_path
    ):
        repo = _price_repo(tmp_path, **{"blob.bin": b"\x00price(1)\x00"})
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        [entry] = _callers(repo)
        assert [site["file"] for site in entry["sites"]] == ["a.js", "b.js"]

    def test_binary_file_in_the_diff_is_skipped(self, tmp_path):
        repo = _make_repo(
            tmp_path,
            {"blob.bin": b"\x00\x01\x02old", "pricing.py": PRICING_WITH_GUARD},
        )
        _write(repo, "blob.bin", b"\x00\x01\x02new")
        _write(
            repo,
            "pricing.py",
            "def apply_discount(total, rate):\n    return total * (1 - rate)\n",
        )

        focus = _focus(repo)
        assert [hunk["file"] for hunk in focus["removed"]] == ["pricing.py"]
        assert focus["unclassified"] == []


GUARDED_PRICE_JS = (
    "function price(total) {\n"
    '  if (total < 0) throw new RangeError("negative");\n'
    "  return total * 2;\n"
    "}\n"
)
GUARD_REMOVAL_FOCUS = {
    "removed": [
        {
            "file": "pricing.js",
            "oldStart": 2,
            "oldEnd": 2,
            "function": "price",
            "lines": ['  if (total < 0) throw new RangeError("negative");'],
            "truncated": False,
        }
    ],
    "callers": [
        {
            "symbol": "price",
            "sites": [
                {"file": "a.js", "line": 1, "text": "const a = price(10);"},
                {"file": "b.js", "line": 2, "text": "  return price(total) + 1;"},
            ],
            "truncated": False,
        }
    ],
    "unclassified": [],
}
FORK_POINT = "fork-point"


class TestRangeBase:
    @pytest.mark.parametrize(
        ("committed", "base"),
        [
            pytest.param(False, "HEAD", id="uncommitted"),
            pytest.param(True, "HEAD~1", id="committed-against-parent"),
            pytest.param(True, f"{FORK_POINT}...HEAD", id="committed-three-dot-range"),
            pytest.param(True, f"{FORK_POINT}..HEAD", id="committed-two-dot-range"),
        ],
    )
    def test_range_base_gives_the_same_focus_as_the_uncommitted_change(
        self, tmp_path, committed, base
    ):
        repo = _price_repo(tmp_path, **{"pricing.js": GUARDED_PRICE_JS})
        _git(repo, "branch", FORK_POINT)
        _write(repo, "pricing.js", PRICE_JS)
        if committed:
            _git(repo, "commit", "-aq", "-m", "drop the guard")

        assert _focus(repo, base) == GUARD_REMOVAL_FOCUS

    def test_range_base_ignores_uncommitted_edits_that_shift_lines(self, tmp_path):
        repo = _price_repo(tmp_path)
        _git(repo, "branch", FORK_POINT)
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)
        _write(repo, "a.js", CALLER_A + "const c = price(5, 2);\n")
        _git(repo, "commit", "-aq", "-m", "add a rate")
        _write(
            repo, "a.js", "// unsaved note\n" + CALLER_A + "const c = price(5, 2);\n"
        )

        [entry] = _callers(repo, f"{FORK_POINT}...HEAD")
        assert [(site["file"], site["line"]) for site in entry["sites"]] == [
            ("a.js", 1),
            ("b.js", 2),
        ]


class TestSubmodule:
    def test_submodule_bump_is_skipped(self, tmp_path):
        origin = _make_repo(tmp_path, {"lib.txt": "one\n"}, directory="origin")
        _write(origin, "lib.txt", "two\n")
        _git(origin, "commit", "-aq", "-m", "second")
        repo = _make_repo(tmp_path, {"a.py": "x = 1\n"})
        _git(
            repo,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(origin),
            "vendor",
        )
        _git(repo, "commit", "-q", "-m", "add submodule")
        _git(repo / "vendor", "checkout", "-q", "HEAD~1")

        assert _focus(repo) == {"removed": [], "callers": [], "unclassified": []}
