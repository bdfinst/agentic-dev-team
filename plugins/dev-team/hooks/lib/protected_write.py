"""protected_write — which tool calls write to a protected file (#2619).

The shared matcher behind the write guards: `boundary_events_write_guard.py`
for the boundary-events ledger, `pr_gate_write_guard.py` for the PR review
gate file. A guard builds one `ProtectedPath` from the file's name and asks it
two questions:

- `targets_path(file_path, cwd, locations)`: does a Write/Edit-style
  `file_path` name the protected file?
- `bash_writes(command)`: does a Bash command text write to it?

Matching is lexical, not a sandbox (`os.path.abspath`, no symlink following,
beyond the `cwd` anchor). It raises the cost of a direct write; a computed
path or another interpreter can still get past it.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from pathlib import Path

# Any prefix of path characters ending in the protected file's name. Matches
# every ordinary path form (relative, absolute, "./"-prefixed, bare after a
# `cd`, `~/`-prefixed, `$VAR`/`${VAR}`-expanded, or a quoted path containing
# a space), since all of them literally end in the name. Not obfuscation-grade
# path matching: shell escapes, `$(...)` substitution and encoded paths stay
# out of scope.
_PATH_PREFIX = r"[\w./~${} -]*"


class ProtectedPath:
    """A file that only its own writer may write.

    `name_regex` matches the file's name, with any boundary the caller needs
    (for example a lookahead that keeps `<name>.bak` out). `allow_delete`
    lets `rm` through: only writes that change what the file holds count.
    """

    def __init__(self, name_regex: str, allow_delete: bool = False) -> None:
        self._name = re.compile(name_regex)
        self._patterns = self._write_patterns(name_regex, allow_delete)

    @staticmethod
    def _write_patterns(name_regex: str, allow_delete: bool) -> tuple[re.Pattern, ...]:
        target = _PATH_PREFIX + name_regex
        file_commands = "cp|mv|truncate|dd" if allow_delete else "cp|mv|rm|truncate|dd"
        return (
            # `>`/`>>` redirect whose target is the file. Also catches a
            # heredoc's trailing redirect (`cat <<'EOF' >> ...`); the `<<`
            # marker itself is never parsed.
            re.compile(rf">{{1,2}}\s*['\"]?{target}"),
            # `tee` with the file as any operand, within one shell statement.
            re.compile(rf"\btee\b[^;|&\n]*['\"]?{target}"),
            # `sed -i`/`sed --in-place`, within one shell statement (stops at
            # `;`/`|`/`&`, so a later statement that merely names the file
            # does not match).
            re.compile(
                rf"\bsed\b[^;|&\n]*(?:-i\b|--in-place\b)[^;|&\n]*['\"]?{target}"
            ),
            # cp/mv/rm/truncate/dd, within one shell statement.
            re.compile(rf"\b(?:{file_commands})\b[^;|&\n]*{target}"),
            # A Python `open(...)` on the file in any mode that can write:
            # a "w"/"a"/"x" mode (optionally suffixed), or "+" read-write
            # such as "r+". The mode may be positional or `mode='a'`. A
            # mode-omitted or pure-"r" `open()` is a read and never matches.
            re.compile(
                rf"open\(\s*['\"]{target}['\"]\s*,\s*"
                r"(?:mode\s*=\s*)?['\"][^'\"]*[wax+][^'\"]*['\"]"
            ),
        )

    def targets_path(
        self,
        file_path: str,
        cwd: str,
        locations: Callable[[str], Iterable[Path]],
    ) -> bool:
        """True when `file_path` (joined against `cwd` if not absolute) is one
        of the paths `locations(cwd)` returns.

        `locations` runs only after the file name matches, so the git calls
        behind a repo-root lookup are skipped for the many Write/Edit calls
        that plainly name another file.

        The `cwd` anchor is realpath'd before the join: a locations lookup
        resolves symlinks through git, so comparing it with a path joined to an
        unresolved symlinked `cwd` would miss. Nothing past that anchor follows
        a symlink.
        """
        if not file_path:
            return False
        base = Path(os.path.realpath(cwd)) if cwd else Path.cwd()
        candidate = Path(file_path)
        if not candidate.is_absolute():
            candidate = base / candidate
        candidate_norm = os.path.abspath(str(candidate))

        if not self._name.fullmatch(os.path.basename(candidate_norm)):
            return False
        return any(
            candidate_norm == os.path.abspath(str(location))
            for location in locations(cwd)
        )

    def bash_writes(self, command: str) -> bool:
        """True when `command` is write-shaped and targets the file. A read of
        the file (`cat`, `grep`, a read-mode `open()`), a write elsewhere that
        merely names it, and, with `allow_delete`, an `rm` never match.

        A command that never names the file cannot match any pattern, so it
        returns before the patterns run. That keeps a long non-matching
        command linear: the patterns' overlapping character classes would
        otherwise backtrack quadratically on it.
        """
        if not command or not self._name.search(command):
            return False
        return any(pattern.search(command) for pattern in self._patterns)
