# REST consumer spec

The inputs that a consumer run of the [REST profile](../profiles/rest.md#consumer-spec) needs before it generates a test. The [consumer tests](consumer-tests.md) read the provider's published OpenAPI file. A client cannot be tested against a spec that the run does not have, or against a spec that can change under the test. The run therefore needs the location of the spec and a pinned version of it.

## Inputs

| Input | Argument | Accepted | Missing when |
| --- | --- | --- | --- |
| Provider spec | `--provider-spec "<path or URL>"` | A path to the OpenAPI file, or a URL that starts with `http://` or `https://`. | The argument is absent, or its value is empty or only white space. |
| Spec version | `--spec-version "<version>"` | A tag, a commit id, or a semantic version, such as `v1.4.0`, `1.4.0`, or `3f9c2ab`. | The argument is absent, its value is empty or only white space, or its value is a [floating name](#floating-names). |

The run treats a path and a URL in the same way. The check reads the two values. It does not open the file and does not fetch the URL.

### Floating names

A floating name points at a different spec each time that the provider publishes. It is not a pin. The run treats it as a missing version. The names are `latest`, `main`, `master`, and `head`, in any letter case. A tag or commit id that merely contains one of these words, such as `v1.4.0-main-fix`, is a pin.

## When the check runs

The check runs for a run whose confirmed roles include `consumer`. It runs after the roles gate (step 3 of [SKILL.md](../../SKILL.md#steps)) and before the [tool choice](tool-choice.md#stored-choices), so no file exists to write yet. A run that is a provider only does not run it.

When both inputs are present, the run goes on to the tool choice and the [consumer tests](consumer-tests.md). When one or both are missing, the run stops here.

## Consumer-spec stop

The stop is not a test status. No test exists yet, so the stop adds no status, no row to the status table, and no input to the [result](../report-and-rerun.md#result) rollup. Do not run `contract_report.py result` for it.

1. Write no file. No test, no report body, no preference file, no scratch directory, and no installed tool. Append no audit entry, because the stop approves nothing. The roles gate before it can already have appended its own entry to the always-allowed audit log of the [write boundary](../report-and-rerun.md#write-boundary). That entry stays, and it is the only change that the tree can show.
2. Print the line `[consumer spec] <missing> of 2 inputs missing`.
3. Print one group for each missing input, the provider spec first and the spec version second. A group is one line that names the input and its state, then one indented line `Fix: <hint>`.
4. Print `The skill wrote no test. Inputs missing: <missing>.`, then the rerun command.
5. Print `contract-testing-result: blocked` as the last line. The [stop table](../../SKILL.md#stop-conditions) gives that result to a run that wrote no file.

| Input | State line | Fix hint |
| --- | --- | --- |
| Provider spec | `provider spec: missing` | `give the path or URL of the provider's published OpenAPI file with --provider-spec.` |
| Spec version, absent or empty | `spec version: missing` | `give a pinned version of that spec, as a tag, a commit id, or a semantic version, with --spec-version.` |
| Spec version, a floating name | `spec version: not pinned (<value>)` | `give a pinned version of that spec, as a tag, a commit id, or a semantic version, with --spec-version. latest, main, master, and head are not pinned.` |

`<value>` is the floating name as the person wrote it.

The rerun command is `Next: /contract-testing "<target>" --component "<component>" --provider-spec "<provider spec>" --spec-version "<version>"`. For each input that was given and is valid, write its value. For each input that is missing, write the placeholder `<path or URL>` or `<version>`. A floating name is replaced by the placeholder, because it is not a pin.

The [failure shape](../profiles/rest.md#failure-shape) of the profile applies: the state line says what failed, the spec input is the place, and the hint is the next step.

```text
[consumer spec] 2 of 2 inputs missing
provider spec: missing
  Fix: give the path or URL of the provider's published OpenAPI file with --provider-spec.
spec version: not pinned (latest)
  Fix: give a pinned version of that spec, as a tag, a commit id, or a semantic version, with --spec-version. latest, main, master, and head are not pinned.
The skill wrote no test. Inputs missing: 2.
Next: /contract-testing "<target>" --component "<component>" --provider-spec "<path or URL>" --spec-version "<version>"
contract-testing-result: blocked
```

One input missing prints one group and keeps the other value in the rerun command.

```text
[consumer spec] 1 of 2 inputs missing
spec version: missing
  Fix: give a pinned version of that spec, as a tag, a commit id, or a semantic version, with --spec-version.
The skill wrote no test. Inputs missing: 1.
Next: /contract-testing "<target>" --component "<component>" --provider-spec "specs/orders.yaml" --spec-version "<version>"
contract-testing-result: blocked
```

## Limits

- The check does not open the file, fetch the URL, or check that the version exists. A path that does not exist, or a version that the provider never published, passes the check and fails when the run reads the spec.
- The check does not tell a branch name from a tag. Only the four floating names are refused.
- The run never takes the latest commit, the default branch, or a spec from another location in place of a missing input.
