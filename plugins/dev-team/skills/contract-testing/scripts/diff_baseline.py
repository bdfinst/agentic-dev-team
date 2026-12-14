#!/usr/bin/env python3
"""Pick the baseline spec of the provider diff from the release tags.

    diff_baseline.py --spec <path> --diff-command '<template>'
                     [--repo <dir>] [--baseline <tag>] [--baseline-out <path>]

`--spec` is the path of the spec file, relative to the repository root. The
script uses it in its normal form: `./a/../openapi.json` is `openapi.json`.
`--repo` must be the repository root, not a directory below it. Every path that
the script prints starts with `--repo` as given, so for a diff command that runs
in a container, such as the `cli` stack, pass `--repo` as a path relative to the
directory that the container mounts. `--baseline-out` must not be the working
spec.
`--diff-command` is the diff command of the stack, with the `<baseline-spec>`
and `<spec>` placeholders of references/rest/diff-tests.md. The command never
runs: the script prints it. It reads git and writes no file.

The baseline is the tag with the highest version among the tags whose commit
holds the spec. A version is a dotted number with at least two parts and an
optional `v`, such as `v1.10` or `2.0.1`. A tag with any other name, such as
`latest` or `v1.2.0-rc1`, is never chosen. `--baseline` names one tag instead,
with any name. The script never falls back to the latest commit. The script
reads each tag as `refs/tags/<tag>`, so a tag name never means a branch or
`HEAD`, and a name that starts with `-` is never an option.

The script prints one JSON object. These keys are always present:

    status         one of the statuses below
    tag            the baseline tag, else null
    message        what happened, in one sentence
    baselineSpec   the path of the baseline copy, or `<baseline-spec>` when
                   there is no baseline
    extractCommand the command that writes the baseline copy, else null
    diffCommand    the `--diff-command` with both placeholders filled in, or
                   with `<baseline-spec>` left as it is when there is no
                   baseline; null when the run stops
    fetchCommand   the command that fetches the tags, else null
    cause          why the baseline spec cannot be parsed, else null
    nextCommand    the command to run after a parse failure, else null

    selected             the highest-version tag that holds the spec
    override             the tag of `--baseline`
    none-contain-spec    tags exist and none holds the spec
    no-version-tag       a tag holds the spec, but no such tag has a version name;
                         name one with `--baseline`
    tags-unavailable     the repository has no tag; `fetchCommand` fetches them
    override-not-found   `--baseline` names no tag
    override-lacks-spec  the tag of `--baseline` does not hold the spec
    baseline-unparsable  the baseline spec cannot be parsed

Exit 0 when the status is `selected`, `override`, `none-contain-spec`,
`no-version-tag`, or `tags-unavailable`. Exit 1 for the other statuses: the run stops and prints no
diff command. Exit 2 means a usage fault, with nothing on stdout: a value that
holds a control character or text that a pipeline expands (the rules of
pipeline_commands.py), a `--repo`, `--spec`, or `--baseline-out` that begins with
`-` or holds `<` or `>`, a spec path outside the repository or the repository
itself, a `--baseline-out` that is the working spec under any name, or a
directory that is not the root of a git repository. The parse check reads JSON text. For a YAML spec it
checks only that the text is not empty, because a YAML parser is not part of the
standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum

from git_env import git_env
from pipeline_commands import check_value

EXIT_STOP = 1
EXIT_FAULT = 2
BASELINE_PLACEHOLDER = "<baseline-spec>"
SPEC_PLACEHOLDER = "<spec>"
#: Two or more dotted numbers with an optional `v`. ASCII digits only.
VERSION = re.compile(r"v?([0-9]+(?:\.[0-9]+)+)")
QUOTES = ("'", '"', "`")
# Shell forms whose quoting the check does not model, so it refuses them.
SHELL_QUOTE_FORMS = ("$'", '$"', "$(", "#")
PLACEHOLDER = re.compile(
    "|".join(re.escape(text) for text in (BASELINE_PLACEHOLDER, SPEC_PLACEHOLDER))
)


class Status(str, Enum):
    SELECTED = "selected"
    OVERRIDE = "override"
    NONE_CONTAIN = "none-contain-spec"
    NO_VERSION_TAG = "no-version-tag"
    NO_TAGS = "tags-unavailable"
    OVERRIDE_NOT_FOUND = "override-not-found"
    OVERRIDE_LACKS_SPEC = "override-lacks-spec"
    UNPARSABLE = "baseline-unparsable"


STOPPED = (
    Status.OVERRIDE_NOT_FOUND,
    Status.OVERRIDE_LACKS_SPEC,
    Status.UNPARSABLE,
)


@dataclass(frozen=True)
class Selection:
    status: Status
    tag: str | None


def _version_key(tag: str) -> tuple[int, ...] | None:
    """The version of `tag` as numbers, or `None` when the name is not a version.
    Trailing zeros are dropped, so `v1.0` and `v1.0.0` rank the same."""
    found = VERSION.fullmatch(tag)
    if found is None:
        return None
    parts = [int(part) for part in found.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def select_baseline(
    tags_with_contains: list[tuple[str, bool]], override: str | None = None
) -> Selection:
    """The baseline among `(tag, holds_spec)` pairs.

    With `override`, only that tag counts, and the highest version never takes
    its place. Otherwise the tag with the highest version among the tags that
    hold the spec wins, and a tag whose name is not a version is ignored."""
    holds = dict(tags_with_contains)
    if override is not None:
        if override not in holds:
            return Selection(Status.OVERRIDE_NOT_FOUND, None)
        status = Status.OVERRIDE if holds[override] else Status.OVERRIDE_LACKS_SPEC
        return Selection(status, override)
    if not holds:
        return Selection(Status.NO_TAGS, None)
    candidates = [
        tag for tag, has_spec in holds.items() if has_spec and _version_key(tag)
    ]
    if not candidates:
        any_holder = any(holds.values())
        return Selection(
            Status.NO_VERSION_TAG if any_holder else Status.NONE_CONTAIN, None
        )
    return Selection(
        Status.SELECTED, max(candidates, key=lambda t: (_version_key(t), t))
    )


def _git(repo: str, *args: str, stdin: str | None = None) -> str:
    """The stdout of `git -C <repo> <args>`. Raises `ValueError` when git fails."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, *args],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=git_env(),
            check=False,
        )
    except OSError as fault:
        raise ValueError(f"cannot run git: {fault}") from fault
    if done.returncode:
        raise ValueError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _tag_object(tag: str, spec: str) -> str:
    """The git name of the file at `spec` in `tag`. The `refs/tags/` prefix keeps
    a tag from meaning a branch, `HEAD`, or an option."""
    return f"refs/tags/{tag}:{spec}"


