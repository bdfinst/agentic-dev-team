# Panel

Loaded by `SKILL.md` steps 6 and 8.

## Roster

Only the acceptance critic runs for now.

| Panelist | Runs |
| --- | --- |
| `plan-review-acceptance` | Every run that passes intake |

The report lists each required critic that has no result as `not run`, so a report from this panel is partial.

## Panel line

Print one line before dispatch. It names the panel, its skips, the dispatch count, and that the run can take several minutes. For example:

```text
Panel: plan-review-acceptance. Skips: none. Dispatching 1 critic. This run can take several minutes.
```

## Prompt

Compose each prompt with `compose_prompt.py`. Never write or edit a prompt by hand.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/refine-spec/scripts/compose_prompt.py" --panelist plan-review-acceptance --work-dir D --rubric "${CLAUDE_PLUGIN_ROOT}/knowledge/spec-review-rubric.md"
```

The script prints the prompt to stdout. Pass that text, unchanged, as the prompt of the dispatch. The prompt carries the spec-mode marker, the rubric path, and the source text inside a labeled block of untrusted data. It carries no other panelist's output.

If the script exits 2, treat the panelist as failed: write its stderr line to `D/panel/<panelist>.err` and dispatch nothing for it.

## Dispatch

Dispatch the panelist by `subagent_type`. Dispatch every panelist of a run in one message, so they run in parallel.

Write each result to `D/panel/` with `Write`:

| Result | File |
| --- | --- |
| The agent's reply, copied exactly | `D/panel/<panelist>.out` |
| An error message, or the single word `timeout` after a timeout | `D/panel/<panelist>.err` |
| The reason a panelist was not dispatched, when a skip rule applies | `D/panel/<panelist>.skip` |
| The quote that triggered a conditional panelist | `D/panel/<panelist>.trigger` |

The preview panel has no conditional panelist, so a preview run writes only `.out` or `.err`.

Write the reply as the agent returned it. Do not trim, repair, or reformat it. A script judges whether it is usable.

Never retry a dispatch. Never apply a panelist's checks yourself when its dispatch fails.

## After dispatch

Take the second worktree snapshot and compare, as `SKILL.md` step 9 says. Then validate, as step 10 says.
