"""Turn a /refine-spec argument into sources, or refuse it with a fix.

`--args-file F --work-dir D` reads the argument text from `F`, decides what
each token is, and writes the sources manifest and source texts to `D`
through `workdir.write_sources`. When any token is unusable, it prints every
reason to stderr, writes nothing, and exits 2, so no review starts on a
partial spec. An argument whose unquoted words already refuse it does not
expand its directories, so their contents are not checked until the words
are fixed.

`--check-loaded D` runs after the PDF and issue texts are loaded. It exits 2
and reports every source whose text is missing or blank, each with a cause
and a remedy, so no review starts on a source with nothing to review.

Only double quotes group words. Apostrophes, single quotes, and backslashes
are literal. The argument text reaches this script only through the file
`F`, never through a shell command line.
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import fetch_issue
import workdir
from fetch_issue import has_text

EXIT_REFUSED = 2

COMMAND = "/refine-spec"
INLINE_LABEL = "inline"
SLUG_HINT_WORDS = 8

SUGGESTION_SCAN_LIMIT = 2000

SHAPE_PATH = "path-like"
SHAPE_URL = "URL-like"
SHAPE_PROSE = "prose"

_URL_PREFIXES = ("http://", "https://")
_GITHUB_HOST = fetch_issue.GH_HOSTNAME
_DOUBLE_QUOTE = '"'
_HOME_PREFIX = "~/"
_ISSUE_URL_FORM = f"https://{_GITHUB_HOST}/<owner>/<repo>/issues/<number>"
_ISSUE_PATH_SEGMENTS = 4
_ISSUES_SEGMENT = 2
_EXTENSION_TAIL = re.compile(r"[A-Za-z][A-Za-z0-9]{0,6}")
_DRIVE_PREFIX = re.compile(r"[A-Za-z]:[\\/]")

KIND_INLINE = "inline"
KIND_FILE = "file"
KIND_ISSUE = "issue"
LOAD_NONE = "none"
LOAD_PDF = "pdf"
LOAD_ISSUE = "issue"

FEATURE_EXTENSION = ".feature"
# Supported file extension -> the manifest `load` for it.
_EXTENSION_LOADS = {
    ".md": LOAD_NONE,
    ".txt": LOAD_NONE,
    ".pdf": LOAD_PDF,
    FEATURE_EXTENSION: LOAD_NONE,
}
_CONVERSION_REMEDY = "convert it to Markdown, text, or PDF"

_USAGE_EXAMPLES = (
    f'{COMMAND} "Users can export their orders to CSV"',
    f"{COMMAND} specs/export.md",
    f"{COMMAND} features",
    f"{COMMAND} https://github.com/owner/repo/issues/42",
)


@dataclass(frozen=True)
class Token:
    """One whitespace-separated or double-quoted piece of the argument."""

    raw: str  # as typed, quotes included
    text: str  # without the surrounding double quotes
    quoted: bool


@dataclass(frozen=True)
class SpecInput:
    """One source: `text` is None when a later step loads it (`load`)."""

    kind: str
    label: str
    load: str
    text: str | None

    def __post_init__(self) -> None:
        if self.kind not in workdir.SOURCE_KINDS:
            raise ValueError(f"unknown source kind {self.kind}")
        if self.load not in workdir.SOURCE_LOADS:
            raise ValueError(f"unknown load {self.load}")
        if (self.text is None) == (self.load == LOAD_NONE):
            raise ValueError("text is given exactly when the source needs no loading")


@dataclass
class Classification:
    inputs: list[SpecInput] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    slug_hint: str = ""
    rerun: str = ""

    def numbered(self) -> list[tuple[str, SpecInput]]:
        """The inputs with their source ids, S1, S2, ... in order."""
        return [(f"S{n}", item) for n, item in enumerate(self.inputs, start=1)]

    def manifest(self) -> dict:
        sources = []
        for source_id, item in self.numbered():
            sources.append(
                {
                    "id": source_id,
                    "kind": item.kind,
                    "label": item.label,
                    "text_path": f"{workdir.SOURCES_DIR}/{source_id}.txt",
                    "load": item.load,
                }
            )
        return {"slug_hint": self.slug_hint, "rerun": self.rerun, "sources": sources}

    def texts(self) -> dict[str, str]:
        return {
            source_id: item.text
            for source_id, item in self.numbered()
            if item.text is not None
        }


def _command_line(arguments: str) -> str:
    return f"{COMMAND} {arguments}"


def _refusal(reason: str, *fixes: str) -> str:
    return "\n".join([reason, *(f"  {fix}" for fix in fixes)])


def tokenize(argument: str) -> tuple[list[Token], str | None]:
    """Split `argument` into tokens; return the tokens and any unclosed quote.

    A token that starts with a double quote runs to the next double quote and
    is `quoted` when whitespace or the end follows it. Any other token runs to
    the next whitespace, so a quote inside prose is a literal character. An
    opening quote with no closing quote returns its text from there as the
    second value.
    """
    tokens: list[Token] = []
    length = len(argument)
    index = 0
    while index < length:
        if argument[index].isspace():
            index += 1
            continue
        start = index
        if argument[index] == _DOUBLE_QUOTE:
            close = argument.find(_DOUBLE_QUOTE, index + 1)
            if close == -1:
                return tokens, argument[start:]
            end = close + 1
            if end == length or argument[end].isspace():
                tokens.append(
                    Token(argument[start:end], argument[start + 1 : close], True)
                )
                index = end
                continue
        while index < length and not argument[index].isspace():
            index += 1
        raw = argument[start:index]
        tokens.append(Token(raw, raw, False))
    return tokens, None


def _has_whitespace(text: str) -> bool:
    return any(char.isspace() for char in text)


def _is_url_like(text: str) -> bool:
    return text.lower().startswith(_URL_PREFIXES) and not _has_whitespace(text)


def _is_path_like(text: str) -> bool:
    if _has_whitespace(text):
        return False
    if "/" in text or "\\" in text:
        return True
    _, dot, tail = text.rpartition(".")
    return bool(dot) and _EXTENSION_TAIL.fullmatch(tail) is not None


def _is_windows_style(text: str) -> bool:
    return "\\" in text or _DRIVE_PREFIX.match(text) is not None


def _resolve(text: str, base_dir: Path) -> Path | None:
    """The filesystem path a token names, or None when it names none.

    Backslash and drive-qualified paths never resolve, so the same token is
    refused on every platform. `~/` needs a home directory; without one the
    token does not resolve either.
    """
    if _is_windows_style(text):
        return None
    if text.startswith(_HOME_PREFIX):
        try:
            return Path.home() / text.removeprefix(_HOME_PREFIX)
        except (RuntimeError, KeyError):
            return None
    return base_dir / text


def _exists(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


def _supported_extension(text: str) -> str | None:
    """The supported extension `text` ends in, as typed, or None."""
    for extension in _EXTENSION_LOADS:
        if text.lower().endswith(extension):
            return text[len(text) - len(extension) :]
    return None


# What a token is, once its text is checked against the filesystem.
_EXISTING = "existing"
_URL = "url"
_UNRESOLVED = "unresolved"
_PHRASE = "phrase"
_WORD = "word"
_PROSE_KINDS = (_PHRASE, _WORD)

_SHAPE_OF_KIND = {
    _EXISTING: SHAPE_PATH,
    _UNRESOLVED: SHAPE_PATH,
    _URL: SHAPE_URL,
    _PHRASE: SHAPE_PROSE,
    _WORD: SHAPE_PROSE,
}


def _token_kind(token: Token, base_dir: Path) -> str:
    """Classify a token.

    A token that names an existing file or directory is a path whatever its
    shape. A double-quoted token with no whitespace is classified like an
    unquoted one; a double-quoted multi-word token is a path only when it ends
    in a supported extension, and a blank one is an empty phrase.
    """
    text = token.text
    if _is_blank_phrase(token):
        return _PHRASE
    if _exists(_resolve(text, base_dir)):
        return _EXISTING
    if _is_url_like(text):
        return _URL
    if _is_path_like(text):
        return _UNRESOLVED
    if _has_whitespace(text) and _supported_extension(text) is not None:
        return _UNRESOLVED
    return _PHRASE if token.quoted and _has_whitespace(text) else _WORD


def token_shape(text: str, base_dir: Path) -> str:
    """Return `path-like`, `URL-like`, or `prose` for a token's text."""
    kind = _token_kind(Token(text, text, False), base_dir)
    return _SHAPE_OF_KIND[kind]