def _holds_spec(repo: str, tags: list[str], spec: str) -> list[tuple[str, bool]]:
    """Each tag with whether its commit holds a file at `spec`. One git process
    answers for every tag."""
    if not tags:
        return []
    names = [_tag_object(tag, spec) for tag in tags]
    lines = _git(
        repo,
        "cat-file",
        "--batch-check=%(objecttype)",
        stdin="\n".join(names) + "\n",
    )
    answers = lines.split("\n")[:-1]
    return [(tag, answer == "blob") for tag, answer in zip(tags, answers, strict=True)]


def _parse_cause(spec: str, text: str) -> str | None:
    """Why `text` cannot be the baseline spec, else `None`."""
    if not text.strip():
        return "the baseline spec is empty"
    if spec.lower().endswith(".json"):
        try:
            document = json.loads(text)
        except ValueError as fault:
            return f"the baseline spec is not valid JSON: {fault}"
        if not isinstance(document, dict):
            return "the baseline spec is not a JSON object"
    return None


def _check_spec_path(spec: str) -> str:
    """`spec` in its normal form. Raises `ValueError` for a path that is not a
    file inside the repository."""
    normal = posixpath.normpath(spec)
    if (
        posixpath.isabs(spec)
        or ".." in normal.split("/")
        or spec.endswith("/")
        or normal == "."
    ):
        raise ValueError(
            f"{spec!a}: the spec path must be a file inside the repository"
        )
    return normal


def _check_path_value(name: str, value: str) -> None:
    """Raises `ValueError` for a path that the diff tool would read as an
    option, or that holds text that a placeholder fill could take for a
    placeholder."""
    if value.startswith("-"):
        raise ValueError(
            f"{value!a}: {name} begins with `-`, so the tool reads it as an option"
        )
    if "<" in value or ">" in value:
        raise ValueError(f"{value!a}: {name} holds `<` or `>`, as a placeholder does")


