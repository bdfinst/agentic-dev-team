"""Unit tests for skills/code-review/scripts/finding_signature.py (#1625).

The three acceptance criteria from the issue, directly:
  - same finding re-reported after an unrelated fix -> same signature
  - a genuinely new finding in the fix's blast radius -> new signature
  - a message differing only in line number/identifier -> same signature

plus the three termination rules (severity floor, loop-until-dry, round cap).
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"))

import finding_signature as fs
from hermetic import hermetic_git_env  # type: ignore[import-not-found]


def _f(**kw):
    base = {
        "agent": "correctness-review",
        "file": "src/cache.js",
        "line": 42,
        "rule": "missing-guard",
        "severity": "error",
        "confidence": "high",
        "message": "Cache.get returns undefined when the key is absent",
    }
    base.update(kw)
    return base


class TestSignatureStability:
    def test_same_finding_after_an_unrelated_fix_keeps_its_signature(self):
        # An unrelated fix elsewhere in the file shifts this finding by 2
        # lines and nothing else changes.
        before = fs.finding_key(_f(line=42))
        after = fs.finding_key(_f(line=44))
        assert before.signature == after.signature
        assert fs.same_finding(before, after)

    def test_message_differing_only_in_line_number_is_the_same_finding(self):
        a = _f(message="Unhandled branch at src/cache.js:42:7")
        b = _f(message="Unhandled branch at src/cache.js:118:3")
        assert fs.signature(a) == fs.signature(b)

    def test_message_differing_only_in_a_renamed_identifier_is_the_same_finding(self):
        a = _f(message="`getEntry` mutates its parameter")
        b = _f(message="`readEntry` mutates its parameter")
        assert fs.signature(a) == fs.signature(b)

    def test_message_differing_only_in_a_timestamp_or_sha_is_the_same_finding(self):
        a = _f(message="Introduced in 1a2b3c4d5e at 2026-07-31T12:06:43Z")
        b = _f(message="Introduced in 9f8e7d6c5b at 2026-07-30T22:31:53Z")
        assert fs.signature(a) == fs.signature(b)

    def test_genuinely_new_finding_in_the_fix_blast_radius_gets_a_new_signature(self):
        original = fs.finding_key(_f(line=42))
        # Same file, same agent, adjacent line — but a different defect.
        introduced = fs.finding_key(
            _f(
                line=43,
                rule="unused-binding",
                message="`store` is assigned but never read",
            )
        )
        assert original.signature != introduced.signature
        assert not fs.same_finding(original, introduced)

    def test_different_agents_reporting_the_same_text_are_distinct_findings(self):
        assert fs.signature(_f(agent="structure-review")) != fs.signature(
            _f(agent="correctness-review")
        )

    def test_different_files_are_distinct_findings(self):
        assert fs.signature(_f(file="src/a.js")) != fs.signature(_f(file="src/b.js"))

    def test_category_alone_is_read_the_same_way_rule_is(self):
        # `category` is the canonical taxonomy field (#1639); a finding that
        # only sets `category` (no `rule` at all) must hash identically to
        # the equivalent `rule=`-only finding — the two are the same field
        # under different names, not two independent pieces of identity.
        del_rule = _f()
        del del_rule["rule"]
        with_category = {**del_rule, "category": "missing-guard"}
        assert fs.signature(with_category) == fs.signature(_f(rule="missing-guard"))

    def test_category_takes_priority_over_rule_when_both_are_present(self):
        # #1639 settled `category` as canonical; `rule`/`ruleId` are legacy
        # fallbacks only. When a finding somehow carries both (a producer
        # migrating, or an external tool), `category` must win — pinning the
        # fallback order `signature()` actually implements, not just the
        # order that happens to produce the same result when only one field
        # is set (the common case every other test in this class exercises).
        a = _f(category="unmet-criterion", rule="missing-guard")
        b = _f(category="unmet-criterion", rule="something-else-entirely")
        assert fs.signature(a) == fs.signature(b)

        different_category = _f(category="different-category", rule="missing-guard")
        assert fs.signature(a) != fs.signature(different_category)

    def test_rule_id_is_used_only_when_category_and_rule_are_both_absent(self):
        # Unlike test_category_takes_priority_over_rule_when_both_are_present
        # above, this does NOT exercise the category-vs-rule ordering —
        # both are absent here, so it only pins ruleId's own terminal-
        # fallback role (true before and after #1639's reorder).
        del_rule = _f()
        del del_rule["rule"]
        rule_id_only = {**del_rule, "ruleId": "missing-guard"}
        assert fs.signature(rule_id_only) == fs.signature(_f(rule="missing-guard"))

    def test_smell_only_findings_with_different_smells_are_distinct_signatures(self):
        # Regression for #1692: test-smell-review findings carry `smell`,
        # not `category`/`rule`/`ruleId` (review-agent-output-contract.md's
        # "Documented per-agent extensions"). Before the fix, `signature()`
        # ignored `smell` entirely, so two genuinely different smells with
        # similar normalized messages, close enough together to fall inside
        # `same_finding()`'s `±3` line window, would collide as one finding
        # across rounds. `del_rule` also drops `severity`/`confidence` since
        # `test-smell-review` findings never carry `rule`/`ruleId` either.
        del_rule = _f()
        del del_rule["rule"]
        mystery_guest = {
            **del_rule,
            "smell": "mystery-guest",
            "line": 42,
            "message": "Test reads fixture data from an external file the test body never sets up",
        }
        general_fixture = {
            **del_rule,
            "smell": "general-fixture",
            "line": 44,
            "message": "Test reads fixture data the test body never sets up or names",
        }
        key_a = fs.finding_key(mystery_guest)
        key_b = fs.finding_key(general_fixture)
        assert key_a.signature != key_b.signature
        assert not fs.same_finding(key_a, key_b)

    def test_smell_alone_is_read_the_same_way_category_is(self):
        # A finding that only sets `smell` (no `category`/`rule`/`ruleId`)
        # must hash identically to the equivalent `category=`-only finding —
        # `smell` is now a recognized spelling of the same taxonomy identity,
        # not a separate concept.
        del_rule = _f()
        del del_rule["rule"]
        smell_only = {**del_rule, "smell": "mystery-guest"}
        category_only = {**del_rule, "category": "mystery-guest"}
        assert fs.signature(smell_only) == fs.signature(category_only)

    def test_category_takes_priority_over_smell_when_both_are_present(self):
        # Pins the fallback order: category -> smell -> rule -> ruleId.
        del_rule = _f()
        del del_rule["rule"]
        a = {**del_rule, "category": "unmet-criterion", "smell": "mystery-guest"}
        b = {**del_rule, "category": "unmet-criterion", "smell": "general-fixture"}
        assert fs.signature(a) == fs.signature(b)

        different_category = {
            **del_rule,
            "category": "different-category",
            "smell": "mystery-guest",
        }
        assert fs.signature(a) != fs.signature(different_category)

    def test_smell_takes_priority_over_rule_when_both_are_present(self):
        # Pins the other half of the ordering: smell must win over rule/
        # ruleId, matching category's existing precedence over them.
        a = _f(smell="mystery-guest", rule="missing-guard")
        b = _f(smell="mystery-guest", rule="something-else-entirely")
        assert fs.signature(a) == fs.signature(b)

        different_smell = _f(smell="general-fixture", rule="missing-guard")
        assert fs.signature(a) != fs.signature(different_smell)

    def test_leading_dot_slash_does_not_change_the_signature(self):
        assert fs.signature(_f(file="./src/cache.js")) == fs.signature(
            _f(file="src/cache.js")
        )

    def test_agent_name_key_alias_is_accepted(self):
        del_agent = _f()
        del del_agent["agent"]
        del_agent["agentName"] = "correctness-review"
        assert fs.signature(del_agent) == fs.signature(_f())


class TestLineTolerance:
    @pytest.mark.parametrize("delta", [0, 1, 3, -3])
    def test_within_tolerance_is_the_same_finding(self, delta):
        assert fs.same_finding(
            fs.finding_key(_f(line=42)), fs.finding_key(_f(line=42 + delta))
        )

    @pytest.mark.parametrize("delta", [4, -4, 40])
    def test_beyond_tolerance_is_treated_as_new(self, delta):
        assert not fs.same_finding(
            fs.finding_key(_f(line=42)), fs.finding_key(_f(line=42 + delta))
        )

    def test_a_pair_straddling_a_bucket_boundary_still_matches(self):
        # The reason the line is not hashed into a bucket: lines 6 and 7 are
        # 1 apart and must never read as two distinct findings.
        assert fs.same_finding(fs.finding_key(_f(line=6)), fs.finding_key(_f(line=7)))

    @pytest.mark.parametrize("line", [None, "42", -1, True])
    def test_unusable_lines_normalize_to_zero_and_still_compare(self, line):
        key = fs.finding_key(_f(line=line))
        assert key.line == 0
        assert fs.same_finding(key, fs.finding_key(_f(line=line)))


class TestSeverityFloor:
    @pytest.mark.parametrize(
        ("severity", "confidence", "expected"),
        [
            ("error", "high", True),
            ("error", "medium", True),
            ("warning", "high", True),
            ("warning", "medium", True),
            ("suggestion", "high", False),
            ("error", "none", False),
            ("warning", "low", False),
            ("suggestion", "none", False),
        ],
    )
    def test_only_error_warning_at_high_medium_confidence_justifies_a_round(
        self, severity, confidence, expected
    ):
        assert (
            fs.is_actionable(_f(severity=severity, confidence=confidence)) is expected
        )

    def test_is_actionable_refuted_finding_is_not_actionable(self):
        finding = _f(severity="error", confidence="high", verdict="REFUTED")
        assert fs.is_actionable(finding, honor_verdict=True) is False

    def test_is_actionable_refuted_verdict_is_ignored_unless_the_caller_trusts_it(
        self,
    ):
        finding = _f(severity="error", confidence="high", verdict="REFUTED")
        assert fs.is_actionable(finding) is True

    def test_is_actionable_refuted_check_leaves_plausible_verdict_actionable(self):
        finding = _f(severity="error", confidence="high", verdict="PLAUSIBLE")
        assert fs.is_actionable(finding, honor_verdict=True) is True

    def test_is_actionable_refuted_check_leaves_verdictless_finding_actionable(self):
        finding = _f(severity="error", confidence="high")
        assert "verdict" not in finding
        assert fs.is_actionable(finding, honor_verdict=True) is True


class TestClassifyRound:
    def test_first_round_findings_are_all_new(self):
        result = fs.classify_round([_f()], [], round_number=1)
        assert len(result["new"]) == 1
        assert result["carried"] == []
        assert result["terminate"] is False

    def test_repeat_of_a_prior_finding_is_carried_not_new(self):
        first = fs.classify_round([_f()], [], round_number=1)
        second = fs.classify_round([_f(line=44)], first["all_keys"], round_number=2)
        assert second["new"] == []
        assert len(second["carried"]) == 1

    def test_loop_until_dry_terminates_when_no_new_actionable_findings(self):
        first = fs.classify_round([_f()], [], round_number=1)
        second = fs.classify_round([], first["all_keys"], round_number=2)
        assert second["terminate"] is True
        assert second["reason"] == "converged"

    def test_a_wording_nit_only_round_does_not_trigger_another_round(self):
        """#1619's round 5 existed to chase a wording nit. Under the severity
        floor that round converges instead of re-dispatching."""
        first = fs.classify_round([_f()], [], round_number=1)
        nit = _f(
            line=200,
            rule="wording",
            severity="suggestion",
            confidence="high",
            message="attributes a V8-specific error message to the spec",
        )
        second = fs.classify_round([nit], first["all_keys"], round_number=2)
        assert len(second["new"]) == 1, "the nit is still recorded"
        assert second["actionable_new"] == [], (
            "but it does not clear the severity floor"
        )
        assert second["terminate"] is True
        assert second["reason"] == "converged"

    def test_a_new_error_finding_does_trigger_another_round(self):
        first = fs.classify_round([_f()], [], round_number=1)
        introduced = _f(
            line=90, rule="unused-binding", message="`store` assigned but never read"
        )
        second = fs.classify_round([introduced], first["all_keys"], round_number=2)
        assert len(second["actionable_new"]) == 1
        assert second["terminate"] is False
        assert second["reason"] is None

    @pytest.mark.parametrize("is_carried", [False, True], ids=["new", "carried"])
    def test_the_last_round_escalates_with_an_actionable_finding(self, is_carried):
        finding = _f(line=500, rule="other")
        prior = [fs.finding_key(finding)] if is_carried else []

        result = fs.classify_round([finding], prior, round_number=fs.MAX_ROUNDS)

        assert (result["terminate"], result["reason"]) == (True, "round-cap")

    @pytest.mark.parametrize(
        "findings", [[], [_f(severity="suggestion")]], ids=["none", "suggestion"]
    )
    def test_the_last_round_converges_with_nothing_actionable(self, findings):
        result = fs.classify_round(findings, [], round_number=fs.MAX_ROUNDS)

        assert (result["terminate"], result["reason"]) == (True, "converged")

    def test_round_cap_would_have_surfaced_1619_churn_at_round_four(self):
        # #1619 ran 9 rounds. With the cap, a human sees the ledger at 4.
        keys = []
        rounds = []
        for n in range(1, 10):
            result = fs.classify_round(
                [_f(line=n * 50, rule=f"rule-{n}")], keys, round_number=n
            )
            keys = result["all_keys"]
            rounds.append(result)
            if result["terminate"]:
                break
        assert len(rounds) == fs.MAX_ROUNDS
        assert rounds[-1]["reason"] == "round-cap"

    def test_all_keys_accumulates_without_duplicating_carried_findings(self):
        first = fs.classify_round([_f()], [], round_number=1)
        second = fs.classify_round([_f(line=43)], first["all_keys"], round_number=2)
        assert len(second["all_keys"]) == 1

    def test_a_refuted_finding_is_not_new_and_leaves_no_key(self):
        result = fs.classify_round(
            [_f(verdict="REFUTED")], [], round_number=1, honor_verdict=True
        )

        assert result["new"] == []
        assert result["carried"] == []
        assert result["new_keys"] == []
        assert result["all_keys"] == []

    def test_a_refuted_verdict_is_ignored_unless_the_caller_trusts_it(self):
        result = fs.classify_round([_f(verdict="REFUTED")], [], round_number=1)

        assert len(result["new"]) == 1
        assert len(result["actionable_new"]) == 1
        assert len(result["all_keys"]) == 1

    def test_a_finding_refuted_then_confirmed_later_is_new_and_actionable(self):
        first = fs.classify_round(
            [_f(verdict="REFUTED")], [], round_number=1, honor_verdict=True
        )

        second = fs.classify_round(
            [_f(line=43, verdict="CONFIRMED")],
            first["all_keys"],
            round_number=2,
            honor_verdict=True,
        )

        assert len(second["new"]) == 1
        assert len(second["actionable_new"]) == 1
        assert second["terminate"] is False

    def test_non_dict_entries_are_ignored(self):
        result = fs.classify_round(["oops", None, _f()], [], round_number=1)
        assert len(result["new"]) == 1


def _run_cli(args: list[str], stdin: str | None = None):
    """Run finding_signature.py with `args` and `stdin`; return the finished
    process without raising, so a test can assert on `stderr`."""
    return subprocess.run(
        [sys.executable, str(_SCRIPTS_DIR / "finding_signature.py"), *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


class TestCli:
    def test_cli_writes_and_reuses_durable_round_state(self, tmp_path):
        state = tmp_path / "review-round-state.json"
        findings = tmp_path / "r1.json"
        findings.write_text(json.dumps([_f()]), encoding="utf-8")

        first = _run_cli(
            ["--round", "1", "--findings", str(findings), "--state", str(state)]
        )
        assert first.returncode == 0, first.stderr
        assert json.loads(first.stdout)["new"] == 1
        assert state.is_file()

        # Round 2 re-reports the same finding, shifted by 2 lines.
        findings2 = tmp_path / "r2.json"
        findings2.write_text(json.dumps([_f(line=44)]), encoding="utf-8")
        second = _run_cli(
            ["--round", "2", "--findings", str(findings2), "--state", str(state)]
        )
        assert second.returncode == 0, second.stderr
        payload = json.loads(second.stdout)
        assert payload["new"] == 0
        assert payload["carried"] == 1
        assert payload["terminate"] is True
        assert payload["reason"] == "converged"

        ledger = json.loads(state.read_text(encoding="utf-8"))
        assert [r["round"] for r in ledger["rounds"]] == [1, 2]

    def test_cli_accepts_findings_on_stdin(self):
        result = _run_cli(["--round", "1"], json.dumps({"findings": [_f()]}))

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["new"] == 1

    @pytest.mark.parametrize(
        ("extra_args", "expected_new"),
        [([], 1), (["--deep-applied"], 0)],
        ids=["verdict-untrusted", "verdict-written-by-the-refute-pass"],
    )
    def test_cli_honors_a_refuted_verdict_only_with_deep_applied(
        self, extra_args, expected_new
    ):
        result = _run_cli(
            ["--round", "1", *extra_args], json.dumps([_f(verdict="REFUTED")])
        )

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["new"] == expected_new

    def test_corrupt_state_file_does_not_crash_the_run(self, tmp_path):
        state = tmp_path / "state.json"
        state.write_text("{not json", encoding="utf-8")

        result = _run_cli(["--round", "1", "--state", str(state)], json.dumps([_f()]))

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["new"] == 1


class TestRoundStateLifecycle:
    """The durable ledger must never leak across runs. Reusing a ledger from
    an unrelated changeset would misclassify a genuinely-new finding as
    'carried' (suppressing a round that should have run) and inflate the
    round counter toward the cap on unrelated history."""

    def _run(self, tmp_path, state, round_number, findings, run_id=None, reset=False):
        args = ["--round", str(round_number), "--state", str(state)]
        if run_id:
            args += ["--run-id", run_id]
        if reset:
            args += ["--reset"]
        result = _run_cli(args, json.dumps(findings))
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def test_an_empty_run_id_is_refused_and_no_ledger_is_written(self, tmp_path):
        state = tmp_path / "s.json"

        result = _run_cli(
            ["--round", "1", "--state", str(state), "--run-id", ""],
            json.dumps([_f()]),
        )

        assert result.returncode == 2
        assert "--run-id is empty" in result.stderr
        assert not state.exists()

    def test_round_one_always_starts_a_fresh_ledger(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()])
        # A brand-new review of a different changeset, starting at round 1.
        payload = self._run(tmp_path, state, 1, [_f()])
        assert payload["new"] == 1, (
            "round 1 must not treat the prior run's finding as carried"
        )
        assert payload["carried"] == 0
        assert payload["ledger_reset"] == "new-run-round-1"

    def test_round_two_resumes_the_same_run(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        payload = self._run(tmp_path, state, 2, [_f(line=44)], run_id="abc")
        assert payload["carried"] == 1
        assert payload["ledger_reset"] is None

    def test_a_different_run_id_discards_the_stored_ledger(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="changeset-A")
        payload = self._run(tmp_path, state, 2, [_f(line=44)], run_id="changeset-B")
        assert payload["new"] == 1, "a different changeset must not inherit signatures"
        assert payload["ledger_reset"] == "run-id-mismatch"

    def test_an_explicit_reset_discards_the_stored_ledger(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        payload = self._run(tmp_path, state, 2, [_f(line=44)], run_id="abc", reset=True)
        assert payload["new"] == 1
        assert payload["ledger_reset"] == "explicit-reset"

    def test_a_stale_ledger_is_discarded(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        stored = json.loads(state.read_text(encoding="utf-8"))
        stored["started_at"] = "2020-01-01T00:00:00Z"
        state.write_text(json.dumps(stored), encoding="utf-8")

        payload = self._run(tmp_path, state, 2, [_f(line=44)], run_id="abc")
        assert payload["new"] == 1
        assert payload["ledger_reset"] == "stale-state"

    def test_a_corrupt_ledger_starts_fresh_rather_than_half_parsed(self, tmp_path):
        state = tmp_path / "s.json"
        state.write_text("{not json", encoding="utf-8")
        payload = self._run(tmp_path, state, 3, [_f()], run_id="abc")
        assert payload["new"] == 1
        assert payload["ledger_reset"] == "unreadable-state"

    def test_reset_precedence_explicit_beats_round_number(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        payload = self._run(tmp_path, state, 5, [_f()], run_id="abc", reset=True)
        assert payload["ledger_reset"] == "explicit-reset"

    def test_the_state_file_records_run_identity_and_timestamps(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        stored = json.loads(state.read_text(encoding="utf-8"))
        assert stored["run_id"] == "abc"
        assert stored["started_at"]
        assert stored["updated_at"]

    def test_started_at_is_preserved_across_rounds_of_one_run(self, tmp_path):
        state = tmp_path / "s.json"
        self._run(tmp_path, state, 1, [_f()], run_id="abc")
        first = json.loads(state.read_text(encoding="utf-8"))["started_at"]
        self._run(tmp_path, state, 2, [_f(line=90, rule="other")], run_id="abc")
        assert json.loads(state.read_text(encoding="utf-8"))["started_at"] == first

    def test_no_state_path_still_works(self):
        result = _run_cli(["--round", "1"], json.dumps([_f()]))

        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["new"] == 1


_CLOCK = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


#: `_write_ledger`'s `started_at` for "the usual start time" and for "no
#: `started_at` key at all".
_USUAL = object()
_OMITTED = object()


def _write_ledger(path, *, run_id="abc", started_at=_USUAL, rounds=None):
    ledger = {
        "run_id": run_id,
        "started_at": (
            _stamp(_CLOCK - timedelta(hours=1)) if started_at is _USUAL else started_at
        ),
        "all_keys": [],
        "rounds": [{"round": 4, "reason": "round-cap"}] if rounds is None else rounds,
    }
    if started_at is _OMITTED:
        del ledger["started_at"]
    path.write_text(json.dumps(ledger), encoding="utf-8")


class TestLastRoundOutcome:
    """The writer's read-only view of the ledger: what ended the last round, or
    that there is no usable evidence."""

    def test_a_usable_ledger_reports_its_last_rounds_reason_and_number(self, tmp_path):
        state = tmp_path / "s.json"
        _write_ledger(
            state,
            rounds=[
                {"round": 1, "reason": None},
                {"round": 2, "reason": "converged"},
            ],
        )

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(True, "converged", 2, False)

    def test_a_round_still_running_reports_no_reason(self, tmp_path):
        state = tmp_path / "s.json"
        _write_ledger(state, rounds=[{"round": 1, "reason": None}])

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert (outcome.found, outcome.reason) == (True, None)

    def test_a_ledger_for_another_run_id_is_no_evidence_and_is_reported(self, tmp_path):
        state = tmp_path / "s.json"
        _write_ledger(state, run_id="other")

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(False, None, None, True)

    def test_an_absent_ledger_is_no_evidence(self, tmp_path):
        outcome = fs.last_round_outcome(tmp_path / "missing.json", "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(False, None, None, False)

    @pytest.mark.parametrize(
        "content",
        ["{not json", "[]", json.dumps({"run_id": "abc", "rounds": []})],
        ids=["malformed", "not-an-object", "empty-rounds"],
    )
    def test_a_malformed_or_empty_ledger_is_no_evidence(self, tmp_path, content):
        state = tmp_path / "s.json"
        state.write_text(content, encoding="utf-8")

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(False, None, None, False)

    @pytest.mark.parametrize(
        ("age", "found"),
        [
            (timedelta(hours=23, minutes=59), True),
            (timedelta(hours=24), False),
            (timedelta(hours=24, minutes=1), False),
        ],
        ids=["23h59m-honored", "24h-exactly-ignored", "24h01m-ignored"],
    )
    def test_a_ledger_24_hours_old_or_older_is_no_evidence(self, tmp_path, age, found):
        state = tmp_path / "s.json"
        _write_ledger(state, started_at=_stamp(_CLOCK - age))

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome.found is found

    @pytest.mark.parametrize(
        "rounds",
        ["not-a-list", {"round": 1}, ["not-a-dict"], [3]],
        ids=["string", "object", "last-is-a-string", "last-is-a-number"],
    )
    def test_a_rounds_value_that_is_not_a_list_of_rounds_is_no_evidence(
        self, tmp_path, rounds
    ):
        state = tmp_path / "s.json"
        _write_ledger(state, rounds=rounds)

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(False, None, None, False)

    @pytest.mark.parametrize(
        "started_at",
        [
            _OMITTED,
            "",
            "yesterday",
            "2026-12-09 11:00:00",
            _stamp(_CLOCK + timedelta(hours=1)),
        ],
        ids=["missing", "empty", "unparseable", "wrong-format", "in-the-future"],
    )
    def test_a_ledger_with_no_usable_start_time_is_no_evidence(
        self, tmp_path, started_at
    ):
        """An unknown age can never expire, so it must not refuse a review
        forever."""
        state = tmp_path / "s.json"
        _write_ledger(state, started_at=started_at)

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome == fs.RoundOutcome(False, None, None, False)

    def test_reading_never_writes_the_ledger(self, tmp_path):
        state = tmp_path / "s.json"
        _write_ledger(state, run_id="other")
        before = state.read_text(encoding="utf-8")

        fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert state.read_text(encoding="utf-8") == before


class TestEscalationCause:
    """Whether a ledger's last round is an escalation, and how to say so."""

    @pytest.mark.parametrize(
        ("outcome", "cause"),
        [
            (fs.RoundOutcome(True, "converged", 3, False), None),
            (
                fs.RoundOutcome(True, "round-cap", 4, False),
                "round cap reached at round 4",
            ),
            (fs.RoundOutcome(True, None, 2, False), "fix loop unfinished at round 2"),
            (fs.RoundOutcome(True, None, 3, False), "fix loop unfinished at round 3"),
            (fs.RoundOutcome(True, None, 1, False), None),
            (
                fs.RoundOutcome(True, "stalled", 3, False),
                "fix loop ended with stalled at round 3",
            ),
            (fs.RoundOutcome(False, None, None, False), None),
            (fs.RoundOutcome(False, None, None, True), None),
        ],
        ids=[
            "converged",
            "round-cap",
            "unfinished-at-2",
            "unfinished-at-3",
            "report-only-round-1",
            "other-reason",
            "no-ledger",
            "other-changeset",
        ],
    )
    def test_the_cause_names_how_the_loop_ended_or_is_none(self, outcome, cause):
        assert outcome.escalation_cause() == cause

    def test_a_last_round_with_no_reason_and_no_round_number_is_unfinished(
        self, tmp_path
    ):
        """Without a round number the loop cannot be shown to have stayed in
        round 1, so it counts as an unfinished fix loop."""
        state = tmp_path / "s.json"
        _write_ledger(state, rounds=[{"reason": None}])

        outcome = fs.last_round_outcome(state, "abc", now=_CLOCK)

        assert outcome.round_number is None
        assert outcome.escalation_cause() == "fix loop unfinished"


