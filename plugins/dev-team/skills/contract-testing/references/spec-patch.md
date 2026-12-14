# Spec patch

The patch that fixes a spec that fails lint. The [lint-failure stop](report-and-rerun.md#lint-failure-stop) offers it. The skill never edits the contract artifact on its own: it writes the fixes as a patch file, and it applies the patch only after the user approves it. An unattended run writes the patch and applies nothing.

## When it runs

The flow runs inside the lint-failure stop, after the stop prints its groups and the line `The skill wrote no test.`, when at least one finding belongs to a rule in the [fixes](#fixes) table. A spec with no such finding gets no patch, and the stop prints its rerun command as before.

## Fixes

One fix for each lint rule, from the [lint rules](rest/lint-rules.md#rules). A fix inserts a new key as the first key of its object, so the patch adds lines and changes no other line of the spec. The patch holds only the fixes of the findings. It holds no unrelated line.

| Rule | Fix |
| --- | --- |
| `response-schemas-closed` | Set `additionalProperties: false` on the object schema. |
| `required-fields-listed` | Add a `required` list that names each property that is not `nullable: true`. |
| `optional-fields-state-nullable` | Add `nullable: false` to the field. That is the OpenAPI default, so the meaning of the field does not change. |
| `operations-list-error-responses` | Add a `default` response whose body is a closed object schema that requires a `message` string, with an example. |
| `operation-bodies-have-examples` | Add an `example` that the body schema gives, with these placeholders: `example` for a string, `1` for a number, `true` for a boolean, and the first value of an `enum`. Copy no value from the project, as [redaction](contract-artifacts.md#redaction) says. |

The rule `request-schemas-stay-open` has no fix. The author decides whether to remove `additionalProperties: false` from the request schema or to record the [exception](rest/lint-rules.md#strict-request-exception) with a reason. The finding stays in the stop output.

## The patch file

- The patch is a unified diff, with `a/` and `b/` paths relative to the target.
- The skill writes it as a new file next to the spec, named `<spec stem>.contract-patch.diff`. For `openapi.yaml` that is `openapi.contract-patch.diff`.
- A patch of the same name from an earlier run is replaced. The skill never edits a patch in place.
- The patch is a new generated file. The [write boundary](report-and-rerun.md#write-boundary) allows it, and the tree check takes it with `--allow`, because a diff cannot carry a [header](report-and-rerun.md#generated-file-header).

## The tree check

The flow checks its own writes with the commands of the [write boundary](report-and-rerun.md#write-boundary).

1. Before it writes the patch, record the tree: `contract_report.py tree record`.
2. After the answer, verify the tree: `contract_report.py tree verify`. Pass `--allow` for the patch, and for each always-allowed file. Pass `--allow <spec>` only after the user approved the patch and the apply succeeded. A declined, unrecognized, drifted, or unattended answer never passes the spec.
3. Remove the scratch root, as the write boundary says.

Any other change to the tree is a hard error. It sets the run-level input `tree-changed`.

## Approval

The approval follows the [artifact approval rule](contract-artifacts.md#drafts): a human approves, and an unattended run or `--yes` never does. `--yes` approves the component and its roles only.

1. Print `[spec patch] <hunks> hunks in <rules> rules`, one line `<rule> (<count>)` for each rule that has a fix, and `Patch: <path>`.
2. Ask: `Apply the patch? Answer apply, decline, or show for the full diff. Any other answer declines.`
3. The answer `apply` approves. Only that exact word approves. `show` prints the full diff, then asks again. Every other answer, an empty answer, and no answer count as `decline`. They never apply.
4. Before it applies, run `git -C "<target>" apply --check "<patch>"`. If the check fails, the spec changed after the patch was written. Change nothing. Print `The patch does not apply to <spec>: the file changed after the patch was written. Nothing changed.`, the patch path, and the rerun command.
5. Apply with `git -C "<target>" apply "<patch>"`, and print `Applied to <spec>.` and `Revert: git -C "<target>" apply -R "<patch>"`. Append an `approval` entry to the audit log with the patch path as `evidence_shown`.
6. Write no test in either case. The rerun lints the spec again.

| Run | Spec | Tests | Printed after the summary |
| --- | --- | --- | --- |
| `apply`, patch applies | Patched | None | The applied line, the revert command, the rerun command. |
| `decline` or any other answer | Unchanged | None | `Patch kept:` and the patch path, the apply command, the rerun command. |
| `apply`, patch does not apply | Unchanged | None | The does-not-apply line, the patch path, the rerun command. |
| Unattended or `--yes` | Byte-identical | None | `The skill applied nothing. Generation was blocked by lint.`, the patch path, the apply command, the rerun command. |

Every outcome ends with `contract-testing-result: blocked`. A caller then sees that the run generated no test.

A declined run prints this, after the stop's own groups:

```text
[spec patch] 3 hunks in 5 rules
response-schemas-closed (2)
required-fields-listed (1)
optional-fields-state-nullable (2)
operations-list-error-responses (1)
operation-bodies-have-examples (1)
Patch: openapi.contract-patch.diff
Apply the patch? Answer apply, decline, or show for the full diff. Any other answer declines.
Declined. The spec is unchanged and the skill wrote no test.
Patch kept: openapi.contract-patch.diff
Apply: git -C "<target>" apply "openapi.contract-patch.diff"
Next: /contract-testing "<target>" --component "<component>"
contract-testing-result: blocked
```

## Limits

- A patch is as good as the lint rules. It makes the spec pass them. It does not check that an example or a `required` list is right for the API, so the user reviews the diff.
- The patch of a YAML spec follows the same rule: a new key goes first in its mapping, with the indentation of its siblings.