def _fill(template: str, spec_word: str, baseline_word: str | None) -> str:
    """`template` with each placeholder replaced in one pass, so a filled value
    is never read as a placeholder. `<baseline-spec>` stays when
    `baseline_word` is `None`."""
    words = {SPEC_PLACEHOLDER: spec_word, BASELINE_PLACEHOLDER: baseline_word}
    return PLACEHOLDER.sub(lambda m: words[m.group(0)] or m.group(0), template)


def _quote_at(template: str, index: int) -> str | None:
    """The quote mark that is open at `index` of `template`, else `None`. A
    backslash escapes the next character outside single quotes, as in a shell."""
    open_quote = None
    position = 0
    while position < index:
        char = template[position]
        if open_quote is None and char == "\\":
            position += 1
        elif open_quote is None and char in QUOTES:
            open_quote = char
        elif open_quote == char:
            open_quote = None
        elif open_quote == '"' and char == "\\":
            position += 1
        position += 1
    return open_quote


def _check_template(template: str) -> None:
    """Raises `ValueError` when a placeholder of `template` sits inside a quoted
    span. The fill quotes each value itself, so a value that needs quoting would
    close the quote that the template opened, however far the placeholder is
    from the quote mark."""
    for token in SHELL_QUOTE_FORMS:
        if token in template:
            raise ValueError(
                f"the diff command holds {token!r}; write a plain command, "
                "as the fill quotes each value itself"
            )
    for match in PLACEHOLDER.finditer(template):
        if _quote_at(template, match.start()) is not None:
            raise ValueError(
                f"{match.group(0)} sits inside a quoted span of the diff command; "
                "write the placeholder bare, as the fill quotes the value"
            )


def _quote(*values: str) -> list[str]:
    """Each value as one shell word. Raises `ValueError` for an unsafe value."""
    for value in values:
        check_value(value)
    return [shlex.quote(value) for value in values]


def _is_same_file(path: str, other: str) -> bool:
    """Whether `path` and `other` name one file, through a link, a hard link, or
    a case-insensitive file system."""
    if os.path.realpath(path) == os.path.realpath(other):
        return True
    return (
        os.path.exists(path) and os.path.exists(other) and os.path.samefile(path, other)
    )


def _report(status: Status, tag: str | None, message: str, **extra: str | None) -> dict:
    keys = (
        "baselineSpec",
        "extractCommand",
        "diffCommand",
        "fetchCommand",
        "cause",
        "nextCommand",
    )
    base = {key: None for key in keys} | {"baselineSpec": BASELINE_PLACEHOLDER}
    return {"status": status.value, "tag": tag, "message": message} | base | extra


def _fetch_command(repo: str, shallow: bool) -> str:
    (where,) = _quote(repo)
    flags = "--tags --unshallow" if shallow else "--tags"
    return f"git -C {where} fetch {flags}"