def _first_words(text: str) -> str:
    return " ".join(text.split()[:SLUG_HINT_WORDS])


def _usage_reason() -> str:
    return _refusal("a spec is required. Examples:", *_USAGE_EXAMPLES)


def _unbalanced_reason(argument: str, open_quote: str) -> str:
    reason = f"unbalanced double quote, no closing quote after: {open_quote}"
    if argument.startswith(_DOUBLE_QUOTE):
        return _refusal(reason, f"close it: {_command_line(argument + _DOUBLE_QUOTE)}")
    return _refusal(reason, "close the quote, or remove it from the prose")


def _inline_text(argument: str, tokens: list[Token]) -> str:
    """The argument text, without its outer quotes when one phrase is all of it."""
    if len(tokens) == 1 and tokens[0].quoted and tokens[0].raw == argument:
        return tokens[0].text.strip()
    return argument


def _unsupported_reason(label: str, path: Path) -> str:
    extension = path.suffix or "no extension"
    return f"{label}: unsupported format ({extension}); {_CONVERSION_REMEDY}"


def _read_spec_file(label: str, path: Path, load: str) -> SpecInput | str:
    """Return the file's input, or the reason to refuse it.

    A PDF is only checked for content here; its text is loaded later.
    """
    try:
        if load == LOAD_PDF:
            with path.open("rb") as handle:
                raw = handle.read(1)
        else:
            raw = path.read_bytes()
    except OSError:
        return f"{label}: unreadable file; check its permissions"
    if load == LOAD_PDF:
        if raw:
            return SpecInput(KIND_FILE, label, load, None)
        return f"{label}: empty file; add the spec text"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return f"{label}: not UTF-8 text; save it as UTF-8"
    if not has_text(text):
        return f"{label}: empty file; add the spec text"
    return SpecInput(KIND_FILE, label, load, text)


