"""Code-defect mutations and seed profiles for the three reactivity lenses.

`react-reactivity-review`, `vue-reactivity-review` and `angular-reactivity-review`
plant their defects in `.tsx`, `.vue` and `.ts` seeds. The site-table syntax, the
one-hunk rule and the blocked-site rule are those of `surface` (read its module
docstring); this module reuses its parser and `Defect` type and differs in two
ways. A seed is not Python, so a site's enclosing scope comes from a declaration
pattern, not an AST, and the clean rename derivative renames every whole-word
use of an identifier (`RenameIdentifier`) after checking the new name is free.

Site-table syntax is `surface`'s, except that the one-line form separates the old
and new text with ` ==> `, because the code itself holds `=>`. A one-line form
with nothing after the separator deletes the text.

Each seed is a clean file under `evals/fixtures/lv-*` that no reactivity rule
of its lens's contract fires on.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..core import (
    MutationKind,
    RenameIdentifier,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)
from ._edit import (
    FINDING_TEXT_FIELDS,
    ExactReplace,
    anchor_names,
    finding_ids,
    make_target,
    require_fixtures_dir,
)
from ._sites import line_of
from .surface import Defect, SeedSpec, TableSite, _changed_line

REACT = "react-reactivity-review"
VUE = "vue-reactivity-review"
ANGULAR = "angular-reactivity-review"
LENSES = (REACT, VUE, ANGULAR)

_ERROR = ("error",)
_ERROR_OR_WARNING = ("error", "warning")
_WARNING_OR_SUGGESTION = ("warning", "suggestion")

RENAME_LOCAL = {
    REACT: "react-rename-local",
    VUE: "vue-rename-local",
    ANGULAR: "ang-rename-local",
}
REWORD = {
    REACT: "react-reword-comment",
    VUE: "vue-reword-comment",
    ANGULAR: "ang-reword-comment",
}

# A line that opens a function, a component or a class method; the nearest one
# above a site names the scope a correct report quotes.
_SCOPE = re.compile(
    r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(?P<fn>\w+)"
    r"|^(?:export\s+)?const\s+(?P<arrow>\w+)\s*=\s*(?:async\s*)?(?:\(|function\b|memo\()"
    r"|^  (?:(?:private|public|protected|static|async)\s+)*(?P<method>\w+)\([^)]*\)"
    r"(?:\s*:\s*[^{]+)?\s*\{$"
)
_NOT_A_SCOPE = {"if", "for", "while", "switch", "catch", "constructor"}


def _defects(lens: str, section: str, rows: list[tuple]) -> tuple[Defect, ...]:
    return tuple(
        Defect(name, lens, summary, keywords, severities, section)
        for name, summary, keywords, severities in rows
    )


DEFECTS = (
    *_defects(
        REACT,
        "Detect",
        [
            (
                "react-missing-dep",
                "useEffect reads a value its dependency array leaves out",
                "dependency|dependencies|deps|stale|exhaustive|missing",
                _ERROR_OR_WARNING,
            ),
            (
                "react-empty-deps",
                "dependency array emptied although the hook reads props or state",
                "empty|dependency|dependencies|deps|stale|mount",
                _ERROR_OR_WARNING,
            ),
            (
                "react-no-deps-array",
                "useEffect has no dependency array, so it runs after every render",
                "dependency array|no dependency|without a dependency|every render|second argument|deps",
                _ERROR_OR_WARNING,
            ),
            (
                "react-whole-object-dep",
                "dependency array holds a whole object when the hook reads one field",
                "whole object|entire object|object|field|property|narrow|unnecessar",
                _WARNING_OR_SUGGESTION,
            ),
            (
                "react-setstate-in-render",
                "state set directly in the component body, during render",
                "render|during render|infinite|loop|re-render|body",
                _ERROR,
            ),
            (
                "react-effect-self-write",
                "useEffect writes a state variable that is in its own dependency array",
                "infinite|loop|self|writes|dependency|re-render|cascade",
                _ERROR,
            ),
            (
                "react-missing-cleanup",
                "timer, listener or subscription opened in an effect and never released",
                "cleanup|clean up|clear|remove|unsubscribe|leak|close|teardown",
                _ERROR_OR_WARNING,
            ),
            (
                "react-stale-timer",
                "timer callback reads state captured at mount instead of using an updater",
                "stale|closure|functional|updater|captur|setinterval|prev",
                _ERROR,
            ),
            (
                "react-context-unstable",
                "context provider value is a new object on every render",
                "context|provider|value|new object|every render|usememo|re-render",
                _ERROR_OR_WARNING,
            ),
            (
                "react-unstable-prop",
                "object passed to a child that depends on it is rebuilt on every render",
                "new reference|every render|unstable|inline|usememo|referential|identity|reference",
                _ERROR_OR_WARNING,
            ),
            (
                "react-callback-unmemoized",
                "callback passed to a memoized child is recreated on every render",
                "usecallback|memo|new function|every render|identity|re-render|defeat",
                _ERROR_OR_WARNING,
            ),
            (
                "react-ref-write-in-render",
                "ref written during render instead of in an effect",
                "ref|render|side effect|current|during render|effect",
                _ERROR_OR_WARNING,
            ),
        ],
    ),
    *_defects(
        VUE,
        "Detect",
        [
            (
                "vue-destructure-reactive",
                "reactive object destructured into plain, non-reactive copies",
                "destructur|reactivity|lose|loses|lost|plain|torefs|non-reactive|not reactive",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-spread-reactive",
                "reactive object spread into a new object, which stops tracking",
                "spread|reactivity|lose|loses|lost|plain|torefs|non-reactive|not reactive",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-reactive-primitive",
                "reactive() wraps a primitive, which it cannot track",
                "primitive|ref()|ref(|use ref|reactive\\(\\)|only wraps objects|cannot track",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-missing-value",
                "ref read without .value in script code",
                ".value|unwrap|ref|always truthy|not unwrapped|forgot|missing",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-composable-plain-arg",
                "reactive property passed to a composable as a plain value",
                "toref|plain value|current value|not reactive|reactivity|lose|loses|ref",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-watch-plain-source",
                "watch source is a plain value, so the handler never fires",
                "non-reactive|plain|getter|never fire|never runs|not reactive|source|reactive source",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-watch-no-deep",
                "watch of a ref holding a nested object lacks deep: true",
                "deep|nested|miss|mutation|not tracked|not detected",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-computed-side-effect",
                "computed getter performs a side effect",
                "side effect|side-effect|pure|computed|impure|unpredictable",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-computed-writes-state",
                "computed getter writes reactive state",
                "writes|write|mutat|side effect|pure|computed|setter",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-effect-self-write",
                "watchEffect writes a ref it also reads",
                "infinite|loop|self|writes|re-run|recursive|cycle",
                _ERROR,
            ),
            (
                "vue-listener-leak",
                "listener added in onMounted is never removed in onUnmounted",
                "onunmounted|unmount|remove|cleanup|clean up|leak|off|removeeventlistener",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-subscription-leak",
                "subscription opened in setup is never closed in onUnmounted",
                "onunmounted|unmount|close|unsubscribe|cleanup|clean up|leak|dispose",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-watch-stop-leak",
                "watcher created in a composable keeps no stop handle",
                "stop|handle|dispose|cleanup|clean up|leak|onscopedispose|unregister",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-undeclared-data",
                "property set at runtime that data() does not declare",
                "data()|declare|undeclared|reactive|not reactive|vue.set|retroactiv|up front",
                _ERROR_OR_WARNING,
            ),
            (
                "vue-store-direct-mutation",
                "Vuex state mutated directly instead of through a mutation",
                "mutation|commit|vuex|directly|bypass|store|state",
                _ERROR_OR_WARNING,
            ),
        ],
    ),
    *_defects(
        ANGULAR,
        "Detect",
        [
            (
                "ang-subscription-leak",
                "subscription is never ended when the component is destroyed",
                "takeuntil|unsubscribe|ngondestroy|leak|destroy|teardown|takeuntildestroyed",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-missing-unsubscribe",
                "ngOnDestroy no longer unsubscribes a stored subscription",
                "unsubscribe|ngondestroy|leak|destroy|teardown|subscription",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-nested-subscribe",
                "subscribe inside a subscribe callback instead of switchMap",
                "nested|switchmap|mergemap|concatmap|inside a subscribe|subscribe callback|flatten",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-onpush-mutation",
                "OnPush component mutates its own state in place",
                "onpush|mutat|in place|in-place|reference|markforcheck|immutab",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-zone-not-reentered",
                "callback outside the zone writes state without NgZone.run",
                "zone|ngzone|runoutsideangular|run(|change detection|re-enter|reenter",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-effect-self-write",
                "effect() writes a signal it also reads",
                "infinite|loop|self|writes|reads and writes|effect|cycle|recursive",
                _ERROR,
            ),
            (
                "ang-computed-side-effect",
                "computed() has a side effect",
                "side effect|side-effect|pure|computed|impure|unpredictable",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-signal-read-outside",
                "signal read once outside a reactive context and stored in a plain field",
                "outside|reactive context|plain|snapshot|stale|computed|loses|live|tracking",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-signal-mutated-in-place",
                "object held in a signal mutated in place",
                "in place|in-place|mutat|signal|update|reference|new object",
                _ERROR_OR_WARNING,
            ),
            (
                "ang-expression-changed",
                "bound state set in ngAfterViewInit",
                "expressionchanged|ngafterviewinit|after it has been checked|check|dev-mode|dev mode|change detection",
                _ERROR_OR_WARNING,
            ),
        ],
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


def parse_sites(table: str) -> list[SeedSpec]:
    """Read a site table: `##` seed lines, `@` sites, `- `/`+ ` block lines, `!` blocks."""
    specs: list[SeedSpec] = []
    entry: dict | None = None

    def close() -> None:
        nonlocal entry
        if entry is None:
            return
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
            stem, code = line[3:].split()
            specs.append(SeedSpec(stem, code, None))
        elif line.startswith("@ "):
            close()
            kind, _, rest = line[2:].partition(" ")
            if kind == "rename":
                specs[-1].rename = tuple(rest.split())  # type: ignore[assignment]
                continue
            old, arrow, new = rest.partition(" ==> ")
            if not arrow and rest.endswith(" ==>"):
                old, arrow = rest[: -len(" ==>")], " ==> "
            entry = {
                "kind": kind,
                "old": [old] if arrow else [],
                "new": [new] if arrow and new else [],
                "whole_lines": rest == "[lines]",
                "blocked": None,
            }
        elif entry is not None and (
            line.startswith(("- ", "+ ")) or line in {"-", "+"}
        ):
            entry["old" if line[0] == "-" else "new"].append(line[2:])
        elif entry is not None and line.startswith("! "):
            entry["blocked"] = line[2:]
        elif line.strip():
            raise ValueError(f"unreadable site-table line: {line!r}")
    close()
    return specs


def scope_names(text: str, line: int) -> tuple[str, ...]:
    """The nearest function, component or method declared above `line`."""
    lines = text.splitlines()
    for number in range(min(line, len(lines)), 0, -1):
        found = _SCOPE.match(lines[number - 1])
        if found:
            name = found.group("fn") or found.group("arrow") or found.group("method")
            if name not in _NOT_A_SCOPE:
                return anchor_names(name)
    return ()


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
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=FINDING_TEXT_FIELDS,
                provenance=defect.provenance,
                names=scope_names(text, line),
            )
        )
    return tuple(targets)


def _rename_target(spec: SeedSpec, text: str, lens: str) -> Target:
    scope, old, new = spec.rename  # type: ignore[misc]
    summary = f"`{old}` of {scope} renamed to `{new}`"
    if re.search(rf"\b{re.escape(new)}\b", text):
        return Target(summary, blocked=f"{spec.code} already uses the name `{new}`")
    return Target(summary, edits=(RenameIdentifier(old, new),))


def seed_profile(
    spec: SeedSpec, lens: str, fixtures_dir: Path | None = None
) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    path = fixtures_dir / spec.stem / spec.code
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    targets = {
        kind: defect_targets(DEFECT_BY_NAME[kind], spec.code, text, sites)
        for kind, sites in spec.sites.items()
    }
    if spec.rename:
        targets[RENAME_LOCAL[lens]] = (_rename_target(spec, text, lens),)
    if spec.reword:
        reword = spec.reword
        targets[REWORD[lens]] = (
            Target(
                f"wording of {spec.code} line {line_of(text, reword.old)} changed, meaning kept",
                edits=(ExactReplace(spec.code, reword.old, reword.new),),
            ),
        )
    return SeedProfile(
        stem=spec.stem, agent=lens, targets=targets, verdicts=("pass", "fail")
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


_REACT_SITES = r"""
## lv-react-live-metrics MetricsPanel.tsx
@ react-missing-dep }, [endpoint, refreshMs]); ==> }, [endpoint]);
@ react-empty-deps }, [endpoint, refreshMs]); ==> }, []);
@ react-no-deps-array }, [endpoint, refreshMs]); ==> });
@ react-missing-cleanup [lines]
-     return () => {
-       cancelled = true;
-       clearInterval(timer);
-     };
@ react-missing-cleanup [lines]
-     return () => clearInterval(tick);
@ react-missing-cleanup [lines]
-     return () => {
-       window.removeEventListener("online", goOnline);
-       window.removeEventListener("offline", goOffline);
-     };
@ react-stale-timer setSecondsSince((s) => s + 1); ==> setSecondsSince(secondsSince + 1);
@ react-missing-dep }, [overLimit, onAlert]); ==> }, [overLimit]);
@ react-empty-deps b.value - a.value), [metrics]); ==> b.value - a.value), []);
@ react-callback-unmemoized const handlePick = useCallback((id: string) => setSelected(id), []); ==> const handlePick = (id: string) => setSelected(id);
@ react-setstate-in-render [lines]
-   const sorted = useMemo(() => [...metrics].sort((a, b) => b.value - a.value), [metrics]);
+   const sorted = useMemo(() => [...metrics].sort((a, b) => b.value - a.value), [metrics]);
+   if (selected && !metrics.some((m) => m.id === selected)) setSelected(null);
@ react-effect-self-write }, [sorted]); ==> }, [sorted, history]);
@ react-context-unstable const limitValue = useMemo(() => ({ limit }), [limit]); ==> const limitValue = { limit };
@ react-unstable-prop const chartOptions = useMemo(() => ({ max: limit * 2 }), [limit]); ==> const chartOptions = { max: limit * 2 };
@ rename MetricsPanel secondsSince elapsedSeconds
@ reword /** Polls a metrics endpoint, shows an offline banner and raises alerts above a limit. */ ==> /** Polls a metrics endpoint, shows an offline banner, and alerts on values above a limit. */

