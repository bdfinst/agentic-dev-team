# Bring the branch up to date

Reference for `/code-review` step 1a. The review loop edits the real branch, so
the branch must contain the current `origin/<default>` before any file is listed
or staged. A stale base makes reviewers report findings the default branch
already fixed.

`scripts/sync_base.py` does the git work and prints one JSON object. Its `action`
field is the result. The command exits 0 for every result, failures included. An
argument error or an unexpected exception exits non-zero. A local-only branch is
rebased. A published branch gets `origin/<default>` merged in. The script never
pushes and never stashes.

The script is a facade over sibling modules in the same directory:
`sync_base_decide.py` (the pure decision), `sync_base_git.py` (git helpers and the
update record), `sync_base_probe.py` (reads branch state from git and `gh`),
`sync_base_update.py` (`start` and `continue`), and `sync_base_undo.py` (`finish`
and `abort`).

## Procedure

1. Map the skill flags to `--skip-reason` with the table under Flags. When
   several flags apply, use the first row that matches.
2. When no skip reason applies, print one line per phase: `Fetching origin...`,
   then `Updating the branch...`. The `start` command does both.
3. Run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" start --skip-reason <reason> --since <ref>
   ```

   Leave out `--skip-reason` when no flag maps to one. Leave out `--since` when
   the run has no `--since`. Pass the `--since` ref unchanged.
4. Find the row for `action` in Results. Print its report line with the
   `<placeholders>` filled from the JSON fields. Do what its Next column says.
5. If the command exits non-zero or prints no JSON, print `Cannot update: the
   update script exited <exit code>: <stderr>. Fix the cause, then re-run.` and
   STOP.
6. On every path that continues with step 1 of the review, updated or not, when
   the run has `--since <ref>`, first run
   `sync_base.py resolve-since --since <ref>` with the same script path. Use the
   `since` value it prints wherever the later steps use `<ref>`. For the default
   branch it prints `origin/<default>`, so a stale local branch is never used.

Print every report line before step 1 of the review starts.

## Flags

| Skill flag | `--skip-reason` |
| --- | --- |
| `--background` | `background` |
| `--json` | `json` |
| `--internal` | `internal` |
| `--path <dir>` | `path` |
| `--all` | `all` |

Skip rules run before the dirty-tree check, so a skipped run never asks a
question. `--since <ref>` updates only when `<ref>` names the default branch. The
script skips any other ref, a detached HEAD, the default branch itself, and a
repository with no remote default.

Print these words for the `skip` reason:

| `reason` from the JSON | Words in the report line |
| --- | --- |
| `background` | background review |
| `json` | JSON output |
| `internal` | internal dispatch |
| `path` | `--path` scope |
| `all` | `--all` scope |
| `since` | `--since` with a ref that is not the default branch |
| any other value | the value, unchanged |

## Results

| Result | Report line | Next | Undo line |
| --- | --- | --- | --- |
| `skip` | Not updated: <reason words> | Continue with step 1. | none |
| `up-to-date` | Branch is up to date with origin/<default>. | Continue with step 1. | none |
| `rebased` | Updated branch: rebased onto origin/<default> | Go to Clean update when `resolved_files` is empty. Otherwise go to Verify. | `Undo (before review commits; discards later commits): git reset --hard <pre_sha>` |
| `merged` | Updated branch: merged origin/<default> | Go to Clean update when `resolved_files` is empty. Otherwise go to Verify. | `Undo (before review commits; discards later commits): git reset --hard <pre_sha>` |
| `stop-dirty` | Not updated: uncommitted changes | List the `files`. Ask the user to choose "review without updating" or "stop". On "review without updating", print the report line and continue with step 1. On "stop", end the run. Never run `git stash`. | none |
| `fetch-failed` | Cannot update: fetch of <remote> failed: <error>. Check network or auth, then re-run. | STOP. Run no review. | none |
| `error` | Cannot update: git exited <exit_code>: <error>. Fix the cause, then re-run. | When `exit_code` is null, the script itself refused: print `Cannot update: <error>. Fix the cause, then re-run.` instead. STOP. Run no review. | none |
| `in-progress` | Update unfinished: <reason>. <guidance> | STOP. Run no review. The `guidance` field differs by `reason`: a running rebase or merge is continued or aborted; an `unverified update` is verified and finished, or aborted; an `unfinished update`, which is no longer running, is cleared with `sync_base.py abort`. | none |
| `stale-state` | Cannot update: the saved update record belongs to another branch or commit, so `sync_base.py abort` refuses it and changes nothing. Run `sync_base.py finish` to discard the record, then re-run. If a rebase or merge is in progress, end it with git first. | STOP. Run no review. | none |
| `conflict` | Resolving <N> conflicted file(s)... | Go to Resolve conflicts. | none |
| `unresolved` | Still unresolved: <files>. | Go to Resolve conflicts; keep resolving the listed files. | none |
| `finished` | Update verified. | Print the report line, the resolved-file lines, and the undo line of the `rebased` or `merged` result. Continue with step 1. | none |
| `aborted` | Update aborted: branch restored to <pre_sha>. | When `discarded_files` is not empty, add the line `Discarded uncommitted edits: <discarded_files>`. STOP. | none |
| `nothing-to-abort` | Nothing to restore: no update is recorded. | STOP. Run no review. | none |
| `nothing-to-continue` | Cannot update: no rebase or merge is in progress. Check the branch with `git status`, then re-run. | STOP. Run no review. | none |
| `nothing-to-finish` | Cannot update: no update record is left to finish. Check the branch with `git status`, then re-run. | STOP. Run no review. | none |

Print the undo line once, after `finish` returns `finished`, never earlier. It is
valid only before the review adds commits. Its `<pre_sha>` is the `pre_sha` field
of the `rebased` or `merged` result.

The script sets a null `exit_code` on an `error` it raises itself: the branch or
HEAD changed while fetching, so nothing was updated, or an abort did not restore
the pre-update state.

`abort` also returns `stale-state` for a completed update whose record names the
default branch. It never resets that branch.

## Resolve conflicts

Runs on a `conflict` result. The rebase or merge is paused in the work tree. Print
the report line once, at the first `conflict` of the update; a later `conflict`
from `continue` is the next commit of the same rebase, so print nothing new.

1. For each file in `files`, read both sides and decide first. A conflict is a
   judgment call when both sides changed the same logic. Adjacent edits and
   import lines are not. One side deleting a file the other changed is a judgment
   call when the deletion should win: git leaves the changed file in place, and
   `git add <path>` records a deletion only for a file that is already gone. On a
   judgment call, go to Abort. Edit no further file.
2. Otherwise edit the file so it keeps both sides' intent. Git's own "ours" and
   "theirs" depend on the update: in a rebase, "ours" is origin/<default> and
   "theirs" is this branch's commit; in a merge, "ours" is this branch and
   "theirs" is origin/<default>. Remove every conflict marker. Run
   `git add <path>`.
3. Keep one line per file: `<path>: <kept ours|kept theirs|combined> — <reason>`.
   In these lines, "ours" is always this branch's change and "theirs" is always
   origin/<default>'s change, in a rebase and in a merge.
4. When every file is staged, run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" continue
   ```

