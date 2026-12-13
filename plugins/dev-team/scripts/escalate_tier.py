"""plugins/dev-team/scripts/escalate_tier.py — raise a dispatch's model tier
when a deterministic signal fires.

Subcommands:
  start-run       print a new run ID; remove evidence runs past the retention
  decide          choose the tier for one dispatch; log the decision
  record-outcome  log a finished attempt (pass or fail at a tier)
  next-attempt    the next tier for a step's retry, or `handoff`
  collect         write the evidence files `decide` reads (with
                  `--recorder-key`, the previous attempt's recorder counts)

Exit codes: 0 ok, 2 unreadable or malformed input (no row written), 3 stop
(no tier window holds the input).

Escalation is on only when DEV_TEAM_TIER_ESCALATION is exactly `on`. Signals
are discovered from the `lib/tier_signals/` directory: every module there that
exposes `SIGNALS` takes part. Test overrides: DEV_TEAM_AGENTS_DIR (agent files),
DEV_TEAM_TIER_SIGNALS_DIR (signal modules).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import reduce
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
_LIB_DIR = _SCRIPTS_DIR / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import tier_attempts
import tier_ladder
import tier_log
from tier_signals import contract

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_UNREADABLE = 2
EXIT_STOP = 3

AGENTS_DIR_ENV = "DEV_TEAM_AGENTS_DIR"
SIGNALS_DIR_ENV = "DEV_TEAM_TIER_SIGNALS_DIR"

VERDICT_OK = "ok"
VERDICT_STOP = "stop"

DEFAULT_COLLECT_BASE = "origin/main...HEAD"
DEFAULT_EVIDENCE_RELPATH = Path(".claude") / "metrics" / "tier-evidence"
# `start-run` removes an evidence run directory not modified for this long.
EVIDENCE_RETENTION_DAYS = 14
# The subdirectory of an evidence dir that holds one reviewer reply per file.
EVIDENCE_OUTPUTS_DIRNAME = "outputs"
SIGNAL_MODULES_NOT_SIGNALS = frozenset({"__init__", "contract", "path_patterns"})


class UnreadableInput(Exception):
    """Input the command cannot use; maps to exit 2 and writes no row."""


# --- pure decision logic ----------------------------------------------------


def combine_tiers(
    start_tier: str, failed_attempt_tier: str | None, results: list[contract.Result]
) -> str:
    """Per base: the base tier raised one step per step signal, then lifted by
    floors. The dispatch is the highest of those and `start_tier`."""
    base_tiers = {
        contract.BASE_START: start_tier,
        contract.BASE_FAILED_ATTEMPT: failed_attempt_tier or start_tier,
        contract.BASE_VERIFIER: failed_attempt_tier or start_tier,
    }
    candidates = [start_tier]
    for base in contract.BASES:
        fired = [r for r in results if r.base == base and r.kind != contract.KIND_STOP]
        if not fired:
            continue
        tier = base_tiers[base]
        for result in fired:
            if result.kind == contract.KIND_STEP:
                tier = tier_ladder.raise_one(tier)
        for result in fired:
            if result.kind == contract.KIND_FLOOR and result.tier is not None:
                tier = tier_ladder.floor_to(tier, result.tier)
        candidates.append(tier)
    return reduce(tier_ladder.floor_to, candidates)


def _check_result(result: object) -> contract.Result | None:
    if result is None:
        return None
    if not isinstance(result, contract.Result):
        raise TypeError(f"signal returned {type(result).__name__}, not Result")
    if result.kind == contract.KIND_FLOOR:
        if result.tier not in tier_ladder.LADDER:
            raise ValueError(f"{result.kind} signal tier is not on the ladder")
    elif result.tier is not None:
        raise ValueError(f"{result.kind} signal must not carry a tier")
    return result


def run_signals(
    signals: list, ctx: contract.Ctx
) -> tuple[list[contract.Result], list[dict]]:
    """Fired results, plus an entry for each signal that raised."""
    fired: list[contract.Result] = []
    errors: list[dict] = []
    for signal in signals:
        try:
            result = _check_result(signal(ctx))
        except Exception as exc:  # noqa: BLE001 - a broken signal must not abort the decision
            name = getattr(signal, "__name__", repr(signal))
            errors.append({"id": name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        if result is not None:
            fired.append(result)
    return fired, errors


def log_signals(
    results: list[contract.Result], *, shadow: bool, ignored: bool
) -> list[dict]:
    return [
        {
            "id": r.id,
            "kind": r.kind,
            "evidence": r.evidence,
            "shadow": shadow,
            "ignored": ignored,
        }
        for r in results
    ]


@dataclass(frozen=True)
class Decision:
    """`fired` is every signal that fired and took effect: empty when escalation
    is off or the agent cannot escalate. With a stop it still lists every fired
    signal, the stop included, though the dispatch stays at the start tier."""

    dispatch_tier: str
    fired: list[contract.Result]
    stop: contract.Result | None


def decide_tier(
    *,
    start_tier: str,
    failed_attempt_tier: str | None,
    results: list[contract.Result],
    escalation_on: bool,
    escalatable: bool,
) -> Decision:
    """Apply the combination rule; with escalation off or an agent the ladder
    cannot move, nothing fires and the dispatch stays at `start_tier`."""
    if not (escalation_on and escalatable):
        return Decision(start_tier, [], None)
    stop = next((r for r in results if r.kind == contract.KIND_STOP), None)
    if stop is not None:
        return Decision(start_tier, results, stop)
    return Decision(
        combine_tiers(start_tier, failed_attempt_tier, results), results, None
    )


# --- environment and files --------------------------------------------------


def current_mode() -> str:
    """`MODE_ON` when the escalation flag is exactly `on`, else `MODE_OFF`."""
    on = os.environ.get(contract.ESCALATION_ENV_VAR) == contract.MODE_ON
    return contract.MODE_ON if on else contract.MODE_OFF


def escalation_is_on() -> bool:
    return current_mode() == contract.MODE_ON


def read_agent_model(agent: str) -> tier_ladder.AgentModel:
    if not agent or Path(agent).name != agent:
        raise UnreadableInput(f"not an agent name: {agent!r}")
    agents_dir = Path(os.environ.get(AGENTS_DIR_ENV) or _SCRIPTS_DIR.parent / "agents")
    path = agents_dir / f"{agent}.md"
    try:
        return tier_ladder.parse_agent_model(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UnreadableInput(f"agent {agent}: {exc}") from exc


def _json_files_in_use(evidence_dir: Path, *, whole_tree: bool) -> list[Path]:
    """The JSON files a decision reads from `evidence_dir`: all of them under a
    dir the caller named, only the dir's own files and its `outputs/` files under
    the shared default dir (whose subdirectories belong to other runs)."""
    if whole_tree:
        return sorted(evidence_dir.rglob("*.json"))
    own = evidence_dir.glob("*.json")
    outputs = (evidence_dir / EVIDENCE_OUTPUTS_DIRNAME).glob("*.json")
    return sorted([*own, *outputs])


def check_evidence_dir(evidence_dir: Path, *, whole_tree: bool = True) -> None:
    if not evidence_dir.is_dir():
        raise UnreadableInput(f"evidence dir not found: {evidence_dir}")
    for path in _json_files_in_use(evidence_dir, whole_tree=whole_tree):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise UnreadableInput(
                f"evidence file {path} is not valid JSON: {exc}"
            ) from exc


def load_signals() -> tuple[list, list[dict]]:
    """Every signal the signals dir exposes, plus an entry for each module that
    failed to load (it is skipped, never fatal)."""
    directory = Path(os.environ.get(SIGNALS_DIR_ENV) or _LIB_DIR / "tier_signals")
    if not directory.is_dir():
        raise UnreadableInput(f"signals dir not found: {directory}")
    signals: list = []
    errors: list[dict] = []
    for path in sorted(directory.glob("*.py"), key=lambda p: p.stem):
        if path.stem in SIGNAL_MODULES_NOT_SIGNALS or path.stem.startswith("_"):
            continue
        try:
            signals.extend(_load_signal_module(path))
        except Exception as exc:  # noqa: BLE001 - a broken module must not abort the decision
            errors.append({"id": path.stem, "error": f"{type(exc).__name__}: {exc}"})
    return signals, errors


def _load_signal_module(path: Path) -> list:
    spec = importlib.util.spec_from_file_location(f"_tier_signal_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    found = getattr(module, "SIGNALS", None)
    if not isinstance(found, (list, tuple)):
        raise TypeError(f"{path.name} exposes no SIGNALS list")
    return list(found)


def new_run_id() -> str:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return f"{stamp}-{secrets.token_hex(4)}"


# --- subcommands ------------------------------------------------------------


def _print_json(payload: dict) -> None:
    print(json.dumps(payload))


def prune_evidence(root: Path, now: float) -> None:
    """Remove each evidence run directory under `root` not modified within
    `EVIDENCE_RETENTION_DAYS`. Best effort: a directory that cannot be read or
    removed stays. Loose files and symlinks are left alone."""
    evidence_root = root / DEFAULT_EVIDENCE_RELPATH
    oldest = now - EVIDENCE_RETENTION_DAYS * contract.SECONDS_PER_DAY
    try:
        entries = list(evidence_root.iterdir())
    except OSError:
        return
    for entry in entries:
        try:
            stale = (
                entry.is_dir()
                and not entry.is_symlink()
                and entry.stat().st_mtime < oldest
            )
            if stale:
                shutil.rmtree(entry)
        except OSError:
            continue


def cmd_start_run(args: argparse.Namespace) -> int:
    prune_evidence(tier_log.resolve_root(args.root), time.time())
    print(new_run_id())
    return EXIT_OK


def signal_clock() -> Callable[[], float]:
    """The clock the signals read: `DEV_TEAM_TIER_CLOCK` as a fixed time when it
    is a finite number, else the wall clock."""
    try:
        fixed = float(os.environ.get(contract.CLOCK_ENV_VAR, ""))
    except ValueError:
        return time.time
    if not math.isfinite(fixed):
        return time.time
    return lambda: fixed


def build_ctx(
    args: argparse.Namespace,
    model: tier_ladder.AgentModel,
    root: Path,
    evidence_dir: Path,
) -> contract.Ctx:
    """What the signals may read about the dispatch `decide` was asked about.
    The outcome log is scanned at most once, on the first signal that asks."""
    return contract.Ctx(
        agent=args.agent,
        skill=args.skill,
        task_type=args.task_type,
        dispatch_kind=args.dispatch_kind,
        scope_files=tuple(args.scope_file),
        run_id=args.run_id,
        start_tier=model.declared,
        failed_attempt_tier=args.failed_attempt_tier,
        evidence_dir=evidence_dir,
        clock=signal_clock(),
        root=root,
        outcome_reader=tier_log.lazy_rows(root, tier_log.KIND_OUTCOME),
    )


def build_decision_row(
    *,
    ts: float,
    ctx: contract.Ctx,
    escalatable: bool,
    mode: str,
    decision: Decision,
    results: list[contract.Result],
    signal_errors: list[dict],
    dispatch_key: str,
) -> dict:
    """The decision-log row for one `decide`. `results` is every signal that
    fired, logged whether or not it took effect: `shadow` when the mode is off,
    `ignored` when the agent cannot escalate."""
    return {
        "ts": ts,
        "run_id": ctx.run_id,
        "task_type": ctx.task_type,
        "dispatch_key": dispatch_key,
        "agent": ctx.agent,
        "start_tier": ctx.start_tier,
        "dispatch_tier": decision.dispatch_tier,
        "failed_attempt_tier": ctx.failed_attempt_tier,
        "escalatable": escalatable,
        "mode": mode,
        "verdict": VERDICT_STOP if decision.stop is not None else VERDICT_OK,
        "signals": log_signals(
            results, shadow=mode != contract.MODE_ON, ignored=not escalatable
        ),
        "signal_errors": signal_errors,
    }


def cmd_decide(args: argparse.Namespace) -> int:
    root = tier_log.resolve_root(args.root)
    model = read_agent_model(args.agent)
    evidence_dir = args.evidence_dir or root / DEFAULT_EVIDENCE_RELPATH
    if args.evidence_dir is not None or evidence_dir.is_dir():
        check_evidence_dir(evidence_dir, whole_tree=args.evidence_dir is not None)
    signals, load_errors = load_signals()

    ctx = build_ctx(args, model, root, evidence_dir)
    results, run_errors = run_signals(signals, ctx)
    mode = current_mode()
    decision = decide_tier(
        start_tier=ctx.start_tier,
        failed_attempt_tier=ctx.failed_attempt_tier,
        results=results,
        escalation_on=mode == contract.MODE_ON,
        escalatable=model.escalatable,
    )

    def build_row(prior_decisions: list[dict]) -> dict:
        return build_decision_row(
            ts=time.time(),
            ctx=ctx,
            escalatable=model.escalatable,
            mode=mode,
            decision=decision,
            results=results,
            signal_errors=load_errors + run_errors,
            dispatch_key=tier_log.next_dispatch_key(
                prior_decisions, ctx.run_id, ctx.agent
            ),
        )

    row = tier_log.append_decision_row(root, build_row)
    _print_json(
        {
            "agent": ctx.agent,
            "start_tier": ctx.start_tier,
            "dispatch_tier": decision.dispatch_tier,
            "escalatable": model.escalatable,
            "mode": mode,
            "signals": [{"id": r.id, "evidence": r.evidence} for r in decision.fired],
            "run_id": ctx.run_id,
            "dispatch_key": row["dispatch_key"],
        }
    )
    if decision.stop is not None:
        print(f"stop: {decision.stop.id}: {decision.stop.evidence}", file=sys.stderr)
        return EXIT_STOP
    return EXIT_OK


def cmd_record_outcome(args: argparse.Namespace) -> int:
    tier_log.append_row(
        tier_log.resolve_root(args.root),
        {
            "ts": time.time(),
            "run_id": args.run_id,
            "task_type": args.task_type,
            "tier": args.tier,
            "result": args.result,
        },
    )
    return EXIT_OK


def cmd_next_attempt(args: argparse.Namespace) -> int:
    root = tier_log.resolve_root(args.root)

    def in_run(row: dict) -> bool:
        return row["run_id"] == args.run_id and args.task_type in (
            None,
            row["task_type"],
        )

    outcomes = [r for r in tier_log.read_rows(root, tier_log.KIND_OUTCOME) if in_run(r)]
    decisions = [
        r for r in tier_log.read_rows(root, tier_log.KIND_DECISION) if in_run(r)
    ]
    start_tier = decisions[0]["start_tier"] if decisions else None
    try:
        next_step = tier_attempts.next_attempt_for_run(
            outcomes, escalation_is_on(), start_tier
        )
    except ValueError as exc:
        raise UnreadableInput(str(exc)) from exc
    _print_json({"action": next_step.action, "tier": next_step.tier})
    return EXIT_OK


def _parse_copy(spec: str, out_dir: Path) -> tuple[Path, Path]:
    name, separator, source = spec.partition("=")
    destination = (out_dir / name).resolve()
    if not (separator and name and source) or not destination.is_relative_to(
        out_dir.resolve()
    ):
        raise UnreadableInput(f"--copy wants NAME=PATH inside the out dir: {spec!r}")
    return destination, Path(source)


def _recorder_evidence(root: Path, dispatch_key: str) -> str | None:
    """The `recorder.json` text for the dispatch `dispatch_key` names: the
    counts of its latest recorder row, or None when the hook wrote none."""
    rows = [
        row
        for row in tier_log.read_rows(root, tier_log.KIND_RECORDER)
        if row["dispatch_key"] == dispatch_key
    ]
    if not rows:
        return None
    counts = {k: v for k, v in rows[-1].items() if k != "dispatch_key"}
    return json.dumps(counts)


def cmd_collect(args: argparse.Namespace) -> int:
    copies = [_parse_copy(spec, args.out) for spec in args.copy]
    if args.base.startswith("-"):
        raise UnreadableInput(
            f"--base must be a git revision, not an option: {args.base!r}"
        )
    git = subprocess.run(
        ["git", "diff", "--numstat", "-M", "--end-of-options", args.base],
        capture_output=True,
        text=True,
        check=False,
    )
    if git.returncode != 0:
        raise UnreadableInput(f"git diff failed: {git.stderr.strip()}")
    try:
        input_size = sum(
            len(path.read_text(encoding="utf-8")) for path in args.input_file
        )
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / contract.NUMSTAT_FILE).write_text(git.stdout, encoding="utf-8")
        (args.out / contract.INPUT_SIZE_FILE).write_text(
            str(input_size), encoding="utf-8"
        )
        for destination, source in copies:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        recorder = (
            _recorder_evidence(tier_log.resolve_root(args.root), args.recorder_key)
            if args.recorder_key
            else None
        )
        if recorder is not None:
            (args.out / contract.RECORDER_FILE).write_text(recorder, encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UnreadableInput(str(exc)) from exc
    return EXIT_OK


# --- argv -------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="escalate_tier.py", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_command(name: str, handler) -> argparse.ArgumentParser:
        sub = commands.add_parser(name)
        sub.set_defaults(handler=handler)
        sub.add_argument("--root", type=Path, default=None)
        return sub

    add_command("start-run", cmd_start_run)

    decide = add_command("decide", cmd_decide)
    decide.add_argument("--run-id", required=True)
    decide.add_argument("--agent", required=True)
    decide.add_argument("--skill", required=True)
    decide.add_argument("--task-type", required=True)
    decide.add_argument(
        "--dispatch-kind", required=True, choices=contract.DISPATCH_KINDS
    )
    decide.add_argument("--scope-file", action="append", default=[])
    decide.add_argument("--evidence-dir", type=Path, default=None)
    decide.add_argument(
        "--failed-attempt-tier", choices=tier_ladder.LADDER, default=None
    )

    record = add_command("record-outcome", cmd_record_outcome)
    record.add_argument("--run-id", required=True)
    record.add_argument("--task-type", required=True)
    record.add_argument("--tier", required=True)
    record.add_argument("--result", required=True, choices=tier_attempts.RESULTS)

    next_attempt = add_command("next-attempt", cmd_next_attempt)
    next_attempt.add_argument("--run-id", required=True)
    next_attempt.add_argument("--task-type", default=None)

    collect = add_command("collect", cmd_collect)
    collect.add_argument(
        "--dispatch-kind",
        choices=contract.DISPATCH_KINDS,
        default=None,
        help="reserved; accepted and ignored",
    )
    collect.add_argument("--out", required=True, type=Path)
    collect.add_argument("--base", default=DEFAULT_COLLECT_BASE)
    collect.add_argument("--input-file", action="append", type=Path, default=[])
    collect.add_argument("--copy", action="append", default=[])
    collect.add_argument(
        "--recorder-key",
        default=None,
        help="dispatch key of the attempt just finished; copies its recorder counts",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except UnreadableInput as exc:
        print(f"escalate_tier: {exc}", file=sys.stderr)
        return EXIT_UNREADABLE
    except OSError as exc:
        print(f"escalate_tier: {exc}", file=sys.stderr)
        return EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
