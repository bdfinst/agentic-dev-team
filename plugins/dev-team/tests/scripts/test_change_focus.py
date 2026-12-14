"""Behavior tests for skills/code-review/scripts/change_focus.py.

Each test builds a real git repository, edits the working tree, and runs the
script as a subprocess, so the diff parsing, blob lookups, and exit codes are
exercised exactly as `/code-review` will use them.
"""

from __future__ import annotations

import json
import os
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
PRICING_WITHOUT_GUARD = (
    "def apply_discount(total, rate):\n    return total * (1 - rate)\n"
)
#: Untouched lines kept beside a renamed file so git still pairs it as a rename
#: (it needs more than half the content unchanged).
RENAME_PADDING = "".join(f"def helper_{n}():\n    return {n}\n" for n in range(20))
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
            PRICING_WITHOUT_GUARD,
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
        repo = _make_repo(tmp_path, {"pricing.py": RENAME_PADDING + PRICING_WITH_GUARD})
        _git(repo, "mv", "pricing.py", "discounts.py")
        _write(repo, "discounts.py", RENAME_PADDING + PRICING_WITHOUT_GUARD)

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
        assert "git diff" in result.stderr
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
        env = {**GIT_ENV, "GIT_CEILING_DIRECTORIES": str(tmp_path), "LC_ALL": "C"}

        result = _run(plain, "--base", "HEAD", env=env)

        assert result.returncode == EXIT_ERROR
        assert result.stdout == ""
        assert "not a git repository" in result.stderr

    def test_git_error_when_git_is_not_on_the_path_names_the_command(self, tmp_path):
        repo = _make_repo(tmp_path, {"a.py": "x = 1\n"})

        result = _run(repo, "--base", "HEAD", env={**GIT_ENV, "PATH": ""})

        assert result.returncode == EXIT_ERROR
        assert result.stdout == ""
        assert result.stderr.startswith("change_focus: git rev-parse")

    def test_git_error_rejects_a_range_whose_right_side_looks_like_an_option(self):
        with pytest.raises(change_focus.GitError):
            change_focus._grep_revision("main..--output=leak")