## lv-react-chat-room ChatRoom.tsx
@ react-missing-dep }, [roomId, token]); ==> }, [roomId]);
@ react-empty-deps }, [roomId, token]); ==> }, []);
@ react-missing-cleanup [lines]
-     return () => {
-       socket.close();
-     };
@ react-missing-cleanup [lines]
-     return () => clearInterval(id);
@ react-missing-cleanup return () => clearTimeout(timer); ==> 
@ react-missing-cleanup [lines]
-     return () => {
-       window.removeEventListener("scroll", onScroll);
-     };
@ react-stale-timer setConnectedSeconds((s) => s + 1); ==> setConnectedSeconds(connectedSeconds + 1);
@ react-whole-object-dep }, [user.name, roomId]); ==> }, [user, roomId]);
@ react-whole-object-dep }, [roomId, user.id]); ==> }, [roomId, user]);
@ react-effect-self-write }, [roomId, messages]); ==> }, [roomId, messages, readCounts]);
@ react-ref-write-in-render [lines]
-   useEffect(() => {
-     latestOnMessage.current = onMessage;
-   });
+   latestOnMessage.current = onMessage;
@ react-setstate-in-render [lines]
-   const trimmed = messages.length > 200 ? messages.slice(-200) : messages;
+   const trimmed = messages.length > 200 ? messages.slice(-200) : messages;
+   if (messages.length > 500) setMessages(trimmed);
@ react-callback-unmemoized [lines]
-   const handleSend = useCallback(
-     (text: string) => socketRef.current?.send(JSON.stringify({ text, author: user.name })),
-     [user.name],
-   );
+   const handleSend = (text: string) =>
+     socketRef.current?.send(JSON.stringify({ text, author: user.name }));
@ react-context-unstable const session = useMemo(() => ({ roomId, userName: user.name }), [roomId, user.name]); ==> const session = { roomId, userName: user.name };
@ react-no-deps-array }, [roomId, user.id]); ==> });
@ rename ChatRoom trimmed visibleMessages
@ reword /** A chat room view: live messages over a socket, a typing indicator and unread counts. */ ==> /** Chat room view with live messages from a socket, a typing indicator and unread counts. */

