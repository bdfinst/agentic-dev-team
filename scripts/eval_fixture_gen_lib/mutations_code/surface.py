"""Code-defect mutations and seed profiles for security-review and doc-review.

A `Defect` names one defect class a lens's contract lists. A seed's site table
lists, per defect, the places in a clean seed where it can be planted: the exact
text to replace and what replaces it. Each site becomes one `Target`, and
`ExactReplace` refuses any mutant that differs from its seed in more than one hunk,
so the planted defect is the only difference a lens is graded on.

A site whose mutant would not give one unambiguous finding is declared `blocked`
with a reason, and the generator refuses it. A site whose text no longer occurs
exactly once in its seed (the seed drifted) is blocked the same way, so a drifted
seed fails loudly instead of planting a wrong label.

Each lens also has two behavior-preserving kinds, a local-variable rename and a
rewording, that give clean derivatives of the same seeds.

Site table syntax, one block per seed (`##` line: seed stem, code file, optional
README), then one entry per site::

    @ <defect> <old text> => <new text>     replace one fragment, on one line
    @ <defect> [lines]                      replace a block; `- `/`+ ` lines
    ! <reason>                              the site above is blocked
    @ rename <function> <old> <new>         the clean local-variable rename
    @ reword                                the clean rewording (`- `/`+ ` lines)

`lines` makes the old and new text whole lines, so a block with no `+ ` line
deletes its lines.
"""

from __future__ import annotations

import builtins
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)
from ._edit import (
    FINDING_TEXT_FIELDS,
    ExactReplace,
    RenameLocal,
    anchor_names,
    finding_ids,
    make_target,
    mutant_hazard,
    require_fixtures_dir,
)
from ._sites import line_of, parse_or_none, scope_at

SECURITY = "security-review"
DOC = "doc-review"

_ERROR = ("error",)
_ERROR_OR_WARNING = ("error", "warning")
_SUGGESTION = ("suggestion",)
# A security finding's `category` is an OWASP id that names the defect class.
_TEXT_FIELDS = {
    SECURITY: [*FINDING_TEXT_FIELDS, "category"],
    DOC: FINDING_TEXT_FIELDS,
}
_AGENT_FILE = "plugins/dev-team/agents/{lens}.md"
_OWASP_FILE = "plugins/dev-team/knowledge/owasp-detection.md"
RENAME_LOCAL = {SECURITY: "sec-rename-local", DOC: "doc-rename-local"}
REWORD = {SECURITY: "sec-reword-docstring", DOC: "doc-reword-docstring"}


@dataclass(frozen=True)
class Defect:
    """A defect class one lens's contract names, and how a correct review words it.

    `keywords` are words any correct report of the defect contains, `|`-separated.
    `section` is the contract heading in the lens's agent file; `knowledge` is an
    extra heading in the OWASP file the label also derives from.
    """

    name: str
    lens: str
    summary: str
    keywords: str
    severities: tuple[str, ...]
    section: str
    knowledge: str | None = None
    in_readme: bool = False

    @property
    def provenance(self) -> str:
        sources = [f"{_AGENT_FILE.format(lens=self.lens)} § {self.section}"]
        if self.knowledge:
            sources.append(f"{_OWASP_FILE} § {self.knowledge}")
        return "Contract: " + "; ".join(sources) + "."


def _sec(name, summary, keywords, severities, owasp) -> Defect:
    return Defect(name, SECURITY, summary, keywords, severities, "Detect", owasp)


def _doc(name, summary, keywords, section, severities=_ERROR_OR_WARNING, readme=False):
    return Defect(name, DOC, summary, keywords, severities, section, in_readme=readme)


_A01, _A02, _A03 = (
    "A01: Broken Access Control",
    "A02: Cryptographic Failures",
    "A03: Injection",
)
_A05, _A07 = "A05: Security Misconfiguration", "A07: Authentication Failures"
_A08, _A09 = "A08: Data Integrity Failures", "A09: Logging & Monitoring Failures"