class TestCap:
    def test_cap_truncates_a_hunk_with_one_line_over_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        assert maximum > 0
        body = _body_lines(maximum + 1)
        repo = _make_repo(tmp_path, {"job.py": _function_source(body)})
        _write(repo, "job.py", _function_source([]))

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == body[:maximum]
        assert hunk["truncated"] is True

    def test_cap_does_not_truncate_a_hunk_with_exactly_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        assert maximum > 0
        body = _body_lines(maximum)
        repo = _make_repo(tmp_path, {"job.py": _function_source(body)})
        _write(repo, "job.py", _function_source([]))

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == body
        assert hunk["truncated"] is False

    def test_cap_cuts_a_removed_line_longer_than_the_maximum_characters(self, tmp_path):
        limit = change_focus.MAX_LINE_CHARS
        assert limit > 5
        at_limit = "    a" + "x" * (limit - 5)
        over_limit = "    b" + "y" * limit
        source = f"def f():\n    keep()\n{at_limit}\n{over_limit}\n"
        repo = _make_repo(tmp_path, {"f.py": source})
        _write(repo, "f.py", "def f():\n    keep()\n")

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == [at_limit, over_limit[:limit]]

    def test_cap_cuts_an_unclassified_line_so_the_prefixed_text_fits(self, tmp_path):
        limit = change_focus.MAX_LINE_CHARS
        assert limit > 0
        repo = _make_repo(tmp_path, {"c.py": "X = 1\n"})
        _write(repo, "c.py", "X = '" + "z" * limit + "'\n")

        [hunk] = _focus(repo)["unclassified"]
        assert [len(line) for line in hunk["lines"]] == [len("-X = 1"), limit]
        assert hunk["lines"][1].startswith("+X = 'zzz")

    def test_cap_cuts_call_site_text_longer_than_the_maximum_characters(self, tmp_path):
        limit = change_focus.MAX_LINE_CHARS
        assert limit > 0
        long_call = "price(1); // " + "n" * limit
        repo = _make_repo(tmp_path, {"pricing.js": PRICE_JS, "a.js": long_call + "\n"})
        _write(repo, "pricing.js", PRICE_JS_NEW_SIGNATURE)

        [entry] = _callers(repo)
        assert entry["sites"][0]["text"] == long_call[:limit]

    @pytest.mark.parametrize(("extra", "flagged"), [(0, False), (1, True)])
    def test_cap_symbols_beyond_the_maximum_are_dropped_and_flagged(
        self, tmp_path, extra, flagged
    ):
        assert change_focus.MAX_SYMBOLS > 0
        count = change_focus.MAX_SYMBOLS + extra
        names = [f"fn_{n:03d}" for n in range(count)]
        old_source = "".join(f"function {name}() {{\n  old();\n}}\n" for name in names)
        repo = _make_repo(tmp_path, {"lib.js": old_source})
        _write(repo, "lib.js", old_source.replace("old();", "next();"))

        focus = _focus(repo)

        assert [e["symbol"] for e in focus["callers"]] == names[
            : change_focus.MAX_SYMBOLS
        ]
        assert focus["symbolsTruncated"] is flagged

    def test_cap_truncates_an_unclassified_hunk_over_the_maximum(self, tmp_path):
        maximum = change_focus.MAX_REMOVED_LINES_PER_HUNK
        assert maximum > 0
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
    pytest.param(
        [
            "class Loader {",
            "  async load(",
            "    id,",
            "    opts,",
            "  ) {",
            "    old();",
            "    return id;",
            "  }",
            "}",
        ],
        5,
        "load",
        id="js-multi-line-async-method-opener",
    ),
    pytest.param(
        ["class Loader {", "  load(", "    id,", "  ) {", "    old();", "  }", "}"],
        4,
        "load",
        id="js-multi-line-bare-method-opener",
    ),
    pytest.param(
        [
            "class A {",
            "  handle = (",
            "    event,",
            "  ) => {",
            "    old();",
            "  };",
            "}",
        ],
        4,
        "handle",
        id="js-multi-line-arrow-field-opener",
    ),
    pytest.param(
        [
            "class A {",
            "  handle = async (",
            "    e,",
            "  ) => {",
            "    old();",
            "  };",
            "}",
        ],
        4,
        "handle",
        id="js-multi-line-async-arrow-field-opener",
    ),
    pytest.param(
        ["function f() {", "  foo(", "    a,", "  );", "}"],
        2,
        "f",
        id="js-multi-line-call-is-not-a-definition",
    ),
    pytest.param(
        ["class A {", "  private handle = (x) => {", "    old();", "  };", "}"],
        2,
        "handle",
        id="js-private-arrow-field",
    ),
    pytest.param(
        ["class A {", "  readonly handle = async (x) => {", "    old();", "  };", "}"],
        2,
        "handle",
        id="js-readonly-async-arrow-field",
    ),
    pytest.param(
        ["class A {", "  protected static load(x) {", "    old();", "  }", "}"],
        2,
        "load",
        id="js-modified-method",
    ),
    pytest.param(
        [
            "export function Card({",
            "  title,",
            "  body,",
            "}) {",
            "  if (!title) return null;",
            "  return body;",
            "}",
        ],
        4,
        "Card",
        id="js-destructured-parameter-closer",
    ),
    pytest.param(
        ["export function Card({", "  title,", "}: Props) {", "  old();", "}"],
        3,
        "Card",
        id="ts-typed-destructured-parameter-closer",
    ),
    pytest.param(
        ["function f([", "  a,", "]) {", "  old();", "}"],
        3,
        "f",
        id="js-array-destructured-parameter-closer",
    ),
    pytest.param(
        [
            "def outer():",
            "    def helper():",
            "        pass",
            "    if x:",
            "        old()",
        ],
        4,
        "outer",
        id="python-block-after-a-nested-sibling-function",
    ),
    pytest.param(
        [
            "function outer() {",
            "  function helper() {",
            "    return 1;",
            "  }",
            "  if (x) {",
            "    old();",
            "  }",
            "}",
        ],
        5,
        "outer",
        id="js-block-after-a-nested-sibling-function",
    ),
    pytest.param(
        ["function outer() {", "  for (const i of xs) {", "    old();", "  }", "}"],
        2,
        "outer",
        id="js-for-block",
    ),
    pytest.param(
        ["function outer() {", "  while (more()) {", "    old();", "  }", "}"],
        2,
        "outer",
        id="js-while-block",
    ),
    pytest.param(
        ["function outer() {", "  switch (kind) {", "    old();", "  }", "}"],
        2,
        "outer",
        id="js-switch-block",
    ),
    pytest.param(
        [
            "function outer() {",
            "  try {",
            "    run();",
            "  } catch (error) {",
            "    old();",
            "  }",
            "}",
        ],
        4,
        "outer",
        id="js-catch-block",
    ),
    pytest.param(
        ["export const price = (total: number): number => {", "  old();", "};"],
        1,
        "price",
        id="ts-exported-typed-arrow",
    ),
    pytest.param(
        ["class Cart {", "  price(total: number): number {", "    old();", "  }", "}"],
        2,
        "price",
        id="ts-typed-method",
    ),
    pytest.param(
        ["export default function price(total) {", "  old();", "}"],
        1,
        "price",
        id="js-export-default-function",
    ),
    pytest.param(
        ["export default async function price(total) {", "  old();", "}"],
        1,
        "price",
        id="js-export-default-async-function",
    ),
    pytest.param(
        ["class Cart {", "  static price(total) {", "    old();", "  }", "}"],
        2,
        "price",
        id="js-static-method",
    ),
    pytest.param(
        ["class Cart {", "  get total() {", "    old();", "  }", "}"],
        2,
        "total",
        id="js-getter",
    ),
    pytest.param(
        ["class Cart {", "  set total(value) {", "    old();", "  }", "}"],
        2,
        "total",
        id="js-setter",
    ),
    pytest.param(
        ["function* price(total) {", "  old();", "}"],
        1,
        "price",
        id="js-generator-function",
    ),
    pytest.param(
        ["def price(total):", "\told()"],
        1,
        "price",
        id="python-tab-indented-body",
    ),
    pytest.param(
        ["class A:", "\tdef m(self):", "\t\told()"],
        2,
        "m",
        id="python-tab-indented-method",
    ),
    pytest.param(
        [
            'describe("suite", () => {',
            '  it("adds", () => {',
            "    expect(",
            "      result,",
            "    ).toEqual({",
            "      total: 3,",
            "    });",
            "  });",
            "});",
        ],
        5,
        None,
        id="js-chained-call-closer-is-not-a-signature",
    ),
    pytest.param(
        [
            "function outer() {",
            "  fetchData(",
            "    url,",
            "  ).then((r) => {",
            "    old();",
            "  });",
            "}",
        ],
        4,
        "outer",
        id="js-chained-then-after-a-multi-line-call",
    ),
    pytest.param(
        [
            "export const Button = ({",
            "  title,",
            "  body,",
            "}: Props) => {",
            "  old();",
            "};",
        ],
        4,
        "Button",
        id="ts-destructured-arrow-opener",
    ),
    pytest.param(
        [
            "class Loader {",
            "  async load({",
            "    id,",
            "  }) {",
            "    old();",
            "  }",
            "}",
        ],
        4,
        "load",
        id="js-destructured-method-opener",
    ),
    pytest.param(
        ["class A {", "  pick([", "    a,", "  ]) {", "    old();", "  }", "}"],
        4,
        "pick",
        id="js-array-destructured-method-opener",
    ),
    pytest.param(
        [
            "const Button = ({",
            "  label,",
            "}: {",
            "  label: string;",
            "}) => {",
            "  old();",
            "};",
        ],
        5,
        "Button",
        id="ts-inline-object-type-closer",
    ),
    pytest.param(
        [
            "class Loader {",
            "  async load({",
            "    a,",
            "  } = {}) {",
            "    old();",
            "  }",
            "}",
        ],
        4,
        "load",
        id="js-destructuring-default-closer",
    ),
    pytest.param(
        [
            "class Loader {",
            "  async load({",
            "    a,",
            "  } = {",
            "    a: 1,",
            "  }) {",
            "    old();",
            "  }",
            "}",
        ],
        6,
        "load",
        id="js-multi-line-destructuring-default-closer",
    ),
    pytest.param(
        [
            "function outer() {",
            "  run({",
            "    a,",
            "  }).then(() => {",
            "    old();",
            "  });",
            "}",
        ],
        4,
        "outer",
        id="js-chained-then-after-an-object-argument",
    ),
    pytest.param(
        [
            "describe('suite', () => {",
            "  test('handles x', {",
            "    timeout: 5000,",
            "  }, async () => {",
            "    changed();",
            "  });",
            "});",
        ],
        4,
        None,
        id="js-call-with-options-then-callback-is-not-a-definition",
    ),
    pytest.param(
        ["register({", "  a,", "}, (req, res) => {", "  changed();", "});"],
        3,
        None,
        id="js-call-with-object-then-arrow-callback-is-not-a-definition",
    ),
    pytest.param(
        [
            "class Widget {",
            "  render({",
            "    a,",
            "  } = getDefaults()) {",
            "    changed();",
            "  }",
            "}",
        ],
        4,
        "render",
        id="js-destructuring-default-with-a-call",
    ),
    pytest.param(
        [
            "const Button = ({",
            "  cb,",
            "}: { cb: () => void }) => {",
            "  changed();",
            "};",
        ],
        3,
        "Button",
        id="ts-inline-type-with-a-function-member",
    ),
]

