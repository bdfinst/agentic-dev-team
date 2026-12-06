"""Doc-shape contract for issue #1396 / plans/descriptive-step-back-references.md
(Slice 1): bare prose back-references to numbered steps (e.g. "(Step 2b)")
are relabeled to name the step's action inline, and two wrong-step-number
bugs in session-review/SKILL.md ("Step 2b" for what is actually "3b";
"Step 0" for what is actually "1") are corrected. Step *headings* are
untouched everywhere — only prose back-references change.
"""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT

CD_TEST_ARCHITECTURE = PLUGIN_ROOT / "skills" / "cd-test-architecture" / "SKILL.md"
TEST_EVALUATION = PLUGIN_ROOT / "docs" / "test-evaluation.md"
SESSION_REVIEW = PLUGIN_ROOT / "skills" / "session-review" / "SKILL.md"
DOCKER_IMAGE_AUDIT = PLUGIN_ROOT / "skills" / "docker-image-audit" / "SKILL.md"


def _cd_test_architecture_text() -> str:
    return CD_TEST_ARCHITECTURE.read_text()


def _test_evaluation_text() -> str:
    return TEST_EVALUATION.read_text()


def _session_review_text() -> str:
    return SESSION_REVIEW.read_text()


def _docker_image_audit_text() -> str:
    return DOCKER_IMAGE_AUDIT.read_text()


# --- cd-test-architecture/SKILL.md ------------------------------------------


def test_cd_test_architecture_names_step_2b_at_the_out_of_repo_check():
    text = _cd_test_architecture_text()
    assert (
        "see Step 2b — locate and harvest out-of-repo tests). Do not conclude" in text
    )


def test_cd_test_architecture_names_step_1_at_the_behavior_inventory_mapping():
    text = _cd_test_architecture_text()
    assert "from Step 1 (inventory the application's components)." in text


def test_cd_test_architecture_names_step_2b_at_the_source_material_flag():
    text = _cd_test_architecture_text()
    assert (
        "as the *source material* (Step 2b — locate and harvest out-of-repo tests), "
        "not the destination" in text
    )


def test_cd_test_architecture_names_step_2b_at_the_migration_path_intro():
    text = _cd_test_architecture_text()
    assert (
        "out-of-repo (Step 2b — locate and harvest out-of-repo tests), the harvested"
        in text
    )


def test_cd_test_architecture_has_no_bare_step_2b_back_reference_left():
    text = _cd_test_architecture_text()
    assert "(Step 2b)" not in text


def test_cd_test_architecture_step_1_and_2b_headings_are_unchanged():
    text = _cd_test_architecture_text()
    assert "### 1. Inventory the application's components" in text
    assert "### 2b. Locate and harvest out-of-repo tests" in text


# --- docs/test-evaluation.md -------------------------------------------------


def test_test_evaluation_names_step_2b_at_the_sparse_tests_check():
    text = _test_evaluation_text()
    assert (
        "see Step 2b (locate and harvest out-of-repo tests) before concluding." in text
    )


def test_test_evaluation_names_step_2b_at_the_behavior_inventory_intro():
    text = _test_evaluation_text()
    assert (
        "as a behavior inventory (Step 2b — locate and harvest out-of-repo tests) "
        "and builds the migration path" in text
    )


def test_test_evaluation_names_the_cross_skill_step_3_in_the_farley_score_row():
    text = _test_evaluation_text()
    assert (
        "called by `/test-design` Step 3 (Score the in-scope tests via Farley Score)"
        in text
    )


def test_test_evaluation_has_no_bare_step_2b_back_reference_left():
    text = _test_evaluation_text()
    assert "(Step 2b)" not in text
    assert "Step 2b before concluding" not in text


def test_test_evaluation_has_no_bare_cross_skill_step_3_reference_left():
    text = _test_evaluation_text()
    assert "`/test-design` Step 3 |" not in text


def test_test_evaluation_step_2b_heading_is_unchanged():
    text = _test_evaluation_text()
    assert "### Step 2b: Locate and harvest out-of-repo tests" in text