def _check_repo_root(repo: str) -> None:
    """Raises `ValueError` unless `repo` is the root of its repository. A path
    in a tag is relative to the root, so a directory below it would mislead."""
    if _git(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError(f"{repo!a}: --repo must be the repository root")


def _check_inputs(
    repo: str, spec: str, override: str | None, baseline_out: str | None
) -> tuple[str, str, str]:
    """The normal `spec`, the `baseline_out` with its default, and the working
    spec path. Raises `ValueError` for a usage fault."""
    spec = _check_spec_path(spec)
    baseline_out = baseline_out or f"baseline-{posixpath.basename(spec)}"
    values = [repo, spec, baseline_out] + ([override] if override is not None else [])
    _quote(*values)
    for name, value in (
        ("--repo", repo),
        ("--spec", spec),
        ("--baseline-out", baseline_out),
    ):
        _check_path_value(name, value)
    working_spec = posixpath.normpath(posixpath.join(repo, spec))
    if os.path.islink(baseline_out):
        raise ValueError(
            f"{baseline_out!a}: --baseline-out is a symbolic link; name a real file"
        )
    if _is_same_file(baseline_out, working_spec):
        raise ValueError(f"{baseline_out!a}: --baseline-out is the working spec")
    return spec, baseline_out, working_spec


def _without_baseline(
    chosen: Selection,
    spec: str,
    override: str | None,
    placeholder_command: str,
    fetch: str | None,
) -> dict | None:
    """The report of a run that selects no baseline tag, else `None`."""
    match chosen.status:
        case Status.OVERRIDE_NOT_FOUND:
            return _report(
                chosen.status,
                None,
                f"the tag {override!a} named by --baseline was not found; "
                "no diff command is printed",
                fetchCommand=fetch,
            )
        case Status.NO_TAGS:
            return _report(
                chosen.status,
                None,
                "tags are unavailable: the repository has no tag. Fetch the tags, "
                "then run this again. The diff command has no baseline",
                diffCommand=placeholder_command,
                fetchCommand=fetch,
            )
        case Status.NO_VERSION_TAG:
            return _report(
                chosen.status,
                None,
                f"a tag contains {spec!a}, but no such tag has a version name, "
                "such as v1.2. Name the baseline tag with --baseline. "
                "The diff command has no baseline",
                diffCommand=placeholder_command,
            )
        case Status.NONE_CONTAIN:
            return _report(
                chosen.status,
                None,
                f"no tag contains {spec!a}. The diff command has no baseline",
                diffCommand=placeholder_command,
            )
    return None


def _with_baseline(
    chosen: Selection,
    repo: str,
    spec: str,
    diff_command: str,
    baseline_out: str,
    spec_word: str,
) -> dict:
    """The report of a run that selects a baseline tag."""
    tag = chosen.tag or ""
    if chosen.status is Status.OVERRIDE_LACKS_SPEC:
        return _report(
            chosen.status,
            tag,
            f"the baseline tag {tag!a} does not contain {spec!a}; no diff command is printed",
        )
    tag_word, spec_in_tag, repo_word, out_word = _quote(
        tag, _tag_object(tag, spec), repo, baseline_out
    )
    extract = f"git -C {repo_word} cat-file blob {spec_in_tag} > {out_word}"
    cause = _parse_cause(spec, _git(repo, "cat-file", "blob", _tag_object(tag, spec)))
    if cause:
        return _report(
            Status.UNPARSABLE,
            tag,
            f"stopped: the baseline spec in tag {tag!a} cannot be parsed: {cause}. "
            "Inspect the file with the next command, then name another tag "
            "with --baseline",
            cause=cause,
            nextCommand=f"git -C {repo_word} cat-file blob {spec_in_tag}",
        )
    return _report(
        chosen.status,
        tag,
        f"the baseline is tag {tag_word}",
        baselineSpec=baseline_out,
        extractCommand=extract,
        diffCommand=_fill(diff_command, spec_word, out_word),
    )


def resolve(
    repo: str,
    spec: str,
    override: str | None,
    diff_command: str,
    baseline_out: str | None,
) -> dict:
    """The report of one run. Raises `ValueError` for a usage fault."""
    spec, baseline_out, working_spec = _check_inputs(repo, spec, override, baseline_out)
    _check_template(diff_command)
    tags = [tag for tag in _git(repo, "tag", "--list").split("\n") if tag]
    _check_repo_root(repo)
    shallow = _git(repo, "rev-parse", "--is-shallow-repository").strip() == "true"
    chosen = select_baseline(_holds_spec(repo, tags, spec), override)
    (spec_word,) = _quote(working_spec)
    placeholder_command = _fill(diff_command, spec_word, None)
    fetch = None if tags else _fetch_command(repo, shallow)
    stopped = _without_baseline(chosen, spec, override, placeholder_command, fetch)
    if stopped is not None:
        return stopped
    return _with_baseline(chosen, repo, spec, diff_command, baseline_out, spec_word)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
    parser.add_argument("--spec", required=True, help="spec path, relative to the repo")
    parser.add_argument(
        "--diff-command", required=True, help="diff command with its placeholders"
    )
    parser.add_argument("--repo", default=".", help="repository directory")
    parser.add_argument("--baseline", help="use this tag as the baseline")
    parser.add_argument(
        "--baseline-out", help="path of the baseline copy (default: baseline-<name>)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = resolve(
            args.repo, args.spec, args.baseline, args.diff_command, args.baseline_out
        )
    except ValueError as fault:
        print(f"diff_baseline.py: {fault}", file=sys.stderr)
        return EXIT_FAULT
    print(json.dumps(report))
    return EXIT_STOP if Status(report["status"]) in STOPPED else 0


if __name__ == "__main__":
    sys.exit(main())
