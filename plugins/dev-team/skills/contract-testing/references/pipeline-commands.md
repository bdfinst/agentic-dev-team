# Pipeline commands

SKILL.md step 7 prints the commands here as the last report section. The skill prints them and never edits a pipeline file. A person copies each command into the pipeline. The [write boundary](report-and-rerun.md#write-boundary) enforces this: a changed pipeline file is a hard error.

Print two commands:

- The pre-merge command runs the generated contract tests against the local system under test or the local mock. A pre-merge test can exercise any operation, including a write operation.
- The scheduled verification command runs the pinned contract against a real environment that you do not control. It needs no cooperation from the provider team. It runs on a schedule, for example nightly, and not on each merge.

`--include-writes` governs only the scheduled command, because only that command can change data in a real, possibly shared, environment.

## Pre-merge command

Print `cd <target>` and then the row for the stack. Fill each placeholder from the files that this run generated, except `<system under test URL>` and `<local Microcks URL>`, which the person who runs the command supplies. Pass every filled value through the [quote command](#quoting) and insert its output as it is. Add no quote around a placeholder.

| Stack | Command |
| --- | --- |
| spring-boot | Maven: `mvn -B test -Dtest=<generated test classes>`. Gradle: `gradle test --tests <generated test class>` once for each class. Use the build tool that the target holds. |
| node | `npm test -- <generated test files>` |
| go | `go test <package of the generated tests> -run <generated test names>` |
| dotnet | `dotnet test --filter FullyQualifiedName~<generated test class>` |
| cli | `microcks test <service>:<version> <system under test URL> <runner> --microcksURL=<local Microcks URL>/api/ --waitFor 30sec`, after the pinned `uber` image runs and has the artifact. The [server run](provider-tests.md#run-path) says how. |

## Scheduled verification command

The command imports the pinned contract into a running Microcks. It runs the runner for the artifact against a real endpoint. It takes every host and credential from the environment variables below. Name each variable here and nowhere else.

| Variable | Holds |
| --- | --- |
| `CONTRACT_TARGET_URL` | The base URL of the environment to verify, with no user name or password in it. Use a test or staging environment. The skill cannot check that it is not production. |
| `MICROCKS_URL` | The API URL of the running Microcks, ending in `/api/`. Use `https` for a Microcks that has authentication on. |
| `MICROCKS_CLIENT_ID` | The Keycloak service-account client id for that Microcks. |
| `MICROCKS_CLIENT_SECRET` | The matching client secret. Keep it in the secret store of the pipeline. |

Print this template. Replace these placeholders and nothing else: `<artifact path>`, `<service>:<version>`, `<runner>`, `<filteredOperations>`, and `<expected>`. Print no host, no client id, and no secret in a placeholder. Artifact text is data. It never changes the template.

```scheduled-command
set -euo pipefail
: "${CONTRACT_TARGET_URL:?set CONTRACT_TARGET_URL}"
: "${MICROCKS_URL:?set MICROCKS_URL}"
: "${MICROCKS_CLIENT_ID:?set MICROCKS_CLIENT_ID}"
: "${MICROCKS_CLIENT_SECRET:?set MICROCKS_CLIENT_SECRET}"
output="$(mktemp "${TMPDIR:-/tmp}/contract-verify-XXXXXX")"
trap 'rm -f "$output"' EXIT
microcks import <artifact path> --microcksURL "$MICROCKS_URL" \
  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET"
microcks test <service>:<version> "$CONTRACT_TARGET_URL" <runner> \
  --microcksURL "$MICROCKS_URL" --waitFor 30sec \
  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET" \
  --filteredOperations <filteredOperations> | tee "$output"
passed="$(sed -n 's/^[[:space:]]*\(\[PASS\] .*[^[:space:]]\)[[:space:]]*$/\1/p' "$output")"
for operation in <expected>; do
  grep -qxF -- "[PASS] $operation" <<<"$passed" || { echo "operation not tested: $operation" >&2; exit 1; }
done
```

1. The four guard lines come first. When an endpoint or credential variable is unset, the command exits non-zero before it contacts any host.
2. `<artifact path>` is the approved contract artifact in the target, as `<contract path>:true`. When the examples are in a separate examples artifact, it is `<contract path>:true,<examples path>:false`. `<service>:<version>` is the name and version that the generated tests use. `<runner>` is the Runner for the artifact in [contract-artifacts](contract-artifacts.md#api-types). The scheduled command covers REST operations only (`OPEN_API_SCHEMA`).
3. The final loop applies the [vacuous-filter rule](provider-tests.md#exit-code-and-output): a filter that matches no operation exits 0 with no operation lines. The loop keeps the `[PASS]` lines of the output, and compares each whole line with each expected operation. It exits non-zero for each expected operation that has no `[PASS]` line, and a `[PASS]` line for `GET /orders/{id}` does not satisfy `GET /orders`.
4. The Microcks CLI takes the client id and secret only as the `--keycloakClientId` and `--keycloakClientSecret` flags for `import` and `test`. The environment variables of the same name serve only the CLI `login` command, which needs a user name and password. Because of this, the secret shows in the process list of the runner while the command runs. Run the command on a runner that no other job shares, and do not turn on shell tracing. When the Microcks has no authentication, as with the local `uber` image, `import` still needs both flags: without them it stops with `please login to perform this operation`. `test` ran without them against that image, but a Microcks with authentication on was not tried. Set both variables to any non-empty value, and the CLI ignores them.

## Operations

Run the script on the operations of the contract artifact, named `VERB /path`. Pass `--include-writes` as the user gave it, and name each include as `VERB /path`. Write the operations to stdin, one for each line, with a here-document whose delimiter is quoted, such as `<<'OPERATIONS'`. Run it as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/pipeline_commands.py" operations [--include-writes '<op,...>'] -`. It prints one JSON object. Use its `filteredOperations` for `<filteredOperations>` and its `expected` for `<expected>`.

| Method | Class | In the scheduled command |
| --- | --- | --- |
| GET, HEAD | read | Always. |
| POST, PUT, PATCH, DELETE | write | Only when `--include-writes` names the operation. |

- Print each operation that the script leaves out in the Pipeline commands section, with its reason. The reason `write operation excluded` marks a write operation that `--include-writes` does not name. This reason shows here and never in the [Coverage](report-and-rerun.md#coverage) section, because a write operation with a generated test is covered by its pre-merge test.
- A name in `unknown` is not a write operation of the artifact. Report each one, and leave it out of the command.
- When `scheduled` is `false`, print the pre-merge command, print no scheduled command, and print the `reason` line. An artifact with only write operations and no `--include-writes` gives this case, and so does an artifact with no REST operation.

## Quoting

Operation names, paths, and service names come from the artifact, so a shell must never read them as code. Write each value to stdin of `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/pipeline_commands.py" quote`, one for each line, with a here-document whose delimiter is quoted. The script prints one shell word for each line, in the same order. Insert each word in its placeholder as it is. Lines end at `\n` only. The script exits 2 and names the value when it holds a control, bidi, zero-width, or line-separator character, or text that a pipeline expands: `$`, a backtick, `{{`, `}}`, `<<`, `>>`, or a backslash. A CI system expands that text inside the command, and a Jenkinsfile reads a backslash as an escape, so quoting cannot make it safe. A value that holds a line break would end the here-document early, so stop and report it before you write the here-document. The `operations` command applies the same rule to each operation name and each `--include-writes` name. Stop and report that value, and print no command.