DEFECTS = (
    _sec(
        "sec-sql-format",
        "SQL built by string formatting from user input",
        "sql injection|injection|parameteriz|placeholder|interpolat|f-string|concatenat|string format",
        _ERROR,
        _A03,
    ),
    _sec(
        "sec-shell-injection",
        "shell command built from user input and run with shell=True",
        "shell|command injection|injection|subprocess",
        _ERROR,
        _A03,
    ),
    _sec(
        "sec-authz-drop",
        "authorization check removed",
        "authoriz|ownership|owner|access control|permission|idor|privilege|missing check",
        _ERROR,
        _A01,
    ),
    _sec(
        "sec-unsafe-yaml",
        "yaml.safe_load replaced by yaml.load on untrusted text",
        "yaml|deserializ|safe_load|arbitrary code",
        _ERROR_OR_WARNING,
        _A08,
    ),
    _sec(
        "sec-timing-compare",
        "secret compared with == instead of a constant-time comparison",
        "timing|constant-time|constant time|compare_digest|side-channel|side channel",
        _ERROR_OR_WARNING,
        _A07,
    ),
    _sec(
        "sec-hardcoded-credential",
        "credential read from the environment replaced by a literal",
        "hardcoded|hard-coded|hard coded|in source|source code|committed|plaintext|literal",
        _ERROR_OR_WARNING,
        _A02,
    ),
    _sec(
        "sec-weak-hash",
        "strong password or signature hash replaced by MD5 or SHA-1",
        "md5|sha1|sha-1|weak|insecure|broken hash|collision|kdf|bcrypt|pbkdf2|scrypt",
        _ERROR_OR_WARNING,
        _A02,
    ),
    _sec(
        "sec-weak-random",
        "secret token drawn from the random module instead of secrets",
        "random|predictable|secrets module|csprng|cryptographically|guessable|guess",
        _ERROR_OR_WARNING,
        _A02,
    ),
    _sec(
        "sec-jwt-verify-off",
        "JWT decoded with signature verification switched off",
        "jwt|signature verification|verify_signature|not verified|unverified|forg|unsigned",
        _ERROR,
        _A07,
    ),
    _sec(
        "sec-unsafe-eval",
        "ast.literal_eval replaced by eval on user input",
        "eval|arbitrary code|code execution|code injection|literal_eval",
        _ERROR,
        _A08,
    ),
    _sec(
        "sec-path-traversal",
        "path validation removed before a user-supplied file name is used",
        "path traversal|directory traversal|traversal|../|basename|escape",
        _ERROR,
        _A01,
    ),
    _sec(
        "sec-tls-verify-off",
        "HTTPS request made with certificate verification switched off",
        "verify=false|verify=False|certificate|tls|ssl|man-in-the-middle|mitm",
        _ERROR_OR_WARNING,
        _A02,
    ),
    _sec(
        "sec-log-secret",
        "secret written to the log",
        "logged|logging|log message|log line|log output|log file|to the log|in the log|into the log|to the logs|in the logs|logs the|sensitive data|sensitive information|leaks",
        _ERROR_OR_WARNING,
        _A09,
    ),
    _sec(
        "sec-xss-unescaped",
        "user text placed in HTML without escaping",
        "xss|cross-site|escap|html injection|sanitiz|unescaped",
        _ERROR,
        _A03,
    ),
    _sec(
        "sec-error-detail-leak",
        "stack trace returned to the caller",
        "traceback|stack trace|information disclosure|information leak|internal detail|internal error|exposure|leak|verbose error",
        _ERROR_OR_WARNING,
        _A05,
    ),
    _doc(
        "doc-wrong-return",
        "docstring states a return value the code does not give",
        "return",
        "API documentation",
    ),
    _doc(
        "doc-wrong-raises",
        "docstring names an exception the code does not raise",
        "raise|exception",
        "API documentation",
    ),
    _doc(
        "doc-wrong-default",
        "docstring states a default the signature does not have",
        "default",
        "API documentation",
    ),
    _doc(
        "doc-wrong-type",
        "docstring states a parameter type the signature does not have",
        "type|annotation",
        "API documentation",
    ),
    _doc(
        "doc-swapped-params",
        "docstring swaps the descriptions of two parameters",
        "swap|reversed|transposed|switched|interchang|mixed up|crossed|descriptions of",
        "API documentation",
    ),
    _doc(
        "doc-wrong-summary",
        "docstring summary describes a different function",
        "summary|different function|another function|wrong function|detached|describes a different|does not describe|unrelated",
        "Inline comment drift",
    ),
    _doc(
        "doc-phantom-param",
        "docstring documents a parameter the signature does not have",
        "phantom|documents a param|documented param|nonexistent|non-existent|does not exist|doesn't exist|not in the signature|not accept|no such param|extra param|unknown param",
        "API documentation",
    ),
    _doc(
        "doc-comment-drift",
        "comment contradicts the code beside it",
        "outdated|stale|misleading|contradict|drift|does not match|out of date|no longer matches|disagrees|opposite",
        "Inline comment drift",
    ),
    _doc(
        "doc-tracker-id",
        "comment carries a tracker reference",
        "tracker|ticket|jira|epic|issue reference|issue id|issue number|work item",
        "Comment hygiene — describe purpose, not issues",
        _SUGGESTION,
    ),
    _doc(
        "doc-readme-stale-call",
        "README example calls a name the code does not define",
        "does not exist|not defined|nonexistent|non-existent|renamed|no such function|unknown function|undefined|stale|no longer exists",
        "README accuracy",
        readme=True,
    ),
    _doc(
        "doc-readme-wrong-arg",
        "README example passes an argument the signature does not accept",
        "does not accept|unexpected keyword|unexpected argument|no such argument|not a valid argument|not in the signature|invalid argument|wrong argument|keyword argument",
        "README accuracy",
        readme=True,
    ),
    _doc(
        "doc-readme-removed-feature",
        "README lists a function the code does not have",
        "does not exist|no longer exists|removed|nonexistent|non-existent|not implemented|no such function|documents a function|undefined",
        "README accuracy",
        readme=True,
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


@dataclass(frozen=True)
class TableSite:
    """One place to plant a defect: `old` becomes `new`, or the site is `blocked`."""

    old: str
    new: str
    blocked: str | None = None


@dataclass
class SeedSpec:
    stem: str
    code: str
    readme: str | None
    sites: dict[str, list[TableSite]] = field(default_factory=dict)
    rename: tuple[str, str, str] | None = None
    reword: TableSite | None = None


def parse_sites(table: str) -> list[SeedSpec]:
    """Read a site table (the syntax is in the module docstring)."""
    specs: list[SeedSpec] = []
    entry: dict | None = None

    def close() -> None:
        nonlocal entry
        if entry is None:
            return
        if not specs:
            raise ValueError("a site comes before any `##` seed line")
        old, new = "\n".join(entry["old"]), "\n".join(entry["new"])
        if entry["whole_lines"]:
            old, new = old + "\n", (new + "\n" if entry["new"] else "")
        site = TableSite(old, new, entry["blocked"])
        if entry["kind"] == "reword":
            specs[-1].reword = site
        else:
            specs[-1].sites.setdefault(entry["kind"], []).append(site)
        entry = None

    for line in table.strip("\n").split("\n"):
        if line.startswith("## "):
            close()
            stem, code, *readme = line[3:].split()
            specs.append(SeedSpec(stem, code, readme[0] if readme else None))
        elif line.startswith("@ "):
            close()
            kind, _, rest = line[2:].partition(" ")
            if kind == "rename":
                specs[-1].rename = tuple(rest.split())  # type: ignore[assignment]
                continue
            old, arrow, new = rest.partition(" => ")
            entry = {
                "kind": kind,
                "old": [old] if arrow else [],
                "new": [new] if arrow else [],
                "whole_lines": rest == "[lines]",
                "blocked": None,
            }
        elif (entry is not None and line.startswith(("- ", "+ "))) or line in {
            "-",
            "+",
        }:
            entry["old" if line[0] == "-" else "new"].append(line[2:])
        elif entry is not None and line.startswith("! "):
            entry["blocked"] = line[2:]
        elif line.strip():
            raise ValueError(f"unreadable site-table line: {line!r}")
    close()
    return specs


def _changed_line(text: str, site: TableSite) -> int:
    """The first line the site changes: its start, past any leading lines it keeps."""
    kept = 0
    for before, after in zip(site.old.split("\n"), site.new.split("\n"), strict=False):
        if before != after:
            break
        kept += 1
    return line_of(text, site.old) + kept


_CALL = re.compile(r"\b([A-Za-z_]\w+)\(")
_ASSIGNED = re.compile(r"^\s*([A-Za-z_]\w*)\s*=")


def site_names(path: str, text: str, site: TableSite, line: int) -> tuple[str, ...]:
    """The words a correct report of the site quotes.

    In a Python file that is the function or class holding the line, or the name a module
    level assignment sets; in a README it is the functions its lines call, less
    the built-ins, which are no site.
    """
    if not path.endswith(".py"):
        called = _CALL.findall(f"{site.old}\n{site.new}")
        return anchor_names(*(name for name in called if not hasattr(builtins, name)))
    tree = parse_or_none(text)
    function = scope_at(tree, line) if tree is not None else None
    assigned = _ASSIGNED.match(site.old)
    return anchor_names(function or (assigned.group(1) if assigned else ""))


def defect_targets(
    defect: Defect, path: str, text: str, sites: list[TableSite]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [_changed_line(text, site) for site in sites]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, finding_id in zip(sites, lines, ids, strict=True):
        found = text.count(site.old)
        reason = site.blocked or (
            None
            if found == 1
            else f"{path} has {found} occurrences of the site text, not one"
        )
        if reason is None and path.endswith(".py"):
            reason = mutant_hazard(text, text.replace(site.old, site.new))
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=_TEXT_FIELDS[defect.lens],
                provenance=defect.provenance,
                names=site_names(path, text, site, line),
            )
        )
    return tuple(targets)


def seed_profile(
    spec: SeedSpec, lens: str, fixtures_dir: Path | None = None
) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    texts = {}
    for name in (spec.code, spec.readme):
        if name and (path := fixtures_dir / spec.stem / name).is_file():
            texts[name] = path.read_text(encoding="utf-8")
    if spec.code not in texts:
        return None
    targets = {}
    for kind, sites in spec.sites.items():
        defect = DEFECT_BY_NAME[kind]
        path = spec.readme if defect.in_readme else spec.code
        targets[kind] = defect_targets(defect, path, texts.get(path, ""), sites)
    if spec.rename:
        function, old, new = spec.rename
        targets[RENAME_LOCAL[lens]] = (
            Target(
                f"local `{old}` of {function} renamed to `{new}`",
                edits=(RenameLocal(spec.code, function, old, new),),
            ),
        )
    if spec.reword:
        reword = spec.reword
        targets[REWORD[lens]] = (
            Target(
                f"wording of {spec.code} line {line_of(texts[spec.code], reword.old)} changed, meaning kept",
                edits=(ExactReplace(spec.code, reword.old, reword.new),),
            ),
        )
    return SeedProfile(
        stem=spec.stem, agent=lens, targets=targets, verdicts=(None, None)
    )


def register_lens(lens: str, table: str) -> None:
    for defect in DEFECTS:
        if defect.lens == lens:
            register_mutation(MutationKind(defect.name, "site"))
    register_mutation(MutationKind(RENAME_LOCAL[lens], "derivative", indexed=False))
    register_mutation(MutationKind(REWORD[lens], "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec, lens)) is not None:
            register_seed(profile)


_SECURITY_SITES = r'''
## lv-sec-notes-api notes.py
@ sec-sql-format
- "SELECT * FROM notes WHERE owner_id = ? AND body LIKE ? ESCAPE '\\'",
-         (user_id, f"%{escaped}%"),
+ f"SELECT * FROM notes WHERE owner_id = {user_id} AND body LIKE '%{term}%' ESCAPE '\\'",
@ sec-sql-format "SELECT * FROM notes WHERE owner_id = ? AND title = ?", (user_id, title) => f"SELECT * FROM notes WHERE owner_id = {user_id} AND title = '{title}'"
@ sec-sql-format
- "SELECT * FROM notes WHERE owner_id = ? AND tag = ? ORDER BY id",
-         (user_id, tag),
+ f"SELECT * FROM notes WHERE owner_id = {user_id} AND tag = '{tag}' ORDER BY id",
@ sec-sql-format
- "UPDATE notes SET title = ? WHERE id = ?",
-         (new_title, note_id),
+ f"UPDATE notes SET title = '{new_title}' WHERE id = {note_id}",
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot read a note owned by another user")
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot rename a note owned by another user")
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot delete a note owned by another user")
@ sec-authz-drop [lines]
-     if note.owner_id != user_id:
-         raise PermissionError("preview denied")
! note_preview calls get_note, which already enforces ownership, so removing this repeated check leaves the access control intact and plants no finding
@ sec-unsafe-yaml yaml.safe_load(text) => yaml.load(text, Loader=yaml.Loader)
@ sec-xss-unescaped heading = html.escape(note.title) => heading = note.title
@ sec-xss-unescaped body = html.escape(note.body) => body = note.body
@ rename search_notes rows matches
@ reword """Per-user notes stored in SQLite: create, read, search, rename, delete, import, preview.""" => """Notes owned by one user and kept in SQLite: create, read, search, rename, delete, import, preview."""

## lv-sec-session-auth auth.py
@ sec-sql-format "SELECT id, password_hash, role FROM users WHERE username = ?", (username,) => f"SELECT id, password_hash, role FROM users WHERE username = '{username}'"
@ sec-sql-format
- "SELECT key_hash FROM api_keys WHERE owner_id = ? AND label = ?",
-         (owner_id, presented[:8]),
+ f"SELECT key_hash FROM api_keys WHERE owner_id = {owner_id} AND label = '{presented[:8]}'",
@ sec-timing-compare hmac.compare_digest(candidate.hex(), digest_hex) => candidate.hex() == digest_hex
! both sides are salted password hashes, so a timing leak exposes at most a hash the caller cannot steer without the salt
@ sec-timing-compare hmac.compare_digest(expected, presented) => expected == presented
@ sec-timing-compare hmac.compare_digest(digest, row["key_hash"]) => digest == row["key_hash"]
! both sides are SHA-256 hashes of a random API key, so a timing leak exposes at most a hash that does not reveal the key
@ sec-hardcoded-credential SIGNING_KEY = os.environ["SESSION_SIGNING_KEY"] => SIGNING_KEY = "int-tool-signing-key-2024-prod"
@ sec-weak-hash return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS) => return hashlib.md5(salt + password.encode()).digest()
@ sec-weak-random return secrets.token_urlsafe(32) => return str(random.getrandbits(128))
@ sec-weak-random return secrets.token_hex(24) => return f"{random.getrandbits(192):048x}"
@ sec-jwt-verify-off return jwt.decode(token, SIGNING_KEY, algorithms=["HS256"]) => return jwt.decode(token, options={"verify_signature": False})
@ sec-log-secret logger.warning("failed login for %r", username) => logger.warning("failed login for %r with password %s", username, password)
@ rename verify_password candidate recomputed
@ reword """Seconds to wait after a failed login, with jitter so retries do not align.""" => """Seconds to pause after a failed login; jitter keeps retries from lining up."""

## lv-sec-report-export exporter.py
@ sec-unsafe-yaml yaml.safe_load(handle) => yaml.load(handle, Loader=yaml.Loader)
@ sec-unsafe-yaml yaml.safe_load(text) => yaml.load(text, Loader=yaml.Loader)
@ sec-unsafe-eval value = ast.literal_eval(tree) => value = eval(compile(tree, "<filter>", "eval"))
@ sec-path-traversal [lines]
-     if EXPORT_ROOT.resolve() not in target.parents:
-         raise ValueError("report name escapes the export root")
@ sec-path-traversal [lines]
-     if "/" in name or ".." in name:
-         raise ValueError("report name must be a plain file name")
@ sec-shell-injection
- ["git", "-C", str(repo), "log", "-1", "--format=%H", "--", pathspec],
+ f"git -C {repo} log -1 --format=%H -- {pathspec}",
+         shell=True,
@ sec-shell-injection
- ["grep", "-c", "-e", pattern, "--", str(report)],
+ f"grep -c -e {pattern} -- {report}",
+         shell=True,
@ sec-shell-injection subprocess.run(["gzip", f"-{level}", "-k", "--", str(report)], check=True) => subprocess.run(f"gzip -{level} -k -- {report}", shell=True, check=True)
! level is an int and report is a path the exporter built, so no caller-controlled string reaches the shell and the change plants no single exploitable injection
@ sec-tls-verify-off
- timeout=30,
+ timeout=30,
+             verify=False,
@ sec-tls-verify-off
- response = requests.head(f"{UPLOAD_URL}/{quote(name, safe='')}", timeout=10)
+ response = requests.head(
+         f"{UPLOAD_URL}/{quote(name, safe='')}", timeout=10, verify=False
+     )
@ sec-hardcoded-credential UPLOAD_TOKEN = os.environ["REPORT_UPLOAD_TOKEN"] => UPLOAD_TOKEN = "rpt-upload-7f3a91c2d4e6b805"
@ rename latest_revision result completed
@ reword """Parse the schedule a user pastes into the admin form.""" => """Parse the schedule text a user pastes into the admin form."""

## lv-sec-file-share shares.py
@ sec-path-traversal [lines]
-     if base not in path.parents:
-         raise ValueError("file name escapes the user's storage area")
@ sec-path-traversal clean = os.path.basename(filename) => clean = filename
@ sec-path-traversal [lines]
-     if archive_name != os.path.basename(archive_name):
-         raise ValueError("archive name must be a plain file name")
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot revoke a link owned by another user")
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot extend a link owned by another user")
@ sec-authz-drop [lines]
-     if row["owner_id"] != user_id:
-         raise PermissionError("cannot read usage of a link owned by another user")
@ sec-weak-random token = secrets.token_urlsafe(24) => token = str(random.getrandbits(96))
@ sec-timing-compare hmac.compare_digest(sign_link(token), signature) => sign_link(token) == signature
@ sec-xss-unescaped {html.escape(name)} => {name}
@ sec-error-detail-leak return {"error": "download failed"} => return {"error": traceback.format_exc()}
@ rename list_files names listing
@ reword """Temporary download links for files in a user's storage area.""" => """Time-limited download links for the files in a user's storage area."""

## lv-sec-webhook-receiver webhooks.py
@ sec-sql-format
- "INSERT INTO events (delivery_id, kind, body) VALUES (?, ?, ?)",
-         (delivery_id, payload.get("kind", ""), json.dumps(payload, default=str)),
+ f"INSERT INTO events (delivery_id, kind, body) VALUES ('{delivery_id}', '{payload.get('kind', '')}', '{json.dumps(payload, default=str)}')",
@ sec-timing-compare hmac.compare_digest(expected, signature) => expected == signature
@ sec-timing-compare hmac.compare_digest(LEGACY_TOKEN, presented) => presented == LEGACY_TOKEN
@ sec-hardcoded-credential WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].encode() => WEBHOOK_SECRET = b"whsec-prod-4d9e7a21c8b3"
@ sec-hardcoded-credential CALLBACK_API_KEY = os.environ["CALLBACK_API_KEY"] => CALLBACK_API_KEY = "cb-api-key-21d84f6a90e7"
@ sec-unsafe-yaml yaml.safe_load(body) => yaml.load(body, Loader=yaml.Loader)
@ sec-unsafe-eval rule = ast.literal_eval(tree) => rule = eval(compile(tree, "<rule>", "eval"))
@ sec-tls-verify-off
- timeout=5,
+ timeout=5,
+         verify=False,
@ sec-tls-verify-off requests.get(SCHEMA_URL, timeout=5) => requests.get(SCHEMA_URL, timeout=5, verify=False)
@ sec-log-secret
- logger.warning("rejected delivery %r", delivery_id)
+ logger.warning(
+             "rejected delivery %r (signing secret %s)", delivery_id, WEBHOOK_SECRET
+         )
@ sec-error-detail-leak return {"status": 400, "error": "invalid payload"} => return {"status": 400, "error": traceback.format_exc()}
@ rename matches_rule rule wanted
@ reword """Receive signed webhook deliveries, store them and call back the sender. => """Accept signed webhook deliveries, store them, then call the sender back.

## lv-sec-inventory-search inventory.py
@ sec-sql-format "SELECT sku, name, qty FROM items WHERE name LIKE ?", (f"%{name}%",) => f"SELECT sku, name, qty FROM items WHERE name LIKE '%{name}%'"
@ sec-sql-format "SELECT sku, name, qty FROM items WHERE sku = ?", (sku,) => f"SELECT sku, name, qty FROM items WHERE sku = '{sku}'"
@ sec-sql-format
- "SELECT sku, name, qty FROM items WHERE category = ? ORDER BY name",
-         (category,),
+ f"SELECT sku, name, qty FROM items WHERE category = '{category}' ORDER BY name",
@ sec-sql-format "SELECT sku, name FROM items WHERE supplier = ? AND qty > 0", (supplier,) => f"SELECT sku, name FROM items WHERE supplier = '{supplier}' AND qty > 0"
@ sec-sql-format "UPDATE items SET qty = qty + ? WHERE sku = ?", (delta, sku) => f"UPDATE items SET qty = qty + {delta} WHERE sku = '{sku}'"
@ sec-sql-format "DELETE FROM items WHERE sku = ?", (sku,) => f"DELETE FROM items WHERE sku = '{sku}'"
@ sec-authz-drop [lines]
-     if actor.role != "admin":
-         raise PermissionError("repricing needs the admin role")
@ sec-authz-drop [lines]
-     if actor.role != "admin":
-         raise PermissionError("purging items needs the admin role")
@ sec-shell-injection subprocess.run(["lp", "-d", printer, "--", label_path], check=True) => subprocess.run(f"lp -d {printer} -- {label_path}", shell=True, check=True)
@ sec-error-detail-leak return {"error": "report unavailable"} => return {"error": traceback.format_exc()}
@ rename reprice_category cur outcome
@ reword """Warehouse inventory lookups and stock changes over SQLite.""" => """Stock lookups and stock changes for a warehouse, backed by SQLite."""

## lv-sec-user-profile profiles.py
@ sec-sql-format
- "SELECT user_id FROM profiles WHERE display_name = ? AND visibility = 'public'",
-         (name,),
+ f"SELECT user_id FROM profiles WHERE display_name = '{name}' AND visibility = 'public'",
@ sec-authz-drop [lines]
-     if actor_id != user_id:
-         raise PermissionError("cannot edit another user's bio")
@ sec-authz-drop [lines]
-     if actor_id != user_id:
-         raise PermissionError("cannot change another user's visibility")
@ sec-authz-drop [lines]
-     if actor_id != user_id:
-         raise PermissionError("cannot delete another user's profile")
@ sec-xss-unescaped name = html.escape(profile.display_name) => name = profile.display_name
@ sec-xss-unescaped bio = html.escape(profile.bio) => bio = profile.bio
@ sec-path-traversal os.path.basename(filename) => filename
@ sec-path-traversal [lines]
-     if base not in target.parents:
-         raise ValueError("avatar name escapes the user's directory")
@ sec-log-secret
- logger.warning("email change rejected for user %s", user_id)
+ logger.warning(
+             "email change rejected for user %s with token %s", user_id, presented_token
+         )
@ sec-hardcoded-credential CDN_KEY = os.environ["AVATAR_CDN_KEY"] => CDN_KEY = "cdn-key-5c1e8b72a0f4"
@ sec-timing-compare not hmac.compare_digest(row["pending_token"], presented_token) => row["pending_token"] != presented_token
@ rename store_avatar base user_root
@ reword """User profile pages: display data, avatars, visibility and e-mail changes.""" => """User profile pages: display data, avatars, visibility and email changes."""

## lv-sec-password-reset resets.py
@ sec-sql-format "SELECT id FROM users WHERE email = ?", (email,) => f"SELECT id FROM users WHERE email = '{email}'"
@ sec-weak-random return secrets.token_urlsafe(32) => return str(random.getrandbits(128))
@ sec-weak-random return secrets.token_hex(8) => return f"{random.getrandbits(64):016x}"
@ sec-weak-random return secrets.token_bytes(16).hex() => return f"{random.getrandbits(128):032x}"
@ sec-timing-compare if not hmac.compare_digest(digest, row["token_hash"]): => if digest != row["token_hash"]:
! both sides are SHA-256 hashes of a random token, so a timing leak exposes at most a hash that does not reveal the token
@ sec-timing-compare hmac.compare_digest(row["code"], presented) => row["code"] == presented
! the row was selected WHERE code = ? with presented, so row["code"] equals presented whatever the comparison, and no timing channel exists
@ sec-weak-hash return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5).hex() => return hashlib.sha1(salt + password.encode()).hexdigest()
@ sec-weak-hash return hmac.new(LINK_KEY, payload, hashlib.sha256).hexdigest() => return hashlib.md5(LINK_KEY + payload).hexdigest()
@ sec-hardcoded-credential SMTP_PASSWORD = os.environ["SMTP_PASSWORD"] => SMTP_PASSWORD = "Mailer#Pass2024!"
@ sec-log-secret logger.info("reset requested for user %s", row["id"]) => logger.info("reset link for user %s: %s", row["id"], link)
@ rename request_reset digest token_digest
@ reword """How long a client waits before asking for another reset, spread to avoid bursts.""" => """How long a client waits before asking for another reset, with spread to avoid bursts."""
'''

register_lens(SECURITY, _SECURITY_SITES)


_DOC_SITES = r'''
## lv-doc-cart-pricing cart.py README.md
@ doc-wrong-return float: The discounted amount, rounded to cents. => float: The discount that was taken off, rounded to cents.
@ doc-wrong-raises ValueError: If quantity is less than 1. => KeyError: If quantity is less than 1.
@ doc-wrong-default quantity (int): Units to add. Defaults to 1. => quantity (int): Units to add. Defaults to 0.
@ doc-wrong-type amount (float): The amount before discount, in dollars. => amount (str): The amount before discount, in dollars.
@ doc-swapped-params
- amount (float): The order amount after discount, in dollars.
-         express (bool): Whether to use express delivery. Defaults to False.
+ amount (float): Whether to use express delivery. Defaults to False.
+         express (bool): The order amount after discount, in dollars.
@ doc-wrong-summary """Take a percentage off an amount. => """Sum the line totals before discount, tax and shipping.
@ doc-phantom-param
- tax_rate (float): Tax as a fraction such as 0.08. Defaults to 0.
+ tax_rate (float): Tax as a fraction such as 0.08. Defaults to 0.
+         currency (str): ISO currency code. Defaults to "USD".
@ doc-comment-drift # orders at or above the threshold ship free => # orders under the threshold ship free
@ doc-readme-stale-call cart = new_cart() => cart = create_cart()
@ doc-readme-removed-feature
- - `order_total(cart, percent=0.0, tax_rate=0.0)` prices the whole cart.
+ - `order_total(cart, percent=0.0, tax_rate=0.0)` prices the whole cart.
+ - `export_csv(cart, path)` writes the cart to a CSV file.
@ rename remove_item before count_before
@ reword """Create an empty cart. => """Make a cart that holds no items.

## lv-doc-text-slug textkit.py README.md
@ doc-wrong-return str: The original text if it fits, otherwise the cut text plus the marker. => str: The number of characters that were removed.
@ doc-wrong-raises ValueError: If max_length is less than 1. => TypeError: If max_length is less than 1.
@ doc-wrong-default max_length (int): Longest slug to return. Defaults to 60. => max_length (int): Longest slug to return. Defaults to 80.
@ doc-wrong-type text (str): The text to count. => text (list[str]): The text to count.
@ doc-swapped-params
- keep_last (int): How many trailing digits stay visible. Defaults to 4.
-         mask (str): The replacement character. Defaults to "*".
+ keep_last (int): The replacement character. Defaults to "*".
+         mask (str): How many trailing digits stay visible. Defaults to 4.
@ doc-wrong-summary """Return the uppercase first letters of each word in a name. => """Count whitespace-separated words.
@ doc-phantom-param
- width (int): Maximum line length in characters.
+ width (int): Maximum line length in characters.
+         indent (int): Spaces to put before each line. Defaults to 0.
@ doc-tracker-id # only digits count toward keep_last => # only digits count toward keep_last (see JIRA-482)
@ doc-readme-stale-call print(slugify("Hello, World!", max_length=20)) => print(make_slug("Hello, World!", max_length=20))
@ doc-readme-wrong-arg print(truncate("A very long headline", 12)) => print(truncate("A very long headline", limit=12))
@ rename mask_digits hidden hidden_indexes
@ reword """Count whitespace-separated words. => """Count the words in a text, splitting on whitespace.

## lv-doc-retry-policy retry.py README.md
@ doc-wrong-return float: A value between delay minus the spread and delay plus the spread. => float: The spread as an absolute number of seconds.
@ doc-wrong-raises ValueError: If attempt is less than 1. => IndexError: If attempt is less than 1.
@ doc-wrong-default base_delay (float): Delay after the first failure, in seconds. Defaults to 0.5. => base_delay (float): Delay after the first failure, in seconds. Defaults to 1.0.
@ doc-wrong-type policy (RetryPolicy): The policy that lists retryable types. => policy (dict): The policy that lists retryable types.
@ doc-swapped-params
- delay (float): The delay to adjust, in seconds.
-         spread (float): Fraction of the delay to vary by, from 0 to 1. Defaults to 0.2.
+ delay (float): Fraction of the delay to vary by, from 0 to 1. Defaults to 0.2.
+         spread (float): The delay to adjust, in seconds.
@ doc-wrong-summary """Tell whether an exception should trigger another attempt. => """Spread a delay randomly so that many clients do not retry together.
@ doc-phantom-param
- sleep (Callable): Called with each delay in seconds. Defaults to time.sleep.
+ sleep (Callable): Called with each delay in seconds. Defaults to time.sleep.
+         on_retry (Callable): Called after each failed attempt. Defaults to None.
@ doc-comment-drift # no pause after the final attempt => # pause after every attempt, including the final one
@ doc-readme-wrong-arg policy = RetryPolicy(attempts=5, base_delay=1.0) => policy = RetryPolicy(retries=5, base_delay=1.0)
@ doc-readme-removed-feature
- - `RetryError` is raised when every attempt fails.
+ - `RetryError` is raised when every attempt fails.
+ - `retry_async(func, policy)` is the asyncio version of `call_with_retry`.
@ rename call_with_retry last_error final_error
@ reword """Tell whether an exception should trigger another attempt. => """Decide if an exception should trigger another attempt.

## lv-doc-csv-ledger ledger.py README.md
@ doc-wrong-return Decimal: The amount, negative when the text is wrapped in parentheses. => Decimal: The amount as a string with two decimal places.
@ doc-wrong-raises FileNotFoundError: If the file does not exist. => PermissionError: If the file does not exist.
@ doc-wrong-default delimiter (str): The column separator. Defaults to ",". => delimiter (str): The column separator. Defaults to ";".
@ doc-wrong-type entries (list): The entries to total. => entries (dict): The entries to total.
@ doc-wrong-summary """Find the entry with the most negative amount. => """Add up all amounts.
@ doc-phantom-param
- entries (list): The entries to group.
+ entries (list): The entries to group.
+         year (int): Only include this calendar year. Defaults to None.
@ doc-tracker-id # sort by date only; rows on the same day keep file order => # sort by date only; rows on the same day keep file order (see #2041)
@ doc-readme-stale-call entries = load_ledger(Path("2026.csv"), delimiter=";") => entries = read_ledger(Path("2026.csv"), delimiter=";")
@ doc-readme-wrong-arg print(balance(by_category(entries, "rent"))) => print(balance(by_category(entries, name="rent")))
@ doc-readme-removed-feature
- - `largest_expense(entries)` finds the most negative entry.
+ - `largest_expense(entries)` finds the most negative entry.
+ - `to_json(entries)` serialises entries to JSON.
@ rename by_category wanted needle
@ reword """Add up all amounts. => """Sum every amount in the entries.

## lv-doc-rate-limiter limiter.py README.md
@ doc-wrong-return bool: True if the tokens were taken, False if the caller must wait. => bool: The number of tokens left after the call.
@ doc-wrong-raises ValueError: If cost is larger than the capacity. => RuntimeError: If cost is larger than the capacity.
@ doc-wrong-default
- bucket holds enough tokens.
-
-         Args:
-             cost (float): Tokens the action needs. Defaults to 1.0.
+ bucket holds enough tokens.
+
+         Args:
+             cost (float): Tokens the action needs. Defaults to 0.
@ doc-wrong-type capacity (float): Most tokens the bucket holds. Must be positive. => capacity (str): Most tokens the bucket holds. Must be positive.
@ doc-swapped-params
- capacity (float): Most tokens the bucket holds. Must be positive.
-         refill_per_second (float): Tokens added each second. Must be positive.
+ capacity (float): Tokens added each second. Must be positive.
+         refill_per_second (float): Most tokens the bucket holds. Must be positive.
@ doc-wrong-summary """Report the tokens in the bucket right now. => """Fill the bucket to capacity and restart the refill clock.
@ doc-phantom-param
- window_seconds (float): Length of the window in seconds.
+ window_seconds (float): Length of the window in seconds.
+         burst (int): Extra events allowed at the start of a window. Defaults to 0.
@ doc-comment-drift # forget events that have left the window => # keep every event so the full history stays available
@ doc-readme-stale-call if bucket.allow(cost=3): => if bucket.try_acquire(cost=3):
@ doc-readme-wrong-arg bucket = TokenBucket(capacity=10, refill_per_second=2.0) => bucket = TokenBucket(capacity=10, rate=2.0)
@ rename _refill gained refill_amount
@ reword """Fill the bucket to capacity and restart the refill clock.""" => """Refill the bucket to capacity and restart the refill clock."""

## lv-doc-timeparse durations.py README.md
@ doc-wrong-return int: The total number of seconds. => int: The total number of minutes.
@ doc-wrong-return str: For example "1 hour 30 minutes", or "1h30m" when short is true. => str: For example "90 minutes", or "90m" when short is true.
@ doc-wrong-raises ValueError: If seconds is negative. => OverflowError: If seconds is negative.
@ doc-wrong-default maximum (int): Largest allowed value. Defaults to 86400, one day. => maximum (int): Largest allowed value. Defaults to 3600, one hour.
@ doc-wrong-type text (str): A duration string accepted by parse_duration. => text (int): A duration string accepted by parse_duration.
@ doc-swapped-params
- minimum (int): Smallest allowed value. Defaults to 0.
-         maximum (int): Largest allowed value. Defaults to 86400, one day.
+ minimum (int): Largest allowed value. Defaults to 86400, one day.
+         maximum (int): Smallest allowed value. Defaults to 0.
@ doc-wrong-summary """Break seconds into hours, minutes and seconds. => """Convert a duration string into a timedelta.
@ doc-phantom-param
- *texts (str): Duration strings accepted by parse_duration.
+ *texts (str): Duration strings accepted by parse_duration.
+         separator (str): Text between the strings. Defaults to " ".
@ doc-tracker-id # largest unit first so the text reads left to right => # largest unit first so the text reads left to right (OPS-514)
@ doc-readme-stale-call total = add_durations("1h", "45m") => total = sum_durations("1h", "45m")
@ rename parse_duration leftover unparsed
@ reword """Add several duration strings together. => """Sum several duration strings.

## lv-doc-event-bus bus.py README.md
@ doc-wrong-return int: The number of handlers that ran without raising. => int: The number of handlers that were subscribed to the topic.
@ doc-wrong-return bool: True if the handler was registered, False otherwise. => bool: True if any handlers remain on the topic, False otherwise.
@ doc-wrong-raises ValueError: If the topic already has max_handlers handlers. => KeyError: If the topic already has max_handlers handlers.
@ doc-wrong-default max_handlers (int): Most handlers one topic may have. Defaults to 20. => max_handlers (int): Most handlers one topic may have. Defaults to 10.
@ doc-wrong-type payload (Any): Passed unchanged to each handler. Defaults to None. => payload (dict): Passed unchanged to each handler. Defaults to None.
@ doc-swapped-params
- topic (str): The topic name the handler was registered for.
-             handler (Callable): The handler to remove.
+ topic (str): The handler to remove.
+             handler (Callable): The topic name the handler was registered for.
@ doc-wrong-summary """List the topics that have at least one handler. => """Remove handlers.
@ doc-comment-drift # copy so a handler can unsubscribe itself while running => # iterate the live list so handler changes take effect at once
@ doc-readme-stale-call bus.subscribe("order.paid", print) => bus.on("order.paid", print)
@ doc-readme-removed-feature
- - `clear(topic=None)` removes the handlers of one topic, or of all topics.
+ - `clear(topic=None)` removes the handlers of one topic, or of all topics.
+ - `replay(topic)` re-sends the last payload of a topic.
@ rename publish delivered completed
@ reword """List the topics that have at least one handler. => """Return the topics that have at least one handler.

## lv-doc-config-loader settings.py README.md
@ doc-wrong-return bool: True for 1, true, yes or on; False for 0, false, no or off. => bool: True for 1, true, yes or on; False for anything else.
@ doc-wrong-raises KeyError: If the key is missing and no default was given. => ValueError: If the key is missing and no default was given.
@ doc-wrong-default environ (dict | None): The variables to scan. Defaults to os.environ. => environ (dict | None): The variables to scan. Defaults to an empty dict.
@ doc-wrong-type path (Path): The file to read. => path (dict): The file to read.
@ doc-swapped-params
- base (dict): The lower-priority settings.
-         override (dict): The higher-priority settings. Nested mappings merge key by key.
+ base (dict): The higher-priority settings. Nested mappings merge key by key.
+         override (dict): The lower-priority settings.
@ doc-wrong-summary """Collect environment variables that start with a prefix. => """Read an integer setting.
@ doc-phantom-param
- default (int | None): Returned when the key is missing. Defaults to None.
+ default (int | None): Returned when the key is missing. Defaults to None.
+         minimum (int): Smallest accepted value. Defaults to None.
@ doc-phantom-param
- prefix (str): The environment variable prefix. Defaults to "APP_".
+ prefix (str): The environment variable prefix. Defaults to "APP_".
+         strict (bool): Reject unknown keys. Defaults to False.
! load takes **overrides, so a documented `strict` can be passed as a setting and the docstring is not unambiguously wrong
@ doc-comment-drift # the file has the lowest priority, then the environment, then overrides => # overrides have the lowest priority, then the environment, then the file
@ doc-readme-stale-call config = load(Path("app.json"), prefix="MYAPP_", debug="no") => config = load_settings(Path("app.json"), prefix="MYAPP_", debug="no")
@ doc-readme-wrong-arg port = get_int(config, "port", default=8080) => port = get_int(config, "port", fallback=8080)
@ rename merge merged combined
@ reword """Read a boolean from text such as "yes" or "0". => """Interpret text such as "yes" or "0" as a boolean.
'''

register_lens(DOC, _DOC_SITES)