def _issue_ref_from_url(url: str) -> fetch_issue.IssueRef | None:
    """The issue a github.com issue URL names, or None for any other path.

    A trailing slash, query, and fragment are ignored.
    """
    segments = urlsplit(url).path.removesuffix("/").split("/")[1:]
    if len(segments) != _ISSUE_PATH_SEGMENTS or segments[_ISSUES_SEGMENT] != "issues":
        return None
    owner, repo, _, number = segments
    return fetch_issue.parse_issue_ref(f"{owner}/{repo}#{number}")


def _host_of(url: str) -> str | None:
    """The URL's host and port, lowercased; None when the URL is malformed."""
    try:
        return urlsplit(url).netloc.lower()
    except ValueError:
        return None


def _url_refusal(url: str) -> str:
    host = _host_of(url)
    if host is not None and host != _GITHUB_HOST:
        return f"{url}: only {_GITHUB_HOST} is supported; use {_ISSUE_URL_FORM}"
    return f"{url}: not a GitHub issue URL; use {_ISSUE_URL_FORM}"


def _closest_sibling(text: str, base_dir: Path) -> str | None:
    """The existing entry next to the path `text` names whose name is closest."""
    path = _resolve(text, base_dir)
    if path is None:
        return None
    prefix, slash, name = text.rpartition("/")
    try:
        names = sorted(entry.name for entry in path.parent.iterdir())
    except (OSError, ValueError):
        return None
    matches = difflib.get_close_matches(name, names[:SUGGESTION_SCAN_LIMIT], n=1)
    return f"{prefix}{slash}{matches[0]}" if matches else None