NOT_DEFINITION_LINES = [
    "function_map(x);",
    "functionName(x);",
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
        old_source = (
            "function zeta() {\n  one();\n  two();\n  three();\n}\n"
            "function mid() {\n  one();\n}\n"
            "function alpha() {\n  one();\n}\n"
            "function beta() {\n  one();\n}\n"
        )
        new_source = (
            "function zeta() {\n  uno();\n  two();\n  tres();\n}\n"
            "function mid() {\n  uno();\n}\n"
            "function alpha() {\n  uno();\n}\n"
            "function beta() {\n  uno();\n}\n"
        )
        repo = _make_repo(tmp_path, {"lib.js": old_source})
        _write(repo, "lib.js", new_source)

        assert [entry["symbol"] for entry in _callers(repo)] == [
            "alpha",
            "beta",
            "mid",
            "zeta",
        ]

    def test_call_site_lists_both_names_when_a_definition_is_renamed(self, tmp_path):
        repo = _price_repo(tmp_path)
        _write(repo, "pricing.js", PRICE_JS.replace("price", "cost"))

        by_symbol = {entry["symbol"]: entry for entry in _callers(repo)}
        assert set(by_symbol) == {"price", "cost"}
        assert len(by_symbol["price"]["sites"]) == 2
        assert by_symbol["cost"]["sites"] == []

    def test_call_site_batched_hits_go_only_to_the_symbols_they_name_as_whole_words(
        self, tmp_path
    ):
        lib = "function price(a) {\n  old();\n}\nfunction cost(a) {\n  old();\n}\n"
        uses = (
            "const t = price(1) + cost(2);\n"
            "const v = cost(4);\n"
            "const w = priceless(5) + cost(6);\n"
            "const x = my_price(7) + cost(8);\n"
        )
        repo = _make_repo(tmp_path, {"lib.js": lib, "use.js": uses})
        _write(repo, "lib.js", lib.replace("old();", "next();"))

        lines_by_symbol = {
            entry["symbol"]: [site["line"] for site in entry["sites"]]
            for entry in _callers(repo)
        }
        assert lines_by_symbol == {"cost": [1, 2, 3, 4], "price": [1]}

    @pytest.mark.parametrize(
        ("pricing_path", "caller_path"),
        [("my pricing.js", "my caller.js"), ("café.js", "café caller.js")],
        ids=["spaces", "non-ascii"],
    )
    def test_call_site_paths_are_reported_exactly(
        self, tmp_path, pricing_path, caller_path
    ):
        repo = _make_repo(
            tmp_path, {pricing_path: GUARDED_PRICE_JS, caller_path: CALLER_A}
        )
        _write(repo, pricing_path, PRICE_JS)

        focus = _focus(repo)

        assert [hunk["file"] for hunk in focus["removed"]] == [pricing_path]
        [entry] = focus["callers"]
        assert [site["file"] for site in entry["sites"]] == [caller_path]

    def test_call_site_of_a_dollar_prefixed_symbol_matches_whole_words_only(
        self, tmp_path
    ):
        lib = "function $price(a) {\n  old();\n}\n"
        uses = "$price(1);\nconst b = x$price(2);\nconst c = $price_old(3);\n"
        repo = _make_repo(tmp_path, {"lib.js": lib, "use.js": uses})
        _write(repo, "lib.js", lib.replace("old();", "next();"))

        [entry] = _callers(repo)
        assert entry["symbol"] == "$price"
        assert [site["line"] for site in entry["sites"]] == [1]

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

    def test_truncation_cap_is_false_for_exactly_the_maximum_call_sites(self, tmp_path):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL
        assert maximum > 0

        entry = self._focus_with_callers(tmp_path, maximum)

        assert len(entry["sites"]) == maximum
        assert entry["truncated"] is False

    def test_truncation_cap_keeps_the_first_maximum_sites_when_one_more_exists(
        self, tmp_path
    ):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL
        assert maximum > 0

        entry = self._focus_with_callers(tmp_path, maximum + 1)

        assert [site["file"] for site in entry["sites"]] == [
            f"callers/c{n:03d}.js" for n in range(maximum)
        ]
        assert entry["truncated"] is True

    def test_truncation_cap_ignores_a_hit_the_diff_added_when_counting(self, tmp_path):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL
        assert maximum > 0
        recursive = PRICE_JS_NEW_SIGNATURE.replace(
            "  return total * 2;", "  return price(total - 1, rate) * 2;"
        )

        entry = self._focus_with_callers(tmp_path, maximum, new_pricing=recursive)

        assert len(entry["sites"]) == maximum
        assert entry["truncated"] is False

    def test_truncation_cap_of_one_symbol_does_not_cut_another_symbols_sites(
        self, tmp_path
    ):
        maximum = change_focus.MAX_CALL_SITES_PER_SYMBOL
        assert maximum > 0
        lib = "function price(a) {\n  old();\n}\nfunction cost(a) {\n  old();\n}\n"
        files = {"lib.js": lib}
        files.update({f"a/p{n:03d}.js": f"price({n});\n" for n in range(maximum + 5)})
        files.update({f"z/d{n}.js": f"cost({n});\n" for n in range(2)})
        repo = _make_repo(tmp_path, files)
        _write(repo, "lib.js", lib.replace("old();", "next();"))

        by_symbol = {entry["symbol"]: entry for entry in _callers(repo)}

        assert by_symbol["price"]["truncated"] is True
        assert len(by_symbol["price"]["sites"]) == maximum
        assert [site["file"] for site in by_symbol["cost"]["sites"]] == [
            "z/d0.js",
            "z/d1.js",
        ]
        assert by_symbol["cost"]["truncated"] is False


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
            PRICING_WITHOUT_GUARD,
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
    "symbolsTruncated": False,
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
            pytest.param(
                True, f"{FORK_POINT}...", id="committed-three-dot-empty-right"
            ),
            pytest.param(True, f"{FORK_POINT}..", id="committed-two-dot-empty-right"),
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

        assert _focus(repo) == {
            "removed": [],
            "callers": [],
            "unclassified": [],
            "symbolsTruncated": False,
        }

    def test_submodule_added_in_a_commit_has_no_entry_for_the_gitlink(self, tmp_path):
        origin = _make_repo(tmp_path, {"lib.txt": "one\n"}, directory="origin")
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

        focus = _focus(repo, "HEAD~1")

        entries = [*focus["removed"], *focus["unclassified"]]
        assert "vendor" not in [entry["file"] for entry in entries]


class TestDiffMarkers:
    def test_guard_removed_lines_that_look_like_diff_markers_are_listed_exactly(
        self, tmp_path
    ):
        source = "def f():\n    keep()\n    first()\n-- second\n    last()\n"
        repo = _make_repo(tmp_path, {"f.py": source})
        _write(repo, "f.py", "def f():\n    keep()\n++ third\n    last()\n")

        [hunk] = _focus(repo)["removed"]
        assert hunk["lines"] == ["    first()", "-- second"]


TWO_HUNK_PRICE_JS = (
    "function price(total) {\n"
    '  if (total < 0) throw new RangeError("negative");\n'
    "  const base = total * 2;\n"
    "  const tax = base * 0.1;\n"
    '  if (base > 1e9) throw new RangeError("huge");\n'
    "  return base + tax;\n"
    "}\n"
)
TWO_HUNK_PRICE_JS_UNGUARDED = (
    "function price(total) {\n"
    "  const base = total * 2;\n"
    "  const tax = base * 0.1;\n"
    "  return base + tax;\n"
    "}\n"
)
RENAMED_JS_PADDING = "".join(
    f"function pad{n}() {{\n  return {n};\n}}\n" for n in range(20)
)


class TestDiffConfigHardening:
    @pytest.mark.parametrize(
        ("key", "value", "run_from", "attributes"),
        [
            ("diff.noprefix", "true", "", ""),
            ("diff.mnemonicPrefix", "true", "", ""),
            ("diff.relative", "true", "sub", ""),
            ("core.quotePath", "true", "", ""),
            ("diff.renames", "false", "", ""),
            ("diff.interHunkContext", "3", "", ""),
            ("color.diff", "always", "", ""),
            ("color.ui", "always", "", ""),
            ("diff.external", "false", "", ""),
            ("diff.up.textconv", "tr a-z A-Z", "", "*.js diff=up\n"),
        ],
    )
    def test_diff_config_does_not_change_the_focus_list(
        self, tmp_path, key, value, run_from, attributes
    ):
        repo = _make_repo(
            tmp_path,
            {
                "pricing.js": TWO_HUNK_PRICE_JS,
                "old_name.js": RENAMED_JS_PADDING
                + TWO_HUNK_PRICE_JS.replace("price", "p2"),
                "café.js": TWO_HUNK_PRICE_JS.replace("price", "cafe"),
                "sub/keep.txt": "kept\n",
            },
        )
        _write(repo, "pricing.js", TWO_HUNK_PRICE_JS_UNGUARDED)
        _git(repo, "mv", "old_name.js", "new_name.js")
        _write(
            repo,
            "new_name.js",
            RENAMED_JS_PADDING + TWO_HUNK_PRICE_JS_UNGUARDED.replace("price", "p2"),
        )
        _write(repo, "café.js", TWO_HUNK_PRICE_JS_UNGUARDED.replace("price", "cafe"))
        baseline = _focus(repo)
        assert sorted(hunk["file"] for hunk in baseline["removed"]) == [
            "café.js",
            "café.js",
            "new_name.js",
            "new_name.js",
            "pricing.js",
            "pricing.js",
        ]
        _git(repo, "config", key, value)
        if attributes:
            _write(repo, ".gitattributes", attributes)

        result = _run(repo / run_from, "--base", "HEAD")

        assert result.returncode == EXIT_OK, result.stderr
        assert json.loads(result.stdout) == baseline


class TestSymlink:
    def test_new_side_does_not_follow_a_symlink_out_of_the_repository(self, tmp_path):
        outside = tmp_path / "outside.js"
        outside.write_text("function secret() {\n  leak();\n}\n")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "link.js").symlink_to(outside)
        change = change_focus.FileChange(new_path="link.js")

        assert change_focus._read_new_side(str(repo), change, {}) == []

    def test_new_side_does_not_follow_a_symlinked_directory_out_of_the_repository(
        self, tmp_path
    ):
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "a.js").write_text("function secret() {}\n")
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / "dir").symlink_to(outside, target_is_directory=True)
        change = change_focus.FileChange(new_path="dir/a.js")

        assert change_focus._read_new_side(str(repo), change, {}) == []