def test_round_one_with_no_findings_over_a_round_capped_ledger_converges(tmp_path):
    state = tmp_path / "s.json"
    _write_ledger(
        state, started_at=_stamp(datetime.now(timezone.utc) - timedelta(hours=1))
    )

    result = _run_cli(["--round", "1", "--run-id", "abc", "--state", str(state)], "[]")

    assert result.returncode == 0, result.stderr
    rounds = json.loads(state.read_text(encoding="utf-8"))["rounds"]
    assert [(r["round"], r["reason"]) for r in rounds] == [(1, "converged")]


def test_a_relative_state_path_is_taken_from_the_project_root(tmp_path):
    """Run from a subdirectory, the ledger lands where the gate writer reads it."""
    subprocess.run(
        ["git", "init", "-q", str(tmp_path)],
        check=True,
        env=hermetic_git_env(tmp_path),
    )
    subdir = tmp_path / "pkg" / "inner"
    subdir.mkdir(parents=True)
    state = ".claude/memory/review-round-state.json"

    result = subprocess.run(
        [
            sys.executable,
            str(_SCRIPTS_DIR / "finding_signature.py"),
            "--round",
            "1",
            "--run-id",
            "abc",
            "--state",
            state,
        ],
        input="[]",
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        cwd=subdir,
        env=hermetic_git_env(tmp_path),
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / state).is_file()
    assert not (subdir / ".claude").exists()


def test_normalize_path_uses_forward_slashes_and_drops_a_leading_dot_slash():
    assert fs.normalize_path(".\\src\\cache.js") == "src/cache.js"
    assert fs.normalize_path(None) == ""