## lv-react-checkout-wizard CheckoutWizard.tsx
@ react-unstable-prop const lookup = useMemo(() => ({ postcode: address.postcode }), [address.postcode]); ==> const lookup = { postcode: address.postcode };
@ react-context-unstable const stepValue = useMemo(() => ({ step, total: 3 }), [step]); ==> const stepValue = { step, total: 3 };
@ react-callback-unmemoized const next = useCallback(() => setStep((s) => Math.min(s + 1, 2)), []); ==> const next = () => setStep((s) => Math.min(s + 1, 2));
@ react-callback-unmemoized const back = useCallback(() => setStep((s) => Math.max(s - 1, 0)), []); ==> const back = () => setStep((s) => Math.max(s - 1, 0));
@ react-missing-cleanup return () => clearTimeout(timer); ==> 
@ react-missing-cleanup [lines]
-     }, 5000);
-     return () => clearInterval(id);
+     }, 5000);
@ react-missing-cleanup return () => document.removeEventListener("keydown", onKey); ==> 
@ react-missing-dep }, [idleSeconds, onCancel]); ==> }, [idleSeconds]);
@ react-missing-dep [cartId, address, onComplete]); ==> [cartId, onComplete]);
@ react-empty-deps [cartId, address, onComplete]); ==> []);
@ react-empty-deps }, [onCancel]); ==> }, []);
@ react-no-deps-array }, [idleSeconds, onCancel]); ==> });
@ react-stale-timer setIdleSeconds((s) => s + 1); ==> setIdleSeconds(idleSeconds + 1);
@ react-setstate-in-render [lines]
-   const lookup = useMemo(() => ({ postcode: address.postcode }), [address.postcode]);
+   const lookup = useMemo(() => ({ postcode: address.postcode }), [address.postcode]);
+   if (address.line1 === "" && suggestions.length > 0) setSuggestions([]);
@ react-ref-write-in-render [lines]
-   useEffect(() => {
-     draftRef.current = address;
-   }, [address]);
+   draftRef.current = address;
@ react-effect-self-write [lines]
-     setSuggestions((current) => current.filter((s) => s.startsWith(address.line1.slice(0, 1))));
-   }, [address.line1]);
+     setSuggestions((current) => current.filter((s) => s.startsWith(address.line1.slice(0, 1))));
+   }, [address.line1, suggestions]);
@ react-whole-object-dep [lines]
-     return () => clearTimeout(timer);
-   }, [address.line1]);
+     return () => clearTimeout(timer);
+   }, [address]);
@ rename CheckoutWizard stepValue stepContext
@ reword /** A three-step checkout form with a debounced address lookup and an autosaved draft. */ ==> /** Three-step checkout form with a debounced address lookup and an autosaved draft. */

## lv-react-notifications NotificationCenter.tsx
@ react-missing-cleanup [lines]
-     return unsubscribe;
+     return undefined;
@ react-missing-cleanup [lines]
-     return () => {
-       source.close();
-     };
@ react-missing-cleanup return () => document.removeEventListener("visibilitychange", onChange); ==> 
@ react-missing-cleanup [lines]
-     }, 30000);
-     return () => clearInterval(id);
+     }, 30000);
@ react-missing-dep }, [feedUrl, userId]); ==> }, [feedUrl]);
@ react-missing-dep }, [pollCount, userId]); ==> }, [pollCount]);
@ react-empty-deps }, [store]); ==> }, []);
@ react-empty-deps }, [feedUrl, userId]); ==> }, []);
@ react-no-deps-array }, [pollCount, userId]); ==> });
@ react-stale-timer setPollCount((n) => n + 1); ==> setPollCount(pollCount + 1);
@ react-effect-self-write }, [notices]); ==> }, [notices, dismissed]);
@ react-callback-unmemoized [lines]
-   const handleOpen = useCallback(
-     (id: string) => {
-       setDismissed((ids) => [...ids, id]);
-       onOpen(id);
-     },
-     [onOpen],
-   );
+   const handleOpen = (id: string) => {
+     setDismissed((ids) => [...ids, id]);
+     onOpen(id);
+   };
@ react-context-unstable const badge = useMemo(() => ({ unread }), [unread]); ==> const badge = { unread };
@ react-setstate-in-render [lines]
-   const unread = useMemo(() => notices.filter((n) => !n.read).length, [notices]);
+   const unread = useMemo(() => notices.filter((n) => !n.read).length, [notices]);
+   if (unread > 99 && dismissed.length === 0) setDismissed(notices.slice(99).map((n) => n.id));
@ react-empty-deps [notices, dismissed]); ==> []);
@ rename NotificationCenter shown visibleNotices
@ reword /** A notification bell: a live feed, desktop alerts and a badge that follows the tab's visibility. */ ==> /** Notification bell with a live feed, desktop alerts and a badge that follows the tab's visibility. */

## lv-react-search-results SearchResults.tsx
@ react-missing-cleanup return () => clearTimeout(timer); ==> 
@ react-missing-cleanup [lines]
-     return () => {
-       controller.abort();
-     };
! the contract names timers, listeners, sockets and subscriptions, not request cancellation, so a missing abort is not an unambiguous finding
@ react-missing-cleanup return () => clearInterval(id); ==> 
@ react-missing-cleanup return () => window.removeEventListener("keydown", onKey); ==> 
@ react-missing-dep }, [endpoint, debounced]); ==> }, [debounced]);
@ react-empty-deps }, [endpoint, debounced]); ==> }, []);
@ react-empty-deps }, [query]); ==> }, []);
@ react-no-deps-array }, [debounced]); ==> });
@ react-no-deps-array }, [loading]); ==> });
@ react-stale-timer setSlowSeconds((s) => s + 1); ==> setSlowSeconds(slowSeconds + 1);
@ react-effect-self-write }, [products, filters]); ==> }, [products, filters, shown]);
@ react-unstable-prop const filters = useMemo(() => ({ category, maxPrice }), [category, maxPrice]); ==> const filters = { category, maxPrice };
@ react-callback-unmemoized const handleSelect = useCallback((product: Product) => onSelect(product), [onSelect]); ==> const handleSelect = (product: Product) => onSelect(product);
@ react-missing-dep const cheapest = useMemo(() => Math.min(...products.map((p) => p.price), maxPrice), [products, maxPrice]); ==> const cheapest = useMemo(() => Math.min(...products.map((p) => p.price), maxPrice), [products]);
@ react-setstate-in-render [lines]
-   const cheapest = useMemo(() => Math.min(...products.map((p) => p.price), maxPrice), [products, maxPrice]);
+   const cheapest = useMemo(() => Math.min(...products.map((p) => p.price), maxPrice), [products, maxPrice]);
+   if (maxPrice < cheapest) setMaxPrice(cheapest);
@ rename SearchResults categories categoryOptions
@ reword /** A product search box with a debounced query, cancellable requests and client-side filters. */ ==> /** Product search box with a debounced query, cancellable requests and client-side filters. */

## lv-react-auth-provider AuthProvider.tsx
@ react-missing-cleanup return () => clearTimeout(timer); ==> 
@ react-missing-cleanup [lines]
-     return () => {
-       window.removeEventListener("storage", onStorage);
-     };
@ react-missing-cleanup [lines]
-     }, 60000);
-     return () => clearInterval(id);
+     }, 60000);
@ react-missing-dep }, [session, apiBase]); ==> }, [session]);
@ react-missing-dep }, [refreshFailures, signOut]); ==> }, [refreshFailures]);
@ react-missing-dep }, [session, signOut]); ==> }, [session]);
@ react-missing-dep }, [apiBase, session?.userId]); ==> }, [apiBase]);
@ react-empty-deps }, [session, apiBase]); ==> }, []);
@ react-empty-deps }, [session, signOut]); ==> }, []);
@ react-no-deps-array }, [apiBase, session?.userId]); ==> });
@ react-whole-object-dep }, [apiBase, session?.userId]); ==> }, [apiBase, session]);
@ react-context-unstable const value = useMemo(() => ({ session, signIn, signOut }), [session, signIn, signOut]); ==> const value = { session, signIn, signOut };
@ react-setstate-in-render [lines]
-   const lastRefresh = useRef(Date.now());
+   const lastRefresh = useRef(Date.now());
+   if (session && session.expiresAt < Date.now()) setSession(null);
@ react-ref-write-in-render [lines]
-   const lastRefresh = useRef(Date.now());
+   const lastRefresh = useRef(Date.now());
+   lastRefresh.current = session ? lastRefresh.current : 0;
@ rename AuthProvider delay refreshDelayMs
@ reword /** Holds the signed-in user, refreshes the access token before it expires and syncs sign-out across tabs. */ ==> /** Holds the signed-in user, renews the access token before it expires and syncs sign-out across tabs. */

