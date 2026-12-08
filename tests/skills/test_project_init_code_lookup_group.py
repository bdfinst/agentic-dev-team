"""Content-guard over project-init SKILL.md's Step 4c code-lookup flow: the
install and index-build commands, the detection probes, the state tokens
other steps read, and the consent gates (the keyless pair is offered as one
group; Graphify is a separate opt-in that writes nothing before it accepts).
"""

from __future__ import annotations

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "project-init" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


# --- All-or-none keyless group -----------------------------------------------


# contract-pin: command: consent gate: [Y/n] prompt recommends yes when a tool is missing
def test_group_recommends_yes_when_missing():
    # The prompt's recommended default is yes ([Y/n]) when anything is missing.
    assert "[Y/n]" in _text()


# contract-pin: schema-field: consent gate: install_declined entry stops re-offering a declined tool
def test_group_respects_prior_explicit_decline():
    text = _text()
    assert "install_declined" in text
    assert "excluded from the" in text or "excluded from" in text


# contract-pin: command: consent gate: Graphify opt-in discloses its CLAUDE.md write and git hooks
def test_group_discloses_graphify_repo_footprint():
    text = _text()
    # The prompt copy must name Graphify's CLAUDE.md write + git hooks.
    assert "CLAUDE.md" in text and "git hooks" in text


# --- Repowise sub-section ----------------------------------------------------


# contract-pin: command: repowise CLI flag --no-prose and the .repowise/ gitignore entry
def test_repowise_install_is_keyless_and_gitignored():
    text = _text()
    assert "--no-prose" in text  # keyless index (no --index-only flag exists)
    assert ".repowise/" in text  # gitignored index location


# contract-pin: command: claude mcp add and the plugin_repowise_repowise server name
def test_repowise_registers_mcp_and_flags_server_name_coupling():
    text = _text()
    assert "mcp add" in text
    assert "plugin_repowise_repowise" in text  # server-name caveat


# contract-pin: command: command -v repowise probe run by the shell
def test_repowise_has_detection_probe():
    text = _text()
    assert "command -v repowise" in text


# --- #1134: CodeGraph + Repowise install AND build keyless indexes -----------


# contract-pin: command: npm install -g @colbymchenry/codegraph run by the shell
def test_codegraph_installs_keyless_package():
    # Accepting the group installs the CLI, not just prints instructions.
    assert "npm install -g @colbymchenry/codegraph" in _text()


# contract-pin: command: codegraph init . run by the shell
def test_codegraph_builds_index_non_interactively():
    text = _text()
    assert "codegraph init ." in text
    assert "codegraph init -i" not in text  # no interactive flag (#1134)


# --- #1224: Graphify's AST build is keyless; only enrichment is key-gated -----


# contract-pin: command: graphify extract . and graphify update . run by the shell, graphify-out/graph.json probe
def test_graphify_build_is_idempotent_with_update_fallback():
    text = _text()
    assert "graphify extract ." in text  # fresh build
    assert "graphify update ." in text  # incremental refresh when graph exists
    assert "graphify-out/graph.json" in text  # idempotency probe


# --- #1141: keyless pair decoupled from key-gated Graphify -------------------


# contract-pin: command: consent gate: keyless group prompt omits Graphify
def test_keyless_group_prompt_omits_graphify():
    text = _text()
    # The keyless group prompt lists only CodeGraph + Repowise, so the pair can
    # be accepted alone without triggering Graphify's key-required build.
    prompt = text.split("**The keyless group prompt.**", 1)[1].split(
        "**The Graphify opt-in", 1
    )[0]
    assert "CodeGraph" in prompt and "Repowise" in prompt
    assert "Graphify" not in prompt


# contract-pin: command: consent gate: Graphify has its own opt-in prompt after the keyless pair
def test_graphify_is_separate_optin_after_keyless_pair():
    text = _text()
    # Graphify is a separate opt-in (repo-level footprint), offered after the pair.
    assert "its own opt-in prompt after the keyless pair" in text


# contract-pin: command: ANTHROPIC_API_KEY and GOOGLE_API_KEY probes for the graphify CLI
def test_graphify_optin_detects_provider_keys():
    text = _text()
    # Detection checks for the provider keys graphify's own error lists.
    assert "ANTHROPIC_API_KEY" in text
    assert "GOOGLE_API_KEY" in text


# contract-pin: command: consent gate: Graphify integration writes only after the Step 4c opt-in accepts
def test_graphify_native_integration_gated_on_optin_accept():
    text = _text()
    # The Graphify sub-section documents that its file writes only happen when
    # the opt-in is accepted — not when a key is present.
    assert "only after the Graphify opt-in in Step 4c accepts" in text


# contract-pin: command: names of the CodeGraph, Repowise and Graphify tools that Step 4c installs
def test_step_4c_names_the_three_code_lookup_tools():
    text = _text()
    assert "CodeGraph" in text and "Repowise" in text and "Graphify" in text


# contract-pin: command: /project-init re-run hint and the Read/Grep/Glob fallback tools named in the decline message
def test_group_prints_terminal_visible_decline_message():
    text = _text()
    assert "fall back to Read/Grep/Glob" in text
    assert "re-run /project-init" in text


# contract-pin: schema-field: build_failed outcome token the Graphify build step reports
def test_graphify_build_is_non_fatal():
    text = _text()
    # Extraction failure (e.g. no key) is reported, not aborting setup.
    assert "build_failed" in text


# contract-pin: schema-field: enrichment_skipped_no_key outcome token the Graphify build step reports
def test_graphify_build_records_enrichment_skipped_no_key():
    text = _text()
    assert "enrichment_skipped_no_key" in text
    assert "install_skipped_no_key" not in text  # the old skip-entirely flag is gone
