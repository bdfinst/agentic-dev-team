"""Turn a /refine-spec argument into sources, or refuse it with a fix.

`--args-file F --work-dir D` reads the argument text from `F`, decides what
each token is, and writes the sources manifest and source texts to `D`
through `workdir.write_sources`. When any token is unusable, it prints every
reason to stderr, writes nothing, and exits 2, so no review starts on a
partial spec.

Only double quotes group words. Apostrophes, single quotes, and backslashes
are literal. The argument text reaches this script only through the file
`F`, never through a shell command line.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import workdir

EXIT_REFUSED = 2

COMMAND = "/refine-spec"
INLINE_LABEL = "inline"
SLUG_HINT_WORDS = 8

SHAPE_PATH = "path-like"
SHAPE_URL = "URL-like"
SHAPE_PROSE = "prose"

_URL_PREFIXES = ("http://", "https://")
_EXTENSION_TAIL = re.compile(r"[A-Za-z][A-Za-z0-9]{0,6}")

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


@dataclass
class Classification:
    inputs: list[SpecInput] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    slug_hint: str = ""
    rerun: str = ""

    def manifest(self) -> dict:
        sources = []
        for number, item in enumerate(self.inputs, start=1):
            source_id = f"S{number}"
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
            f"S{number}": item.text
            for number, item in enumerate(self.inputs, start=1)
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
        if argument[index] == '"':
            close = argument.find('"', index + 1)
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
    return text.startswith(_URL_PREFIXES) and not _has_whitespace(text)


def _is_path_like(text: str) -> bool:
    if _has_whitespace(text):
        return False
    if "/" in text or "\\" in text:
        return True
    _, dot, tail = text.rpartition(".")
    return bool(dot) and _EXTENSION_TAIL.fullmatch(tail) is not None


def token_shape(text: str, base_dir: Path) -> str:
    """Return `path-like`, `URL-like`, or `prose` for a token's text."""
    if _is_url_like(text):
        return SHAPE_URL
    if _is_path_like(text):
        return SHAPE_PATH
    return SHAPE_PROSE


def _first_words(text: str) -> str:
    return " ".join(text.split()[:SLUG_HINT_WORDS])


def _usage_reason() -> str:
    return _refusal("a spec is required. Examples:", *_USAGE_EXAMPLES)


def _unbalanced_reason(argument: str, open_quote: str) -> str:
    reason = f"unbalanced double quote, no closing quote after: {open_quote}"
    if argument.startswith('"'):
        return _refusal(reason, f"close it: {_command_line(argument + chr(34))}")
    return _refusal(reason, "close the quote, or remove it from the prose")


def _inline_text(argument: str, tokens: list[Token]) -> str:
    """The argument text, without its outer quotes when one phrase is all of it."""
    if len(tokens) == 1 and tokens[0].quoted and tokens[0].raw == argument:
        return tokens[0].text.strip()
    return argument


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
    shapes = [token_shape(token.text, base_dir) for token in tokens]
    if all(shape == SHAPE_PROSE for shape in shapes):
        text = _inline_text(argument, tokens)
        if not text:
            result.refusals.append(_usage_reason())
            return result
        result.inputs.append(SpecInput("inline", INLINE_LABEL, "none", text))
        result.slug_hint = _first_words(text)
        return result
    for token, shape in zip(tokens, shapes, strict=True):
        if shape != SHAPE_PROSE:
            result.refusals.append(f"{token.text}: no such file or directory")
    return result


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
        f"S{number} {item.label}" for number, item in enumerate(result.inputs, 1)
    )
    print(f"Sources: {labels}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--args-file", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    options = parser.parse_args(argv)
    return _classify_main(options.args_file, options.work_dir)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
