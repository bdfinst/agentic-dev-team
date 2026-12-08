"""Content-guard over project-init SKILL.md's Step 4c code-lookup flow: the
install and index-build commands, the detection probes, the state tokens
other steps read, and the consent gates (the keyless pair is offered as one
group; Graphify is a separate opt-in that writes nothing before it accepts).
"""

from __future__ import annotations

from skill_doc_helpers import collapsed, section

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "project-init" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _step_4c() -> str:
    """Step 4c's own text, up to its first `####` per-tool sub-section."""
    step = section(_text(), r"^### Step 4c", boundary_pattern=r"^#### ")
    assert step, "SKILL.md has no Step 4c"
    return step


def _keyless_group_block() -> str:
    """Step 4c from the detection rules through the keyless group prompt and its
    yes/no branches, up to the Graphify opt-in."""
    before_graphify = _step_4c().split("**The Graphify opt-in", 1)[0]
    return before_graphify.split("**The keyless group prompt.**", 1)[1]


def _graphify_optin_block() -> str:
    """Step 4c's Graphify opt-in: its steps and the prompt shown to the user."""
    return collapsed(_step_4c().split("**The Graphify opt-in", 1)[1])


# --- All-or-none keyless group -----------------------------------------------


# contract-pin: command: consent gate of the Step 4c keyless group prompt, which asks once to install the missing CodeGraph and Repowise with a [Y/n] default of yes
def test_group_recommends_yes_when_missing():
    assert "[Y/n]" in _keyless_group_block()


# contract-pin: schema-field: consent gate of Step 4c, which skips a tool whose install_declined entry in .claude/init-state.json records a prior explicit decline
def test_group_respects_prior_explicit_decline():
    step = collapsed(_step_4c())
    assert "install_declined" in step
    assert "a declined tool is excluded from the" in step


# contract-pin: command: consent gate of the Step 4c Graphify opt-in prompt, which must disclose the CLAUDE.md write and the git hooks it installs before the user accepts
def test_group_discloses_graphify_repo_footprint():
    optin = _graphify_optin_block()
    assert "CLAUDE.md" in optin
    assert "installs git hooks" in optin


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


# contract-pin: command: consent gate of the Step 4c keyless group prompt, which lists only CodeGraph and Repowise so accepting the pair never starts Graphify's build
def test_keyless_group_prompt_omits_graphify():
    prompt = _keyless_group_block()
    assert "CodeGraph" in prompt and "Repowise" in prompt
    assert "Graphify" not in prompt


# contract-pin: command: consent gate of Step 4c, which offers Graphify as a separate opt-in prompt after the keyless pair rather than inside the group prompt
def test_graphify_is_separate_optin_after_keyless_pair():
    assert "its own opt-in prompt after the keyless pair" in collapsed(_step_4c())


# contract-pin: command: ANTHROPIC_API_KEY and GOOGLE_API_KEY probes for the graphify CLI
def test_graphify_optin_detects_provider_keys():
    text = _text()
    # Detection checks for the provider keys graphify's own error lists.
    assert "ANTHROPIC_API_KEY" in text
    assert "GOOGLE_API_KEY" in text


# contract-pin: command: consent gate of the Graphify sub-section, whose repo-level file writes run only after the Step 4c Graphify opt-in accepts
def test_graphify_native_integration_gated_on_optin_accept():
    subsection = section(_text(), r"^#### Graphify", boundary_pattern=r"^### ")
    assert subsection, "SKILL.md has no Graphify sub-section"
    assert "only after the Graphify opt-in in Step 4c accepts" in collapsed(subsection)


# contract-pin: command: CodeGraph, Repowise and Graphify, the three tools whose install commands Step 4c runs once the user consents
def test_step_4c_names_the_three_code_lookup_tools():
    step = _step_4c()
    assert "CodeGraph" in step and "Repowise" in step and "Graphify" in step


# contract-pin: command: consent gate of the Step 4c keyless group prompt, whose "no" branch prints a decline message telling the user agents fall back to Read/Grep/Glob and to re-run /project-init to be offered again
def test_group_prints_terminal_visible_decline_message():
    block = collapsed(_keyless_group_block())
    assert "fall back to Read/Grep/Glob" in block
    assert "re-run /project-init" in block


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