# --- session-review/SKILL.md --------------------------------------------------


def test_session_review_corrects_raw_log_tier_step_number_at_orchestrator_constraints():
    text = _session_review_text()
    assert (
        "the gated raw-log tier (Step 3b — the raw-log semantic tier): even there"
        in text
    )


def test_session_review_corrects_telemetry_sync_step_number_at_extract():
    text = _session_review_text()
    assert (
        "**Only when `--cross-machine` synced in Step 1 (cross-machine telemetry "
        "sync)**,\nalso build the cross-machine rollup" in text
    )


def test_session_review_names_step_3_at_the_escalation_lever_handoff():
    text = _session_review_text()
    assert "set the hand-off in Step 3 (Analyze, digest-only)." in text


def test_session_review_corrects_telemetry_sync_step_number_at_raw_log_tier():
    text = _session_review_text()
    assert (
        "the `$CLONE/digests` from Step 1 (cross-machine telemetry sync)); "
        "if no telemetry repo synced" in text
    )


def test_session_review_corrects_raw_log_tier_step_number_at_methodology_lens():
    text = _session_review_text()
    assert (
        "from Step 3b — the raw-log semantic tier — only) observes the "
        "*operator's own habits*" in text
    )


def test_session_review_has_no_wrong_step_2b_for_raw_log_tier_left():
    text = _session_review_text()
    assert "(Step 2b)" not in text
    assert "from Step 2b only" not in text


def test_session_review_has_no_wrong_step_0_for_telemetry_sync_left():
    text = _session_review_text()
    assert "synced in Step 0" not in text
    assert "digests` from Step 0" not in text


def test_session_review_has_no_bare_step_3_at_escalation_lever_left():
    text = _session_review_text()
    assert "hand-off in Step 3." not in text


def test_session_review_step_headings_are_unchanged():
    text = _session_review_text()
    assert (
        "### 0. Queued Findings — surface pending-review queue before fresh analysis"
        in text
    )
    assert "### 1. Cross-machine Telemetry — opt-in only (#178, #1480)" in text
    assert "### 3. Analyze (digest-only)" in text
    assert (
        "### 3b. Raw-log semantic tier — only the worst sessions (#214, Delta A/B)"
        in text
    )


# --- docker-image-audit/SKILL.md ---------------------------------------------


def test_docker_image_audit_names_step_2b_at_the_hadolint_limitations_note():
    text = _docker_image_audit_text()
    assert (
        "call those out in Step 2b (Structural Analysis) if the base image "
        "lacks a specific patch version" in text
    )


def test_docker_image_audit_has_no_bare_step_2b_left_at_the_limitations_note():
    text = _docker_image_audit_text()
    assert "call those out in Step 2b if" not in text


def test_docker_image_audit_already_descriptive_mentions_are_unchanged():
    """L24 and L108 already named the step inline before this change — pin
    them exactly so a future edit can't silently regress or double-describe."""
    text = _docker_image_audit_text()
    assert (
        "still run the structural analysis (Step 2b). A tool-free audit is "
        "better than no audit." in text
    )
    assert (
        "run Step 2 (hadolint) + Step 2b (structural analysis) and report "
        "findings conversationally" in text
    )


def test_docker_image_audit_step_2b_heading_is_unchanged():
    text = _docker_image_audit_text()
    assert "### Step 2b: Structural Analysis" in text


# --- cross-file: consciously out-of-scope exclusion is pinned ---------------


def test_cd_test_architecture_step_0_mention_is_unchanged_out_of_scope():
    """L161 already carries an inline description ("loaded a ... profile")
    and was deliberately left alone — see the plan's Goal section. Pinned so
    a future edit doesn't silently touch it without updating that rationale."""
    text = _cd_test_architecture_text()
    assert (
        "When Step 0 loaded a `knowledge/test-stack-profiles/<stack>.md` "
        "profile, **cite that profile**" in text
    )
