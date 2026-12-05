# Panel

Loaded by `SKILL.md` steps 6 and 8.

## Roster

The required panel is four plan critics. Dispatch all four on every run that passes intake.

| Panelist | Runs |
| --- | --- |
| `plan-review-acceptance` | Every run that passes intake |
| `plan-review-strategic` | Every run that passes intake |
| `plan-review-design` | Every run that passes intake |
| `plan-review-ux` | Every run that passes intake |

`plan-review-ux` can return a skip envelope when the spec has no user-facing surface. That skip comes from the critic and is not a reason to leave it out of the dispatch.

The report lists each required critic that has no result as `not run`.

## Conditional panelists

### security-engineer

Add `security-engineer` to the panel when any input touches one of these security surfaces:

- authentication
- authorization
- personal data
- secrets
- cryptography
- an external integration
- a new API surface

Decide from the source text, not from the argument alone. Compose its prompt with `compose_prompt.py` like any other panelist, and dispatch it in the same message as the required critics.

When it is dispatched, copy the passage that triggered it, exactly as the source holds it, to `D/panel/security-engineer.trigger`. One unbroken passage from one source is enough. A script checks the quote against every source.

When no input touches a security surface, do not dispatch it. Write the reason `no security surface` to `D/panel/security-engineer.skip`. "The export button is blue" is a spec with no security surface.

## Panel line

Print one line before dispatch. It names the panel, its skips, the dispatch count, and that the run can take several minutes. For example:

```text
Panel: plan-review-acceptance, plan-review-strategic, plan-review-design, plan-review-ux. Skips: none. Dispatching 4 critics. This run can take several minutes.
```

Name each skipped conditional panelist and its reason under `Skips`, such as `Skips: security-engineer (no security surface)`. The count covers the panelists you dispatch.

## Prompt

Compose each prompt with `compose_prompt.py`. Never write or edit a prompt by hand.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/refine-spec/scripts/compose_prompt.py" --panelist <panelist> --work-dir D --rubric "${CLAUDE_PLUGIN_ROOT}/knowledge/spec-review-rubric.md"
```

The script prints the prompt to stdout. Pass that text, unchanged, as the prompt of the dispatch. The prompt carries the spec-mode marker, the rubric path, and the source text inside a labeled block of untrusted data. It carries no other panelist's output.

If the script exits 2, treat the panelist as failed: write its stderr line to `D/panel/<panelist>.err` and dispatch nothing for it.

## Dispatch

Dispatch the panelist by `subagent_type`. Dispatch every panelist of a run in one message, so they run in parallel. Pass no panelist's output to another panelist: each prompt carries the sources and nothing else.

Write each result to `D/panel/` with `Write`:

| Result | File |
| --- | --- |
| The agent's reply, copied exactly | `D/panel/<panelist>.out` |
| An error message, or the single word `timeout` after a timeout | `D/panel/<panelist>.err` |
| The reason a panelist was not dispatched, when a skip rule applies | `D/panel/<panelist>.skip` |
| The quote that triggered a conditional panelist | `D/panel/<panelist>.trigger` |

A required panelist writes only `.out` or `.err`. A conditional panelist writes `.skip` when skipped. `security-engineer` also writes `.trigger` when dispatched.

Write the reply as the agent returned it. Do not trim, repair, or reformat it. A script judges whether it is usable.

Never retry a dispatch. Never apply a panelist's checks yourself when its dispatch fails.

## After dispatch

Take the second worktree snapshot and compare, as `SKILL.md` step 9 says. Then validate, as step 10 says.
