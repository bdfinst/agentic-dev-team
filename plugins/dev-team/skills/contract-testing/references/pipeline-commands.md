# Pipeline commands

SKILL.md step 7 prints the commands here as the last report section. The skill prints them and never edits a pipeline file. A person copies each command into the pipeline. The [write boundary](report-and-rerun.md#write-boundary) enforces this: a changed pipeline file is a hard error.

Print two commands:

- The pre-merge command runs the generated contract tests against the local system under test (SUT) or the local mock. A pre-merge test can exercise any operation, including a write operation.
- The scheduled verification command runs the pinned contract against a real environment that you do not control. It needs no cooperation from the provider team. It runs on a schedule, for example nightly, and not on each merge.

`--include-writes` governs only the scheduled command, because only that command can change data in a real, possibly shared, environment.

## Pre-merge command

Print `cd "<target>"` and then the row for the stack. Fill each placeholder from the files that this run generated. Quote each placeholder.

| Stack | Command |
| --- | --- |
| spring-boot | Maven: `mvn -B test -Dtest="<generated test classes>"`. Gradle: `gradle test --tests "<generated test class>"` once for each class. Use the build tool that the target holds. |
| node | `npm test -- "<generated test files>"` |
| go | `go test "<package of the generated tests>" -run "<generated test names>"` |
| dotnet | `dotnet test --filter "FullyQualifiedName~<generated test class>"` |
| cli | `microcks test '<service>:<version>' "<SUT URL>" <runner> --microcksURL="<local Microcks URL>/api/" --waitFor 30sec`, after the pinned `uber` image runs and has the artifact. The [server run](provider-tests.md#run-path) says how. |

## Scheduled verification command

The command imports the pinned contract into a running Microcks. It runs the runner for the artifact against a real endpoint. It takes every host and credential from the environment variables below. Name each variable here and nowhere else.

| Variable | Holds |
| --- | --- |
| `CONTRACT_TARGET_URL` | The base URL of the environment to verify. Use a test or staging environment. The skill cannot check that it is not production. |
| `MICROCKS_URL` | The API URL of the running Microcks, ending in `/api/`. |
| `MICROCKS_CLIENT_ID` | The Keycloak service-account client id for that Microcks. |
| `MICROCKS_CLIENT_SECRET` | The matching client secret. Keep it in the secret store of the pipeline. |

Print this template. Replace the five placeholders and nothing else: `<artifact path>`, `<service>:<version>`, `<runner>`, `<filteredOperations>`, and `<expected>`. Print no host, no client id, and no secret in a placeholder.

```scheduled-command
set -euo pipefail
: "${CONTRACT_TARGET_URL:?set CONTRACT_TARGET_URL}"
: "${MICROCKS_URL:?set MICROCKS_URL}"
: "${MICROCKS_CLIENT_ID:?set MICROCKS_CLIENT_ID}"
: "${MICROCKS_CLIENT_SECRET:?set MICROCKS_CLIENT_SECRET}"
output="$(mktemp "${TMPDIR:-/tmp}/contract-verify-XXXXXX")"
trap 'rm -f "$output"' EXIT
microcks import "<artifact path>" --microcksURL "$MICROCKS_URL" \
  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET"
microcks test '<service>:<version>' "$CONTRACT_TARGET_URL" <runner> \
  --microcksURL "$MICROCKS_URL" --waitFor 30sec \
  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET" \
  --filteredOperations <filteredOperations> | tee "$output"
for operation in <expected>; do
  grep -qF "[PASS] $operation" "$output" || { echo "operation not tested: $operation" >&2; exit 1; }
done
```

1. The four guard lines come first. When an endpoint or credential variable is unset, the command exits non-zero before it contacts any host.
2. `<artifact path>` is the approved contract artifact in the target. `<service>:<version>` is the name and version that the generated tests use. `<runner>` is the Runner for the artifact in [contract-artifacts](contract-artifacts.md#api-types).
3. The final loop applies the [vacuous-filter rule](provider-tests.md#exit-code-and-output): a filter that matches no operation exits 0 with no operation lines. The loop exits non-zero for each expected operation that has no `[PASS]` line.

## Operations

Run the script on the operations of the contract artifact, named `VERB /path`. Pass `--include-writes` as the user gave it, and name each include as `VERB /path`. Run it as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/pipeline_commands.py" operations [--include-writes '<op,...>'] <operation>...`. It prints one JSON object. Use its `filteredOperations` for `<filteredOperations>` and its `expected` for `<expected>`.

| Method | Class | In the scheduled command |
| --- | --- | --- |
| GET, HEAD | read | Always. |
| POST, PUT, PATCH, DELETE | write | Only when `--include-writes` names the operation. |

- Print each operation that the script leaves out in the Pipeline commands section, with its reason. The reason `write operation excluded` marks a write operation that `--include-writes` does not name. This reason shows here and never in the [Coverage](report-and-rerun.md#coverage) section, because a write operation with a generated test is covered by its pre-merge test.
- A name in `unknown` is not a write operation of the artifact. Report each one, and leave it out of the command.
- When `scheduled` is `false`, print the pre-merge command, print no scheduled command, and print the `reason` line. An artifact with only write operations and no `--include-writes` gives this case.