def _unresolved_reason(text: str, base_dir: Path) -> str:
    if _resolve(text, base_dir) is None and not _is_windows_style(text):
        return f"{text}: cannot find your home directory; use a path relative to the current directory"
    if _is_windows_style(text):
        return (
            f"{text}: Windows-style path; use forward slashes in a path "
            "relative to the current directory"
        )
    missing = f"{text}: no such file or directory"
    if _has_whitespace(text):
        extension = _supported_extension(text)
        return (
            f'{missing}. If it is prose, add a word after "{extension}". '
            "If it is a path, check the path."
        )
    suggestion = _closest_sibling(text, base_dir)
    return f"{missing}; did you mean {suggestion}?" if suggestion else missing


def _combined_reason(unresolved: list[Token], argument: str) -> str:
    names = ", ".join(token.text for token in unresolved)
    reason = f"{names}: no such file or directory, and the argument has unquoted words"
    if _DOUBLE_QUOTE in argument:
        return _refusal(
            reason, "if it is prose, rewrite it without the path-like words"
        )
    return _refusal(
        reason,
        f"if it is prose, quote it: {_command_line(_DOUBLE_QUOTE + argument + _DOUBLE_QUOTE)}",
        "if it names a file, check the path and drop the other words",
    )


def _words_reason(words: list[Token], kept: list[Token]) -> str:
    listed = " ".join(word.raw for word in words)
    return _refusal(
        f"unquoted words mixed with paths or URLs: {listed}",
        f"drop the words: {_command_line(' '.join(token.raw for token in kept))}",
        "or wrap the words in double quotes if they are part of the spec",
    )


def _feature_files(root: Path) -> tuple[list[str], list[str]]:
    """The regular feature files under `root`, and the directories it could not read.

    Both are POSIX paths relative to `root` (`.` is `root` itself); the files are
    sorted. Symlinks and hidden entries are skipped: `os.walk` does not follow
    symlinked directories, so only hidden directories need pruning.
    """
    found: list[str] = []
    unreadable: list[str] = []

    def note_unreadable(error: OSError) -> None:
        try:
            unreadable.append(Path(str(error.filename)).relative_to(root).as_posix())
        except ValueError:
            unreadable.append(".")

    for current, directories, names in os.walk(
        root, followlinks=False, onerror=note_unreadable
    ):
        directories[:] = [name for name in directories if not name.startswith(".")]
        for name in names:
            path = Path(current) / name
            is_feature = path.suffix.lower() == FEATURE_EXTENSION
            is_regular = path.is_file() and not path.is_symlink()
            if is_feature and is_regular and not name.startswith("."):
                found.append(path.relative_to(root).as_posix())
    return sorted(found), sorted(unreadable)