5. Find the row for `action` in Results. On `conflict` (the next commit of a
   rebase) repeat from step 1 with its `files`. On `unresolved` repeat from step 2
   for its `files`. On `rebased` or `merged`, go to Verify. Any other row: do its
   Next column. Keep the lines from step 3 across every call. The completed
   result's `resolved_files` is the union, so check that each file has a line.

## Clean update

Runs on `rebased` or `merged` with an empty `resolved_files`. Nothing was resolved,
so there is nothing to verify. Clear the update record so the next run starts clean:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" finish
```

Print the undo line of the result, then continue with step 1. Any `finish` result
other than `finished`: do its Results row.

## Verify

Runs on `rebased` or `merged` with a non-empty `resolved_files`. The update is
complete but unverified, and no review agent runs yet.

1. Detect the test and lint commands with the detection in
   [`/pr` Step 2](../pr/SKILL.md#2-run-quality-gate): its Tests and Lint items.
   Skip its type check and code review items.
2. Print `Verifying: <test/lint command>...` with the detected commands. When none
   are detected, print `Verifying: no test or lint command found` and go to step 4.
3. Run the commands in order. Stop at the first non-zero exit and go to Abort.
4. Run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" finish
   ```

5. Find the row for `action` in Results and do its Next column.

## Abort

Runs on a judgment-call conflict, or on a failing test or lint after resolution.
Dispatch no agent.

1. Run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" abort
   ```

   It restores the exact pre-update commit, also after a completed update.
2. Print the cause. For a conflict: `Cannot update: conflicts in <files> need a
   decision: both sides changed the same logic in <judgment-call files>. Resolve
   them yourself, then re-run.` For failing tests or lint: `Cannot update:
   <command> failed after resolving conflicts: <failing tests or output>. Fix
   them on the base branch, then re-run.`
3. Find the row for `action` in Results and print its report line. On
   `stale-state` the abort changed nothing. Do its Next column.
4. STOP. Dispatch no agent.