class TestInProcess:
    @pytest.fixture
    def hermetic_environment(self, monkeypatch):
        for name in [n for n in os.environ if n.startswith("GIT_")]:
            monkeypatch.delenv(name)
        for name, value in GIT_ENV.items():
            if name.startswith("GIT_"):
                monkeypatch.setenv(name, value)

    @pytest.mark.parametrize(
        "failure",
        [subprocess.TimeoutExpired(cmd="git", timeout=1), FileNotFoundError("git")],
        ids=["timeout", "launch-failure"],
    )
    def test_git_error_when_the_diff_cannot_run_exits_2_naming_the_diff(
        self, tmp_path, monkeypatch, capsys, hermetic_environment, failure
    ):
        repo = _make_repo(tmp_path, {"a.py": "x = 1\n"})
        monkeypatch.chdir(repo)

        def fail(*args, **kwargs):
            raise failure

        monkeypatch.setattr(change_focus, "run_safe_git_diff", fail)

        assert change_focus.main(["--base", "HEAD"]) == EXIT_ERROR
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith("change_focus: git diff:")

    def test_git_error_when_a_git_call_times_out_exits_2_naming_the_command(
        self, monkeypatch, capsys
    ):
        def time_out(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="git", timeout=1)

        monkeypatch.setattr(change_focus.subprocess, "run", time_out)

        assert change_focus.main(["--base", "HEAD"]) == EXIT_ERROR
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.startswith("change_focus: git rev-parse:")

    def test_blob_reads_use_one_cat_file_process_for_every_changed_file(
        self, tmp_path, monkeypatch, hermetic_environment
    ):
        files = {f"f{n}.py": PRICING_WITH_GUARD for n in range(4)}
        repo = _make_repo(tmp_path, files)
        for name in files:
            _write(repo, name, PRICING_WITHOUT_GUARD)
        monkeypatch.chdir(repo)
        cat_file_calls = []
        real_run = subprocess.run

        def spy(argv, *args, **kwargs):
            if "cat-file" in argv:
                cat_file_calls.append(argv)
            return real_run(argv, *args, **kwargs)

        monkeypatch.setattr(change_focus.subprocess, "run", spy)

        focus = change_focus.collect_focus(str(repo), "HEAD")

        assert len(focus["removed"]) == len(files)
        assert len(cat_file_calls) == 1


class TestBlobRelease:
    @pytest.fixture
    def hermetic_environment(self, monkeypatch):
        for name in [n for n in os.environ if n.startswith("GIT_")]:
            monkeypatch.delenv(name)
        for name, value in GIT_ENV.items():
            if name.startswith("GIT_"):
                monkeypatch.setenv(name, value)

    def test_blob_content_is_released_once_its_file_is_classified(
        self, tmp_path, monkeypatch, hermetic_environment
    ):
        files = {
            f"f{n}.py": f"def fn_{n}():\n    keep()\n    guard_{n}()\n"
            for n in range(3)
        }
        repo = _make_repo(tmp_path, files)
        for name, source in files.items():
            _write(repo, name, source.replace(f"    guard_{name[1]}()\n", ""))
        monkeypatch.chdir(repo)
        held_blobs = []
        real_classify = change_focus._classify_file

        def spy(root, change, blobs):
            held_blobs.append(len(blobs))
            return real_classify(root, change, blobs)

        monkeypatch.setattr(change_focus, "_classify_file", spy)

        focus = change_focus.collect_focus(str(repo), "HEAD")

        assert len(focus["removed"]) == len(files)
        assert held_blobs == [3, 2, 1]