class _Intake:
    """Collects the inputs and refusals for the tokens of one argument."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.inputs: list[SpecInput] = []
        self.refusals: list[str] = []
        self._seen: set[Path] = set()
        self._seen_issues: set[tuple[str, str, str]] = set()
        self.slug_hint: str | None = None

    def refuse(self, reason: str) -> None:
        self.refusals.append(reason)

    def _note_hint(self, hint: str) -> None:
        """Keep the hint of the first token that contributed an input."""
        if self.slug_hint is None:
            self.slug_hint = hint

    def add_phrase(self, token: Token) -> None:
        if has_text(token.text):
            self.inputs.append(
                SpecInput(KIND_INLINE, INLINE_LABEL, LOAD_NONE, token.text)
            )
            self._note_hint(_first_words(token.text))
        else:
            self.refuse(f"{token.raw}: empty quoted phrase")

    def add_path_token(self, token: Token, *, expand_directories: bool = True) -> None:
        path = _resolve(token.text, self.base_dir)
        if not _exists(path):
            self.refuse(_unresolved_reason(token.text, self.base_dir))
        elif path.is_file():
            self._add_file(token.text, path)
            self._note_hint(path.stem)
        elif path.is_dir():
            if expand_directories:
                self._add_directory(token.text, path)
                self._note_hint(path.resolve().name)
        else:
            self.refuse(f"{token.text}: not a regular file")

    def add_url_token(self, token: Token) -> None:
        ref = None
        if _host_of(token.text) == _GITHUB_HOST:
            ref = _issue_ref_from_url(token.text)
        if ref is None:
            self.refuse(_url_refusal(token.text))
            return
        key = (ref.owner.lower(), ref.repo.lower(), ref.number)
        if key not in self._seen_issues:
            self._seen_issues.add(key)
            self.inputs.append(SpecInput(KIND_ISSUE, ref.label, LOAD_ISSUE, None))
            self._note_hint(f"issue-{ref.number}")

    def _add_directory(self, label: str, root: Path) -> None:
        relatives, unreadable = _feature_files(root)
        prefix = label.rstrip("/")
        for relative in unreadable:
            where = label if relative == "." else f"{prefix}/{relative}"
            self.refuse(f"{where}: unreadable directory; check its permissions")
        if not relatives and not unreadable:
            self.refuse(f"{label}: no {FEATURE_EXTENSION} files found")
        for relative in relatives:
            self._add_file(f"{prefix}/{relative}", root / relative)

    def _add_file(self, label: str, path: Path) -> None:
        key = path.resolve()
        if key in self._seen:
            return
        self._seen.add(key)
        load = _EXTENSION_LOADS.get(path.suffix.lower())
        if load is None:
            self.refuse(_unsupported_reason(label, path))
            return
        outcome = _read_spec_file(label, path, load)
        if isinstance(outcome, str):
            self.refuse(outcome)
        else:
            self.inputs.append(outcome)


def _is_blank_phrase(token: Token) -> bool:
    return token.quoted and not has_text(token.text)


def _inline_only(argument: str, tokens: list[Token], result: Classification) -> None:
    blanks = [token for token in tokens if _is_blank_phrase(token)]
    if blanks and len(tokens) > 1:
        result.refusals.extend(f"{token.raw}: empty quoted phrase" for token in blanks)
        return
    text = _inline_text(argument, tokens)
    if not has_text(text):
        result.refusals.append(_usage_reason())
        return
    result.inputs.append(SpecInput(KIND_INLINE, INLINE_LABEL, LOAD_NONE, text))
    result.slug_hint = _first_words(text)


def _classify_mixed(
    argument: str,
    tokens: list[Token],
    kinds: list[str],
    base_dir: Path,
    result: Classification,
) -> None:
    """Classify an argument that holds at least one path or URL."""
    intake = _Intake(base_dir)
    pairs = list(zip(tokens, kinds, strict=True))
    words = [token for token, kind in pairs if kind == _WORD]
    nothing_resolves = _EXISTING not in kinds and _URL not in kinds
    unresolved: list[Token] = []
    for token, kind in pairs:
        if kind == _PHRASE:
            intake.add_phrase(token)
        elif kind == _UNRESOLVED and words and nothing_resolves:
            unresolved.append(token)
        elif kind == _URL:
            intake.add_url_token(token)
        elif kind != _WORD:
            intake.add_path_token(token, expand_directories=not words)
    if unresolved:
        intake.refuse(_combined_reason(unresolved, argument))
    elif words:
        kept = [
            token
            for token, kind in pairs
            if kind in (_EXISTING, _URL) or (kind == _PHRASE and has_text(token.text))
        ]
        intake.refuse(_words_reason(words, kept))
    result.refusals = intake.refusals
    result.inputs = [] if intake.refusals else intake.inputs
    result.slug_hint = intake.slug_hint or ""


def classify(argument: str, base_dir: Path) -> Classification:
    """Classify the argument text into inputs, or into every reason to refuse."""
    argument = argument.strip()
    result = Classification(rerun=_command_line(argument))
    if not argument:
        result.refusals.append(_usage_reason())
        return result
    tokens, open_quote = tokenize(argument)
    if open_quote is not None:
        result.refusals.append(_unbalanced_reason(argument, open_quote))
        return result
    kinds = [_token_kind(token, base_dir) for token in tokens]
    if all(kind in _PROSE_KINDS for kind in kinds):
        _inline_only(argument, tokens, result)
    else:
        _classify_mixed(argument, tokens, kinds, base_dir, result)
    return result


# Load kind -> state of its text -> (cause, remedy).
_LOAD_FAILURES = {
    LOAD_PDF: {
        "blank": (
            "no extractable text",
            "export it as text or Markdown, or run OCR on it",
        ),
        "missing": (
            "could not be loaded",
            "check that the PDF opens, or export it as text",
        ),
    },
    LOAD_ISSUE: {
        "blank": fetch_issue.CAUSES["empty"],
        "missing": ("could not be loaded", fetch_issue.CAUSES["not_found"][1]),
    },
}


def _load_failure(work_dir: Path, source: dict) -> fetch_issue.FetchFailure | None:
    """Why a source's loaded text is unusable, or None when it has text."""
    try:
        text = workdir.source_text(work_dir, source)
    except workdir.WorkDirError:
        text = None
    if text is not None and has_text(text):
        return None
    recorded = fetch_issue.read_error(work_dir / source["text_path"])
    if recorded is not None:
        return recorded
    state = "missing" if text is None else "blank"
    cause, remedy = _LOAD_FAILURES[source["load"]][state]
    return fetch_issue.FetchFailure(cause, remedy)