## lv-react-map-markers MapMarkers.tsx
@ react-missing-cleanup return () => observer.disconnect(); ==> 
@ react-missing-cleanup return () => navigator.geolocation.clearWatch(watchId); ==> 
@ react-missing-cleanup return () => clearInterval(id); ==> 
@ react-missing-cleanup return () => window.removeEventListener("resize", onResize); ==> 
@ react-missing-dep }, [markers, zoom, viewport]); ==> }, [markers]);
@ react-missing-dep }, [markers, driver]); ==> }, [markers]);
@ react-empty-deps }, [markers, zoom, viewport]); ==> }, []);
@ react-empty-deps }, [markers]); ==> }, []);
@ react-no-deps-array }, [markers, zoom, viewport]); ==> });
@ react-stale-timer setFrame((f) => (f + 1) % 60); ==> setFrame((frame + 1) % 60);
@ react-effect-self-write }, [markers]); ==> }, [markers, pinned]);
@ react-unstable-prop const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]); ==> const legendStyle = { color: "#334", size: zoom * 2 };
@ react-callback-unmemoized [lines]
-   const handleClick = useCallback(
-     (marker: Marker) => {
-       setPinned((ids) => [...ids, marker.id]);
-       onMarkerClick(marker);
-     },
-     [onMarkerClick],
-   );
+   const handleClick = (marker: Marker) => {
+     setPinned((ids) => [...ids, marker.id]);
+     onMarkerClick(marker);
+   };
@ react-setstate-in-render [lines]
-   const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]);
+   const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]);
+   if (pinned.length > markers.length) setPinned([]);
@ rename MapMarkers nearest closestMarker
@ reword /** Plots delivery markers on a canvas map that follows the container size and the driver's position. */ ==> /** Plots delivery markers on a canvas map that tracks the container size and the driver's position. */

## lv-react-video-player VideoPlayer.tsx
@ react-missing-cleanup [lines]
-     return () => {
-       video.removeEventListener("timeupdate", onTime);
-       video.removeEventListener("play", onPlay);
-       video.removeEventListener("pause", onPause);
-       video.removeEventListener("waiting", onWaiting);
-       video.removeEventListener("playing", onPlaying);
-       video.removeEventListener("ended", onFinish);
-     };
@ react-missing-cleanup [lines]
-     }, 5000);
-     return () => clearInterval(id);
+     }, 5000);
@ react-missing-cleanup [lines]
-     }, 1000);
-     return () => clearInterval(id);
+     }, 1000);
@ react-missing-cleanup return () => window.removeEventListener("keydown", onKey); ==> 
@ react-missing-dep }, [resumeAt, autoplay]); ==> }, [resumeAt]);
@ react-missing-dep }, [playing, videoId]); ==> }, [playing]);
@ react-empty-deps }, [playing]); ==> }, []);
@ react-empty-deps }, [buffering]); ==> }, []);
@ react-no-deps-array }, [resumeAt, autoplay]); ==> });
@ react-stale-timer setBufferedSeconds((s) => s + 1); ==> setBufferedSeconds(bufferedSeconds + 1);
@ react-ref-write-in-render [lines]
-   useEffect(() => {
-     onEndedRef.current = onEnded;
-   }, [onEnded]);
+   onEndedRef.current = onEnded;
@ react-context-unstable const playback = useMemo(() => ({ position, playing }), [position, playing]); ==> const playback = { position, playing };
@ react-callback-unmemoized [lines]
-   const handleSeek = useCallback((to: number) => {
-     if (videoRef.current) videoRef.current.currentTime = to;
-   }, []);
+   const handleSeek = (to: number) => { if (videoRef.current) videoRef.current.currentTime = to; };
@ react-setstate-in-render [lines]
-   const playback = useMemo(() => ({ position, playing }), [position, playing]);
+   const playback = useMemo(() => ({ position, playing }), [position, playing]);
+   if (position > 0 && resumeAt === null) setResumeAt(position);
@ rename VideoPlayer bufferedSeconds stalledSeconds
@ reword /** A video player that tracks playback position, buffering and a resume point saved per video. */ ==> /** Video player that tracks playback position, buffering and a resume point saved per video. */
"""

_VUE_SITES = r"""
## lv-vue-cart-summary CartSummary.vue
@ vue-destructure-reactive const { items, coupon } = toRefs(state); ==> const { items, coupon } = state;
@ vue-destructure-reactive const { cartId, currency } = toRefs(props); ==> const { cartId, currency } = props;
@ vue-composable-plain-arg useDebounced(toRef(state, "coupon"), 300) ==> useDebounced(state.coupon, 300)
@ vue-watch-plain-source watch(() => props.cartId, refresh, { immediate: true }); ==> watch(props.cartId, refresh, { immediate: true });
@ vue-missing-value if (loading.value) return; ==> if (loading) return;
@ vue-missing-value emit("checkout", total.value); ==> emit("checkout", total);
@ vue-computed-side-effect const itemCount = computed(() => items.value.length); ==> const itemCount = computed(() => { analytics.track("cart-viewed"); return items.value.length; });
@ vue-computed-writes-state const hasCoupon = computed(() => coupon.value.length > 0); ==> const hasCoupon = computed(() => { status.value = "coupon"; return coupon.value.length > 0; });
@ vue-effect-self-write [lines]
- watch(items, (list) => {
-   history.value = [...history.value, list.length];
- });
+ watchEffect(() => {
+   history.value = [...history.value, items.value.length];
+ });
@ vue-listener-leak [lines]
- onUnmounted(() => window.removeEventListener("online", syncCart));
@ vue-subscription-leak [lines]
- onUnmounted(() => source.close());
@ vue-watch-no-deep watch(draft, persistDraft, { deep: true }); ==> watch(draft, persistDraft);
@ vue-reactive-primitive const attempts = ref(0); ==> const attempts = reactive(0);
@ rename CartSummary refresh reloadCart
@ reword <!-- Shopping cart summary: line items, a debounced coupon check and live stock notices. --> ==> <!-- Cart summary showing line items, a debounced coupon check and live stock notices. -->

## lv-vue-session-composables useSession.ts
@ vue-spread-reactive return { ...toRefs(state), reset }; ==> return { ...state, reset };
@ vue-destructure-reactive const { query, page } = toRefs(filters); ==> const { query, page } = filters;
@ vue-composable-plain-arg useDebounced(toRef(filters, "query"), 250) ==> useDebounced(filters.query, 250)
@ vue-watch-plain-source watch(() => filters.page, load); ==> watch(filters.page, load);
@ vue-reactive-primitive const pending = ref(0); ==> const pending = reactive(0);
@ vue-reactive-primitive const online = ref(false); ==> const online = reactive(false);
@ vue-missing-value if (!connected.value) return; ==> if (!connected) return;
@ vue-missing-value busy: computed(() => pending.value > 0) ==> busy: computed(() => pending > 0)
@ vue-missing-value results.value = await fetchPage(debounced.value, page.value); ==> results.value = await fetchPage(debounced, page.value);
@ vue-watch-stop-leak [lines]
-   const stop = watch(source, save);
-   onScopeDispose(stop);
+   watch(source, save);
@ vue-watch-stop-leak [lines]
-   );
-   onScopeDispose(stop);
-   return { preferences, saved };
+   );
+   return { preferences, saved };
@ vue-watch-no-deep [lines]
-     { deep: true },
@ vue-computed-side-effect const isAdmin = computed(() => user.value.roles.includes("admin")); ==> const isAdmin = computed(() => { bus.emit("admin:checked"); return user.value.roles.includes("admin"); });
@ vue-computed-writes-state const label = computed(() => `${user.value.name} (${user.value.roles.length} roles)`); ==> const label = computed(() => { lastChecked.value = Date.now(); return `${user.value.name} (${user.value.roles.length} roles)`; });
@ vue-effect-self-write [lines]
- watch(events, (list) => {
-     counts.value = [...counts.value, list.length];
-   });
+ watchEffect(() => {
+     counts.value = [...counts.value, events.value.length];
+   });
@ vue-listener-leak [lines]
-   onUnmounted(() => bus.off("presence:join", onJoin));
@ vue-listener-leak [lines]
-   onUnmounted(() => bus.off("presence:leave", onLeave));
@ vue-listener-leak [lines]
-   onUnmounted(() => {
-     window.removeEventListener("online", update);
-     window.removeEventListener("offline", update);
-   });
@ vue-subscription-leak [lines]
-   onUnmounted(() => feed.close());
@ rename useLiveFeed feed stream
@ reword /** Composables for a signed-in session: filters, autosave, presence and a live feed. */ ==> /** Composables for a signed-in session: filters, autosave, presence, preferences and a live feed. */

