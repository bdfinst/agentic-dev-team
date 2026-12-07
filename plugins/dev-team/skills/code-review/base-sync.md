# Bring the branch up to date

Reference for `/code-review` step 1a. The review loop edits the real branch, so
the branch must contain the current `origin/<default>` before any file is listed
or staged. A stale base makes reviewers report findings the default branch
already fixed.

`scripts/sync_base.py` does the git work and prints one JSON object. Its `action`
field is the result. The command always exits 0. A local-only branch is rebased.
A published branch gets `origin/<default>` merged in. The script never pushes and
never stashes.

## Procedure

1. Map the skill flags to `--skip-reason` with the table under Flags. When
   several flags apply, use the first row that matches.
2. When no skip reason applies, print `Fetching origin and updating the branch...`.
3. Run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/sync_base.py" start --skip-reason <reason> --since <ref>
   ```

   Leave out `--skip-reason` when no flag maps to one. Leave out `--since` when
   the run has no `--since`. Pass the `--since` ref unchanged.
4. Find the row for `action` in Results. Print its report line with the
   `<placeholders>` filled from the JSON fields. Do what its Next column says.
5. If the command exits non-zero or prints no JSON, print `Cannot update: git
   exited <exit code>: <stderr>. Fix the cause, then re-run.` and STOP.
6. After `rebased`, `merged`, or `up-to-date`, when the run has `--since <ref>`,
   run `sync_base.py resolve-since --since <ref>` with the same script path. Use the
   `since` value it prints wherever the later steps use `<ref>`. For the default
   branch it prints `origin/<default>`, so a stale local branch is never used.

Print every report line before step 1 of the review starts. Print the undo line
right after the report line of a `rebased` or `merged` result.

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
| `rebased` | Updated branch: rebased onto origin/<default> | Print the undo line. Continue with step 1. | `Undo (before review commits; discards later commits): git reset --hard <pre_sha>` |
| `merged` | Updated branch: merged origin/<default> | Print the undo line. Continue with step 1. | `Undo (before review commits; discards later commits): git reset --hard <pre_sha>` |
| `stop-dirty` | Not updated: uncommitted changes | List the `files`. Ask the user to choose "review without updating" or "stop". On "review without updating", print the report line and continue with step 1. On "stop", end the run. Never run `git stash`. | none |
| `fetch-failed` | Cannot update: fetch of <remote> failed: <error>. Check network or auth, then re-run. | STOP. Run no review. | none |
| `error` | Cannot update: git exited <exit_code>: <error>. Fix the cause, then re-run. | STOP. Run no review. | none |
| `in-progress` | Update unfinished: <reason>. <guidance> | STOP. Run no review. | none |
| `stale-state` | Cannot update: the saved update record does not match this branch. Run `sync_base.py abort`, then re-run. | STOP. Run no review. | none |
| `conflict` | Cannot update: conflicts in <files>. | Run `sync_base.py abort`. Print this line, then the `aborted` line. STOP. Dispatch no agent. | none |
| `aborted` | Update aborted: branch restored to <pre_sha>. | When `discarded_files` is not empty, add the line `Discarded uncommitted edits: <discarded_files>`. STOP. | none |
| `nothing-to-abort` | Nothing to restore: no update is recorded. | STOP. Run no review. | none |
| `unresolved` | Cannot update: unexpected result <reason>. Check the branch with `git status`, then re-run. | Not reached before conflict resolution exists. STOP. | none |
| `nothing-to-continue` | Cannot update: unexpected result <reason>. Check the branch with `git status`, then re-run. | Not reached before conflict resolution exists. STOP. | none |
| `finished` | Cannot update: unexpected result <reason>. Check the branch with `git status`, then re-run. | Not reached before conflict resolution exists. STOP. | none |
| `nothing-to-finish` | Cannot update: unexpected result <reason>. Check the branch with `git status`, then re-run. | Not reached before conflict resolution exists. STOP. | none |

The undo line is valid only before the review adds commits. Its `<pre_sha>` is
the `pre_sha` field of the result.