def check_loaded(work_dir: Path) -> list[str]:
    """One message per source that needs loading and has no usable text."""
    messages = []
    for source in workdir.load_sources(work_dir)["sources"]:
        if source["load"] == LOAD_NONE:
            continue
        problem = _load_failure(work_dir, source)
        if problem is not None:
            messages.append(problem.describe(source["label"]))
    return messages


def _check_main(work_dir: Path) -> int:
    try:
        messages = check_loaded(work_dir)
    except workdir.WorkDirError as exc:
        print(exc, file=sys.stderr)
        return EXIT_REFUSED
    for message in messages:
        print(message, file=sys.stderr)
    return EXIT_REFUSED if messages else 0


def _read_argument(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read the argument file ({type(exc).__name__})", file=sys.stderr)
        return None


def _classify_main(args_file: Path, work_dir: Path) -> int:
    argument = _read_argument(args_file)
    if argument is None:
        return EXIT_REFUSED
    result = classify(argument, Path.cwd())
    if result.refusals:
        for reason in result.refusals:
            print(reason, file=sys.stderr)
        return EXIT_REFUSED
    workdir.write_sources(work_dir, result.manifest(), result.texts())
    labels = ", ".join(
        f"{source_id} {item.label}" for source_id, item in result.numbered()
    )
    print(f"Sources: {labels}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--args-file", type=Path)
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--check-loaded", type=Path, metavar="WORK_DIR")
    options = parser.parse_args(argv)
    if options.check_loaded is not None:
        if options.args_file or options.work_dir:
            parser.error("--check-loaded takes no other option")
        return _check_main(options.check_loaded)
    if not (options.args_file and options.work_dir):
        parser.error("--args-file and --work-dir are required")
    return _classify_main(options.args_file, options.work_dir)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