## lv-vue-task-board TaskBoard.vue
@ vue-destructure-reactive const { columns } = toRefs(board); ==> const { columns } = board;
@ vue-destructure-reactive const { projectId, readonly } = toRefs(props); ==> const { projectId, readonly } = props;
@ vue-composable-plain-arg useSelection(toRef(board, "owner")) ==> useSelection(board.owner)
@ vue-watch-plain-source watch(() => board.filter, applyFilter); ==> watch(board.filter, applyFilter);
@ vue-watch-plain-source watch(taskCount, (count) => { ==> watch(taskCount.value, (count) => {
@ vue-missing-value saving.value += 1; ==> saving += 1;
@ vue-missing-value loads.value += 1; ==> loads += 1;
@ vue-missing-value board.columns = await fetchBoard(projectId.value); ==> board.columns = await fetchBoard(projectId);
@ vue-missing-value const canDrag = computed(() => !readonly.value && saving.value === 0); ==> const canDrag = computed(() => !readonly.value && saving === 0);
@ vue-reactive-primitive const saving = ref(0); ==> const saving = reactive(0);
@ vue-reactive-primitive const loads = ref(0); ==> const loads = reactive(0);
@ vue-computed-side-effect const taskCount = computed(() => columns.value.reduce((sum, column) => sum + column.tasks.length, 0)); ==> const taskCount = computed(() => { console.info("recount"); fetch("/api/metrics/recount"); return columns.value.reduce((sum, column) => sum + column.tasks.length, 0); });
@ vue-computed-writes-state const ownerLabel = computed(() => (board.owner ? `Tasks of ${board.owner}` : "All tasks")); ==> const ownerLabel = computed(() => { loads.value += 1; return board.owner ? `Tasks of ${board.owner}` : "All tasks"; });
@ vue-watch-no-deep watch(settings, (next) => localStorage.setItem("board-settings", JSON.stringify(next)), { deep: true }); ==> watch(settings, (next) => localStorage.setItem("board-settings", JSON.stringify(next)));
@ vue-effect-self-write [lines]
- watch(taskCount, (count) => {
-   digest.value = [...digest.value, count];
- });
+ watchEffect(() => {
+   digest.value = [...digest.value, taskCount.value];
+ });
@ vue-listener-leak [lines]
- onBeforeUnmount(() => window.removeEventListener("keydown", onKey));
@ vue-listener-leak [lines]
- onBeforeUnmount(() => bus.off("task:moved", onMoved));
@ vue-subscription-leak [lines]
- onBeforeUnmount(() => socket.close());
@ rename TaskBoard needle searchText
@ reword <!-- Kanban board for one project: filtered columns, drag and drop, and a live activity stream. --> ==> <!-- Kanban board for a project with filtered columns, drag and drop, and a live activity stream. -->

## lv-vue-chat-panel ChatPanel.vue
@ vue-undeclared-data [lines]
-       selected: null as string | null,
@ vue-undeclared-data [lines]
-       lastReadAt: 0,
@ vue-undeclared-data [lines]
-       typingUsers: [] as string[],
@ vue-undeclared-data [lines]
-       connected: false,
@ vue-store-direct-mutation this.$store.commit("addMessage", message); ==> this.$store.state.messages.push(message);
@ vue-store-direct-mutation this.$store.commit("clearUnread"); ==> this.$store.state.unread = 0;
@ vue-listener-leak [lines]
-     window.removeEventListener("focus", this.markRead);
@ vue-listener-leak [lines]
-     bus.off("ticket:closed", this.onClosed);
@ vue-subscription-leak [lines]
-     this.socket?.close();
-   },
-   methods: {
+   },
+   methods: {
@ vue-computed-side-effect [lines]
-       return this.connected && this.draft.trim().length > 0;
+       fetch("/api/chat/can-send-check", { method: "POST" });
+       return this.connected && this.draft.trim().length > 0;
@ vue-computed-writes-state [lines]
-       return `${this.messages.length} messages, ${this.unread} unread`;
+       this.lastReadAt = Date.now();
+       return `${this.messages.length} messages, ${this.unread} unread`;
@ vue-watch-no-deep [lines]
-     settings: { handler: "persistSettings", deep: true },
+     settings: { handler: "persistSettings" },
@ rename ChatPanel next nextSettings
@ reword <!-- Support chat panel: message list, unread badge and a socket that follows the open ticket. --> ==> <!-- Support chat panel with a message list, an unread badge and a socket that follows the open ticket. -->

## lv-vue-inventory-table InventoryTable.vue
@ vue-undeclared-data [lines]
-       editQty: 0,
@ vue-undeclared-data [lines]
-       lastSync: 0,
@ vue-undeclared-data [lines]
-       sortDesc: false,
@ vue-undeclared-data [lines]
-       selectedSkus: [] as string[],
@ vue-store-direct-mutation this.$store.commit("setQuantity", { sku, qty: this.editQty }); ==> this.$store.state.quantities[sku] = this.editQty;
@ vue-store-direct-mutation this.$store.commit("setQuantity", update); ==> this.$store.state.quantities[update.sku] = update.qty;
@ vue-listener-leak [lines]
-     window.removeEventListener("beforeunload", this.flush);
@ vue-subscription-leak [lines]
-     this.feed?.close();
@ vue-computed-side-effect [lines]
-       return this.rows.filter((row) => row.qty < this.lowStockAt).length;
+       console.warn("low stock recount");
+       fetch("/api/inventory/low-stock-audit", { method: "POST" });
+       return this.rows.filter((row) => row.qty < this.lowStockAt).length;
@ vue-computed-writes-state [lines]
-       return `${this.rows.length} items, ${this.selectedSkus.length} selected`;
+       this.lastSync = Date.now();
+       return `${this.rows.length} items, ${this.selectedSkus.length} selected`;
@ vue-watch-no-deep [lines]
-     prefs: { handler: "savePrefs", deep: true },
+     prefs: { handler: "savePrefs" },
@ rename InventoryTable direction sortSign
@ reword <!-- Warehouse inventory table with sorting, row selection, inline edits and a live stock feed. --> ==> <!-- Warehouse inventory table with sorting, row selection, inline edits and a live feed of stock changes. -->

## lv-vue-live-prices useLivePrices.ts
@ vue-subscription-leak [lines]
-   onUnmounted(() => ticker.close());
@ vue-missing-value errors.value += 1; ==> errors += 1;
@ vue-missing-value const stale = computed(() => connected.value && latest.value !== null && now.value - latest.value.at > 30000); ==> const stale = computed(() => connected && latest.value !== null && now.value - latest.value.at > 30000);
@ vue-missing-value dirty.value = true; ==> dirty = true;
@ vue-reactive-primitive const errors = ref(0); ==> const errors = reactive(0);
@ vue-reactive-primitive const dirty = ref(false); ==> const dirty = reactive(false);
@ vue-computed-side-effect const latest = computed(() => Object.values(quotes).sort((a, b) => b.at - a.at)[0] ?? null); ==> const latest = computed(() => { ticker.send("ping"); return Object.values(quotes).sort((a, b) => b.at - a.at)[0] ?? null; });
@ vue-computed-writes-state const label = computed(() => (marketOpen.value ? "Market open" : "Market closed")); ==> const label = computed(() => { now.value = Date.now(); return marketOpen.value ? "Market open" : "Market closed"; });
@ vue-destructure-reactive const { symbols, filter } = toRefs(state); ==> const { symbols, filter } = state;
@ vue-composable-plain-arg useThrottled(toRef(state, "filter"), 200) ==> useThrottled(state.filter, 200)
@ vue-spread-reactive return { ...toRefs(state), shown, dirty, add, filter }; ==> return { ...state, shown, dirty, add, filter };
@ vue-watch-plain-source watch(() => state.symbols, async (next) => { ==> watch(state.symbols, async (next) => {
! state.symbols is a reactive array, which watch accepts as a source, so this is not a plain value
@ vue-watch-plain-source const stop = watch([open, close], () => { ==> const stop = watch([open.value, close.value], () => {
@ vue-watch-stop-leak [lines]
-   onScopeDispose(stop);
@ vue-watch-no-deep watch(settings, (next) => localStorage.setItem("alert-settings", JSON.stringify(next)), { deep: true }); ==> watch(settings, (next) => localStorage.setItem("alert-settings", JSON.stringify(next)));
@ vue-effect-self-write [lines]
- watch(fired, (list) => {
-     log.value = [...log.value, list.length];
-   });
+ watchEffect(() => {
+     log.value = [...log.value, fired.value.length];
+   });
@ vue-listener-leak [lines]
-   onUnmounted(() => priceBus.off("spike", onSpike));
@ rename useAlerts onSpike onPriceSpike
@ reword /** Composables that stream prices, keep a watchlist and track the market session. */ ==> /** Composables that stream prices, keep a watchlist, track the market session and raise alerts. */

## lv-vue-profile-editor ProfileEditor.vue
@ vue-destructure-reactive const { username, bio } = toRefs(form); ==> const { username, bio } = form;
@ vue-composable-plain-arg useDebounced(toRef(form, "username"), 400) ==> useDebounced(form.username, 400)
@ vue-composable-plain-arg useDirtyTracking(toRef(form, "bio")) ==> useDirtyTracking(form.bio)
@ vue-watch-plain-source watch(() => props.userId, () => { ==> watch(props.userId, () => {
@ vue-missing-value if (saving.value) return; ==> if (saving) return;
@ vue-missing-value saveCount.value += 1; ==> saveCount += 1;
@ vue-missing-value if (isDirty.value) event.preventDefault(); ==> if (isDirty) event.preventDefault();
@ vue-missing-value const canSave = computed(() => isDirty.value && available.value !== false && !saving.value); ==> const canSave = computed(() => isDirty.value && available.value !== false && !saving);
@ vue-reactive-primitive const progress = ref(0); ==> const progress = reactive(0);
@ vue-reactive-primitive const saving = ref(false); ==> const saving = reactive(false);
@ vue-computed-side-effect const bioLength = computed(() => bio.value.length); ==> const bioLength = computed(() => { localStorage.setItem("bio-length", String(bio.value.length)); return bio.value.length; });
@ vue-computed-writes-state const socialCount = computed(() => Object.values(draft.value.social).filter(Boolean).length); ==> const socialCount = computed(() => { form.dirty = true; return Object.values(draft.value.social).filter(Boolean).length; });
@ vue-watch-no-deep watch(draft, (next) => localStorage.setItem(`draft:${props.userId}`, JSON.stringify(next)), { deep: true }); ==> watch(draft, (next) => localStorage.setItem(`draft:${props.userId}`, JSON.stringify(next)));
@ vue-effect-self-write [lines]
- watch(saveCount, (count) => {
-   events.value = [...events.value, count];
- });
+ watchEffect(() => {
+   events.value = [...events.value, saveCount.value];
+ });
@ vue-listener-leak [lines]
- onUnmounted(() => window.removeEventListener("beforeunload", warnUnsaved));
@ vue-subscription-leak [lines]
- onUnmounted(() => channel.close());
@ rename ProfileEditor preview summaryLine
@ reword <!-- Profile editor: a nested draft, an avatar upload with progress and a live username check. --> ==> <!-- Profile editor with a nested draft, an avatar upload with progress and a live username check. -->

## lv-vue-alerts-panel AlertsPanel.vue
@ vue-destructure-reactive const { alerts, groupBy } = toRefs(store); ==> const { alerts, groupBy } = store;
@ vue-destructure-reactive const { team, showAcknowledged } = toRefs(props); ==> const { team, showAcknowledged } = props;
@ vue-composable-plain-arg useSelection(toRef(store, "query")) ==> useSelection(store.query)
@ vue-watch-plain-source watch(team, reload, { immediate: true }); ==> watch(team.value, reload, { immediate: true });
@ vue-watch-plain-source watch(() => store.query, (query) => selection.filter(query)); ==> watch(store.query, (query) => selection.filter(query));
@ vue-missing-value if (loading.value) return; ==> if (loading) return;
@ vue-missing-value failures.value += 1; ==> failures += 1;
@ vue-missing-value store.alerts = await fetchAlerts(team.value); ==> store.alerts = await fetchAlerts(team);
@ vue-missing-value const headline = computed(() => `${team.value}: ${highCount.value} high, ${visible.value.length} open`); ==> const headline = computed(() => `${team}: ${highCount.value} high, ${visible.value.length} open`);
@ vue-reactive-primitive const loading = ref(false); ==> const loading = reactive(false);
@ vue-reactive-primitive const failures = ref(0); ==> const failures = reactive(0);
@ vue-computed-side-effect const highCount = computed(() => visible.value.filter((alert) => alert.severity === "high").length); ==> const highCount = computed(() => { navigator.sendBeacon("/api/metrics/high-count"); return visible.value.filter((alert) => alert.severity === "high").length; });
@ vue-computed-writes-state const headline = computed(() => `${team.value}: ${highCount.value} high, ${visible.value.length} open`); ==> const headline = computed(() => { failures.value = 0; return `${team.value}: ${highCount.value} high, ${visible.value.length} open`; });
@ vue-watch-no-deep watch(prefs, (next) => localStorage.setItem("alert-prefs", JSON.stringify(next)), { deep: true }); ==> watch(prefs, (next) => localStorage.setItem("alert-prefs", JSON.stringify(next)));
@ vue-effect-self-write [lines]
- watch(visible, (list) => {
-   seenCounts.value = [...seenCounts.value, list.length];
- });
+ watchEffect(() => {
+   seenCounts.value = [...seenCounts.value, visible.value.length];
+ });
@ vue-listener-leak [lines]
- onBeforeUnmount(() => window.removeEventListener("resize", onResize));
@ vue-listener-leak [lines]
- onBeforeUnmount(() => alertBus.off("alert", onAlert));
@ vue-subscription-leak [lines]
- onBeforeUnmount(() => feed.close());
@ rename AlertsPanel onResize resizeHandler
@ reword <!-- Operations alert panel: grouped alerts, acknowledge actions and a live incident feed. --> ==> <!-- Operations alert panel with grouped alerts, acknowledge actions and a live incident feed. -->
"""

_ANGULAR_SITES = r"""
## lv-ang-order-board order-board.component.ts
@ ang-subscription-leak this.orderService.orders$.pipe(takeUntil(this.destroy$)).subscribe((orders) => { ==> this.orderService.orders$.subscribe((orders) => {
@ ang-subscription-leak this.orderService.stock$.pipe(takeUntil(this.destroy$)).subscribe((low) => { ==> this.orderService.stock$.subscribe((low) => {
@ ang-subscription-leak this.orderService.audit$.pipe(takeUntil(this.destroy$)).subscribe((entry) => { ==> this.orderService.audit$.subscribe((entry) => {
@ ang-subscription-leak [lines]
-       .pipe(takeUntil(this.destroy$))
@ ang-subscription-leak [lines]
-         takeUntil(this.destroy$),
@ ang-missing-unsubscribe [lines]
-     this.alertSub?.unsubscribe();
@ ang-missing-unsubscribe [lines]
-     this.detailSub?.unsubscribe();
-   }
+   }
@ ang-nested-subscribe [lines]
-     this.orderService.filters$
-       .pipe(
-         switchMap((filters) => this.orderService.search(filters)),
-         takeUntil(this.destroy$),
-       )
-       .subscribe((orders) => {
-         this.orders = orders;
-         this.cdr.markForCheck();
-       });
+     this.orderService.filters$.pipe(takeUntil(this.destroy$)).subscribe((filters) => {
+       this.orderService.search(filters).subscribe((found) => { this.orders = found; this.cdr.markForCheck(); });
+     });
@ ang-onpush-mutation [lines]
-     this.orders = [...this.orders, order];
-     this.cdr.markForCheck();
+     this.orders.push(order);
@ ang-onpush-mutation [lines]
-     this.orders = this.orders.filter((order) => order.id !== id);
-     this.cdr.markForCheck();
+     this.orders.splice(this.orders.findIndex((order) => order.id === id), 1);
@ ang-onpush-mutation [lines]
-     this.read = { ...this.read, [id]: true };
-     this.cdr.markForCheck();
+     this.read[id] = true;
@ ang-onpush-mutation [lines]
-     this.filters = { ...this.filters, status };
-     this.cdr.markForCheck();
+     this.filters.status = status;
@ ang-expression-changed [lines]
-     this.host.nativeElement.scrollTop = 0;
+     this.host.nativeElement.scrollTop = 0;
+     this.visibleCount = this.orders.length;
@ rename OrderBoardComponent entry auditEntry
@ reword /** Order board: the open orders of a shop, with a status filter and a live alert count. */ ==> /** Order board showing a shop's open orders with a status filter and a live alert count. */

## lv-ang-ticket-queue ticket-queue.component.ts
@ ang-subscription-leak [lines]
-     this.subscriptions.add(
-       this.search.valueChanges
-         .pipe(debounceTime(250), distinctUntilChanged(), switchMap((term) => this.ticketService.search(this.queueId, term)))
-         .subscribe((tickets) => {
-           this.tickets = tickets;
-           this.cdr.markForCheck();
-         }),
-     );
+     this.search.valueChanges
+       .pipe(debounceTime(250), distinctUntilChanged(), switchMap((term) => this.ticketService.search(this.queueId, term)))
+       .subscribe((tickets) => {
+         this.tickets = tickets;
+         this.cdr.markForCheck();
+       });
@ ang-subscription-leak [lines]
-     this.subscriptions.add(
-       this.ticketService.assignments$.subscribe((assignments) => {
-         this.workload = assignments;
-         this.assignedToMe = assignments["me"] ?? 0;
-         this.cdr.markForCheck();
-       }),
-     );
+     this.ticketService.assignments$.subscribe((assignments) => {
+       this.workload = assignments;
+       this.assignedToMe = assignments["me"] ?? 0;
+       this.cdr.markForCheck();
+     });
@ ang-subscription-leak [lines]
-     this.subscriptions.add(
-       this.ticketService.errors$.subscribe((message) => {
-         this.error = message;
-         this.cdr.markForCheck();
-       }),
-     );
+     this.ticketService.errors$.subscribe((message) => {
+       this.error = message;
+       this.cdr.markForCheck();
+     });
@ ang-subscription-leak [lines]
-     this.subscriptions.add(
-       this.ticketService.sla$.subscribe((count) => {
-         this.breached = count;
-         this.cdr.markForCheck();
-       }),
-     );
+     this.ticketService.sla$.subscribe((count) => {
+       this.breached = count;
+       this.cdr.markForCheck();
+     });
@ ang-subscription-leak [lines]
-     this.subscriptions.add(
-       this.ticketService.presence$.subscribe((count) => {
-         this.online = count;
-         this.cdr.markForCheck();
-       }),
-     );
+     this.ticketService.presence$.subscribe((count) => {
+       this.online = count;
+       this.cdr.markForCheck();
+     });
@ ang-missing-unsubscribe [lines]
-     this.subscriptions.unsubscribe();
@ ang-missing-unsubscribe [lines]
-     this.bulkSub?.unsubscribe();
@ ang-nested-subscribe [lines]
-         .pipe(debounceTime(250), distinctUntilChanged(), switchMap((term) => this.ticketService.search(this.queueId, term)))
-         .subscribe((tickets) => {
-           this.tickets = tickets;
-           this.cdr.markForCheck();
-         }),
+         .pipe(debounceTime(250), distinctUntilChanged())
+         .subscribe((term) => {
+           this.ticketService.search(this.queueId, term).subscribe((found) => { this.tickets = found; this.cdr.markForCheck(); });
+         }),
@ ang-nested-subscribe [lines]
-     this.bulkSub = this.ticketService.bulkUpdates$
-       .pipe(mergeMap((ids) => this.ticketService.reload(ids)))
-       .subscribe((reloaded) => {
-         this.tickets = this.tickets.map((ticket) => reloaded.find((r) => r.id === ticket.id) ?? ticket);
-         this.cdr.markForCheck();
-       });
+     this.bulkSub = this.ticketService.bulkUpdates$.subscribe((ids) => {
+       this.ticketService.reload(ids).subscribe((reloaded) => { this.tickets = this.tickets.map((ticket) => reloaded.find((r) => r.id === ticket.id) ?? ticket); this.cdr.markForCheck(); });
+     });
@ ang-onpush-mutation [lines]
-     this.tickets = this.tickets.filter((t) => t.id !== ticket.id);
-     this.cdr.markForCheck();
+     this.tickets.splice(this.tickets.indexOf(ticket), 1);
@ ang-onpush-mutation [lines]
-     this.tickets = [ticket, ...this.tickets];
-     this.cdr.markForCheck();
+     this.tickets.unshift(ticket);
@ ang-expression-changed [lines]
-     this.searchBox.nativeElement.focus();
+     this.searchBox.nativeElement.focus();
+     this.assignedToMe = this.tickets.length;
@ rename TicketQueueComponent reloaded refreshedTickets
@ reword /** Ticket queue: a searchable list of support tickets with assignment and a per-agent workload. */ ==> /** Ticket queue with a searchable list of support tickets, assignment and a per-agent workload. */

## lv-ang-fleet-map fleet-map.component.ts
@ ang-subscription-leak this.fleet.vehicles$.pipe(takeUntil(this.destroy$)).subscribe((vehicles) => { ==> this.fleet.vehicles$.subscribe((vehicles) => {
@ ang-subscription-leak this.fleet.zoom$.pipe(takeUntil(this.destroy$)).subscribe((zoom) => { ==> this.fleet.zoom$.subscribe((zoom) => {
@ ang-subscription-leak [lines]
-         takeUntil(this.destroy$),
@ ang-missing-unsubscribe [lines]
-     this.routeSub?.unsubscribe();
@ ang-nested-subscribe [lines]
-     this.fleet.selection$
-       .pipe(
-         switchMap((id) => this.fleet.details(id)),
-         takeUntil(this.destroy$),
-       )
-       .subscribe((details) => {
-         this.details = details;
-       });
+     this.fleet.selection$.pipe(takeUntil(this.destroy$)).subscribe((id) => {
+       this.fleet.details(id).subscribe((details) => { this.details = details; });
+     });
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.zoomLevel = this.map!.getZoom();
-         });
+         this.zoomLevel = this.map!.getZoom();
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.tileStatus = "loaded";
-         });
+         this.tileStatus = "loaded";
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.fps = this.frames;
-         });
+         this.fps = this.frames;
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.cacheReady = true;
-         });
+         this.cacheReady = true;
@ ang-zone-not-reentered [lines]
-       this.zone.run(() => {
-         this.address = result.label;
-       });
+       this.address = result.label;
@ ang-expression-changed [lines]
-     this.host.nativeElement.classList.add("ready");
+     this.host.nativeElement.classList.add("ready");
+     this.vehicleCount = this.vehicles.length;
@ rename FleetMapComponent loop animate
@ reword /** Fleet map: live vehicle positions on a map that renders outside Angular for speed. */ ==> /** Fleet map showing live vehicle positions, rendered outside Angular for speed. */

## lv-ang-chart-widget chart-widget.component.ts
@ ang-subscription-leak this.metrics.points$(this.metric).pipe(takeUntil(this.destroy$)).subscribe((points) => { ==> this.metrics.points$(this.metric).subscribe((points) => {
@ ang-subscription-leak this.metrics.threshold$.pipe(takeUntil(this.destroy$)).subscribe((threshold) => { ==> this.metrics.threshold$.subscribe((threshold) => {
@ ang-subscription-leak [lines]
-         takeUntil(this.destroy$),
@ ang-subscription-leak this.metrics.alerts$.pipe(takeUntil(this.destroy$)).subscribe((count) => { ==> this.metrics.alerts$.subscribe((count) => {
@ ang-missing-unsubscribe [lines]
-     this.resizeSub?.unsubscribe();
@ ang-missing-unsubscribe [lines]
-     this.annotationSub?.unsubscribe();
@ ang-nested-subscribe [lines]
-     this.metrics.range$
-       .pipe(
-         mergeMap((range) => this.metrics.window(this.metric, range)),
-         takeUntil(this.destroy$),
-       )
-       .subscribe((window) => {
-         this.rangeLabel = `${window.from} to ${window.to}`;
-       });
+     this.metrics.range$.pipe(takeUntil(this.destroy$)).subscribe((range) => {
+       this.metrics.window(this.metric, range).subscribe((window) => { this.rangeLabel = `${window.from} to ${window.to}`; });
+     });
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.hovered = label;
-         });
+         this.hovered = label;
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.rangeLabel = range.label;
-         });
+         this.rangeLabel = range.label;
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.loaded = true;
-         });
+         this.loaded = true;
@ ang-expression-changed [lines]
-     this.canvas.nativeElement.classList.add("chart");
+     this.canvas.nativeElement.classList.add("chart");
+     this.pixelRatio = window.devicePixelRatio;
@ rename ChartWidgetComponent blob imageBlob
@ reword /** Chart widget: a live metric chart with a threshold line, zoom controls and an export action. */ ==> /** Chart widget with a live metric chart, a threshold line, zoom controls and an export action. */

## lv-ang-cart-signals cart.component.ts
@ ang-effect-self-write this.history.update((entries) => [...entries.slice(-9), this.count()]); ==> this.history.set([...this.history().slice(-9), this.count()]);
@ ang-effect-self-write this.viewed.update((n) => n + 1); ==> this.viewed.set(this.viewed() + 1);
@ ang-computed-side-effect readonly count = computed(() => this.items().length); ==> readonly count = computed(() => { console.log("count read"); return this.items().length; });
@ ang-computed-side-effect readonly freeShipping = computed(() => this.subtotal() > 50); ==> readonly freeShipping = computed(() => { this.cartService.track("shipping-check"); return this.subtotal() > 50; });
@ ang-computed-side-effect readonly total = computed(() => this.subtotal() - this.discount() + this.shipping()); ==> readonly total = computed(() => { localStorage.setItem("cart-total", String(this.subtotal())); return this.subtotal() - this.discount() + this.shipping(); });
@ ang-signal-read-outside readonly count = computed(() => this.items().length); ==> readonly count = this.items().length;
@ ang-signal-read-outside readonly subtotal = computed(() => this.items().reduce((sum, item) => sum + item.price * item.quantity, 0)); ==> readonly subtotal = this.items().reduce((sum, item) => sum + item.price * item.quantity, 0);
@ ang-signal-read-outside readonly freeShipping = computed(() => this.subtotal() > 50); ==> readonly freeShipping = this.subtotal() > 50;
@ ang-signal-mutated-in-place this.items.update((list) => [...list, item]); ==> this.items().push(item);
@ ang-signal-mutated-in-place this.items.update((list) => list.filter((item) => item.id !== id)); ==> this.items().splice(this.items().findIndex((item) => item.id === id), 1);
@ ang-signal-mutated-in-place this.items.update((list) => list.map((item) => (item.id === id ? { ...item, quantity } : item))); ==> this.items().find((item) => item.id === id)!.quantity = quantity;
@ ang-signal-mutated-in-place this.settings.update((current) => ({ ...current, compact })); ==> this.settings().compact = compact;
@ ang-subscription-leak this.cartService.stock$.pipe(takeUntilDestroyed()).subscribe((count) => this.lowStock.set(count)); ==> this.cartService.stock$.subscribe((count) => this.lowStock.set(count));
@ ang-subscription-leak this.cartService.coupons$.pipe(takeUntilDestroyed()).subscribe((code) => this.coupon.set(code)); ==> this.cartService.coupons$.subscribe((code) => this.coupon.set(code));
@ ang-missing-unsubscribe [lines]
-     this.priceSub.unsubscribe();
@ rename CartComponent entries recent
@ reword /** Shopping cart built on signals: line items, a coupon discount and a free-shipping threshold. */ ==> /** Signal-based shopping cart with line items, a coupon discount and a free-shipping threshold. */

## lv-ang-stock-signals stock-panel.component.ts
@ ang-effect-self-write this.trail.update((steps) => [...steps.slice(-19), this.summary()]); ==> this.trail.set([...this.trail().slice(-19), this.summary()]);
@ ang-effect-self-write this.syncs.update((n) => n + 1); ==> this.syncs.set(this.syncs() + 1);
@ ang-computed-side-effect readonly lowCount = computed(() => this.products().filter((p) => p.onHand < this.threshold()).length); ==> readonly lowCount = computed(() => { this.stock.logCheck("low-count"); return this.products().filter((p) => p.onHand < this.threshold()).length; });
@ ang-computed-side-effect readonly totalUnits = computed(() => this.products().reduce((sum, p) => sum + p.onHand, 0)); ==> readonly totalUnits = computed(() => { console.debug("recomputing units"); return this.products().reduce((sum, p) => sum + p.onHand, 0); });
@ ang-computed-side-effect readonly alert = computed(() => this.lowCount() > 3); ==> readonly alert = computed(() => { document.body.classList.toggle("low-stock", this.lowCount() > 3); return this.lowCount() > 3; });
@ ang-signal-read-outside readonly totalUnits = computed(() => this.products().reduce((sum, p) => sum + p.onHand, 0)); ==> readonly totalUnits = this.products().reduce((sum, p) => sum + p.onHand, 0);
@ ang-signal-read-outside readonly alert = computed(() => this.lowCount() > 3); ==> readonly alert = this.lowCount() > 3;
@ ang-signal-mutated-in-place this.products.update((list) => list.map((p) => (p.sku === sku ? { ...p, onHand: p.onHand + quantity } : p))); ==> this.products().find((p) => p.sku === sku)!.onHand += quantity;
@ ang-signal-mutated-in-place this.products.update((list) => list.filter((p) => p.sku !== sku)); ==> this.products().splice(this.products().findIndex((p) => p.sku === sku), 1);
@ ang-signal-mutated-in-place this.filters.update((current) => ({ ...current, category })); ==> this.filters().category = category;
@ ang-subscription-leak this.stock.products$.pipe(takeUntilDestroyed()).subscribe((products) => this.products.set(products)); ==> this.stock.products$.subscribe((products) => this.products.set(products));
@ ang-subscription-leak this.stock.thresholds$.pipe(takeUntilDestroyed()).subscribe((value) => this.threshold.set(value)); ==> this.stock.thresholds$.subscribe((value) => this.threshold.set(value));
@ ang-missing-unsubscribe [lines]
-     this.feedSub?.unsubscribe();
@ ang-onpush-mutation [lines]
-     this.held = { ...this.held, [sku]: quantity };
-     this.cdr.markForCheck();
+     this.held[sku] = quantity;
@ ang-onpush-mutation [lines]
-     this.notes = this.notes.filter((n) => n !== note);
-     this.cdr.markForCheck();
+     this.notes.splice(this.notes.indexOf(note), 1);
@ ang-expression-changed [lines]
-   ngAfterViewInit(): void {
-     this.cdr.markForCheck();
+   ngAfterViewInit(): void {
+     this.cdr.markForCheck();
+     this.visible = this.products().length;
@ rename StockPanelComponent quantity delta
@ reword /** Warehouse stock panel: products with a reorder threshold, a low-stock alert and a sync indicator. */ ==> /** Warehouse stock panel showing products, a reorder threshold, a low-stock alert and a sync indicator. */

## lv-ang-live-feed live-feed.component.ts
@ ang-subscription-leak this.feed.unread$.pipe(takeUntil(this.destroy$)).subscribe((count) => { ==> this.feed.unread$.subscribe((count) => {
@ ang-subscription-leak this.feed.typing$.pipe(takeUntil(this.destroy$)).subscribe((count) => { ==> this.feed.typing$.subscribe((count) => {
@ ang-subscription-leak [lines]
-         takeUntil(this.destroy$),
@ ang-missing-unsubscribe [lines]
-     this.presenceSub?.unsubscribe();
@ ang-missing-unsubscribe [lines]
-     this.reactionSub?.unsubscribe();
@ ang-nested-subscribe [lines]
-     this.feed.replies$
-       .pipe(
-         concatMap((id) => this.feed.thread(id)),
-         takeUntil(this.destroy$),
-       )
-       .subscribe((thread) => {
-         this.events = [...this.events, ...thread];
-       });
+     this.feed.replies$.pipe(takeUntil(this.destroy$)).subscribe((id) => {
+       this.feed.thread(id).subscribe((thread) => { this.events = [...this.events, ...thread]; });
+     });
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.status = "live";
-         });
+         this.status = "live";
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.events = [event, ...this.events].slice(0, 200);
-         });
+         this.events = [event, ...this.events].slice(0, 200);
@ ang-zone-not-reentered [lines]
-         this.zone.run(() => {
-           this.idleSeconds += 1;
-         });
+         this.idleSeconds += 1;
@ ang-zone-not-reentered [lines]
-       this.zone.run(() => {
-         this.scrollTop = list.scrollTop;
-       });
+       this.scrollTop = list.scrollTop;
@ ang-zone-not-reentered [lines]
-       this.zone.run(() => {
-         this.place = `${position.coords.latitude},${position.coords.longitude}`;
-       });
+       this.place = `${position.coords.latitude},${position.coords.longitude}`;
@ ang-expression-changed [lines]
-     this.host.nativeElement.dataset["ready"] = "true";
+     this.host.nativeElement.dataset["ready"] = "true";
+     this.rendered = this.events.length;
@ rename LiveFeedComponent idle idleTimer
@ reword /** Live feed: a stream of events pushed over a socket and read from the page in real time. */ ==> /** Live feed of events pushed over a socket and shown on the page in real time. */

## lv-ang-profile-form profile-form.component.ts
@ ang-subscription-leak this.form.statusChanges.pipe(takeUntil(this.destroy$)).subscribe(() => { ==> this.form.statusChanges.subscribe(() => {
@ ang-subscription-leak this.form.valueChanges.pipe(takeUntil(this.destroy$)).subscribe(() => { ==> this.form.valueChanges.subscribe(() => {
@ ang-subscription-leak this.profiles.errors$.pipe(takeUntil(this.destroy$)).subscribe((message) => { ==> this.profiles.errors$.subscribe((message) => {
@ ang-subscription-leak [lines]
-         takeUntil(this.destroy$),
@ ang-missing-unsubscribe [lines]
-     this.draftSub?.unsubscribe();
@ ang-nested-subscribe [lines]
-     this.form.controls.username.valueChanges
-       .pipe(
-         debounceTime(300),
-         switchMap((name) => this.profiles.isTaken(name)),
-         takeUntil(this.destroy$),
-       )
-       .subscribe((taken) => {
-         this.usernameTaken = taken;
-         this.cdr.markForCheck();
-       });
+     this.form.controls.username.valueChanges.pipe(debounceTime(300), takeUntil(this.destroy$)).subscribe((name) => {
+       this.profiles.isTaken(name).subscribe((taken) => { this.usernameTaken = taken; this.cdr.markForCheck(); });
+     });
@ ang-onpush-mutation [lines]
-     this.skills = [...this.skills, skill];
-     this.cdr.markForCheck();
+     this.skills.push(skill);
@ ang-onpush-mutation [lines]
-     this.skills = this.skills.filter((s) => s !== skill);
-     this.cdr.markForCheck();
+     this.skills.splice(this.skills.indexOf(skill), 1);
@ ang-onpush-mutation [lines]
-     this.errors = [];
-     this.cdr.markForCheck();
+     this.errors.length = 0;
@ rename ProfileFormComponent taken nameTaken
@ reword /** Profile form: reactive fields with a live username check, an autosaved draft and a skills list. */ ==> /** Profile form with reactive fields, a live username check, an autosaved draft and a skills list. */
"""

register_lens(REACT, _REACT_SITES)
register_lens(VUE, _VUE_SITES)
register_lens(ANGULAR, _ANGULAR_SITES)
