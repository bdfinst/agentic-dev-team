# Tool stacks

The tool to suggest for each REST test type, by stack. The test types are the rows of the [REST profile](profiles/rest.md#test-types). Each stack has its own section, so read only the section for the detected stack.

## How to read a section

- A section is keyed on a stack key. `spring-boot`, `node`, and `dotnet` are keys from [tool-detection](tool-detection.md#stack-detection). `cli` is the language-neutral stack: command-line tools that run from Docker images, so the component needs no language runtime. A stack with no section here, such as `go`, uses the `cli` section.
- Each row is one tool for one test type. A `suggested` row is the tool to print. An `alternative` row is a tool the user can pick instead. Each test type that a section lists has exactly one `suggested` row. The live provider check has no row: its command is in [pipeline-commands](rest/pipeline-commands.md#live-provider-check).
- Print the install command for each missing tool. Never run it.
- Marks: `verified` means the tool ran at its pin, passed the clean input, and failed the planted defect. `unverified` means it did not, and the row names the tool to use instead.
- The Evidence column quotes the recorded output of the run in code spans. An `unverified` row quotes the output that failed.

## spring-boot

| Test type | Tool | Role | Pin | Install | Mark | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Spec lint | spectral | suggested | 6.17.1 | `npm install --save-exact @stoplight/spectral-cli@6.17.1` | verified | Clean: `No results with a severity of 'error' found!`. Defect: `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)`. |
| Breaking-change diff | oasdiff | suggested | 1.42.0 | `docker pull tufin/oasdiff:v1.42.0` | verified | Clean: `No breaking changes to report, but the specs are different.`. Defect: `4 changes: 4 error, 0 warning, 0 info`. |
| Provider conformance | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `4 generated, 4 passed`. Defect: `ST108 Response violates schema: 2`. |
| Provider fuzzing | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `114 generated, 114 passed`. Defect: `85 generated, 1 found 2 unique failures`. |
| Consumer request validation | openapi-request-validator | suggested | 3.0.0 | Add the Maven dependency `com.atlassian.oai:openapi-request-validator-core:3.0.0` | verified | Valid: `valid: POST /orders`. Defect: `invalid: validation.request.body.schema.required: required property 'quantity' not found`. |
| Consumer tolerance | wiremock | suggested | 3.13.2 | `curl -O https://repo1.maven.org/maven2/org/wiremock/wiremock-standalone/3.13.2/wiremock-standalone-3.13.2.jar` | verified | Tolerant client: `ok: order o-1 x2 (widget)`. Strict client: `strict client rejects unknown field(s): note`. |

## node

| Test type | Tool | Role | Pin | Install | Mark | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Spec lint | spectral | suggested | 6.17.1 | `npm install --save-exact @stoplight/spectral-cli@6.17.1` | verified | Clean: `No results with a severity of 'error' found!`. Defect: `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)`. |
| Spec lint | redocly | alternative | 2.89.0 | `npm install --save-exact @redocly/cli@2.89.0` | verified | Clean: `Woohoo! Your API description is valid.`. Defect: `Operation must have at least one 4XX response.`. |
| Breaking-change diff | oasdiff | suggested | 1.42.0 | `go install github.com/oasdiff/oasdiff@v1.42.0` | verified | Clean: `No breaking changes to report, but the specs are different.`. Defect: `4 changes: 4 error, 0 warning, 0 info`. |
| Provider conformance | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `4 generated, 4 passed`. Defect: `ST108 Response violates schema: 2`. |
| Provider conformance | dredd | alternative | 14.1.0 | `npm install --save-exact dredd@14.1.0` | unverified | Fails on the documented 4xx responses without hooks: `complete: 2 passing, 2 failing`. Ignores a closed response schema: `'Schema Object' contains invalid key 'additionalProperties'`. Exit 0 against the `extra-field` stub, so it does not detect the defect. Use schemathesis. |
| Provider fuzzing | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `114 generated, 114 passed`. Defect: `85 generated, 1 found 2 unique failures`. |
| Consumer request validation | prism | suggested | 5.16.0 | `npm install --save-exact @stoplight/prism-cli@5.16.0` | verified | Valid: `[http 201]`. Defect: `NO_METHOD_MATCHED_ERROR`. |
| Consumer tolerance | prism | suggested | 5.16.0 | `npm install --save-exact @stoplight/prism-cli@5.16.0` | verified | Tolerant client: `ok: order o-1 x2 (widget)`. Strict client: `strict client rejects unknown field(s): note`. |

## dotnet

| Test type | Tool | Role | Pin | Install | Mark | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Spec lint | spectral | suggested | 6.17.1 | `npm install --save-exact @stoplight/spectral-cli@6.17.1` | verified | Clean: `No results with a severity of 'error' found!`. Defect: `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)`. |
| Breaking-change diff | oasdiff | suggested | 1.42.0 | `docker pull tufin/oasdiff:v1.42.0` | verified | Clean: `No breaking changes to report, but the specs are different.`. Defect: `4 changes: 4 error, 0 warning, 0 info`. |
| Breaking-change diff | Criteo.OpenApi.Comparator.Cli | alternative | 0.8.3 | `dotnet tool install Criteo.OpenApi.Comparator.Cli --version 0.8.3` | unverified | Always exits 0, so it cannot gate a build. Reports an additive response property as an error: `AddedPropertyInResponse`, `type = Error`. Use oasdiff. |
| Provider conformance | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `4 generated, 4 passed`. Defect: `ST108 Response violates schema: 2`. |
| Provider fuzzing | schemathesis | suggested | 4.35.3 | `uv pip install schemathesis==4.35.3` | verified | Clean: `114 generated, 114 passed`. Defect: `85 generated, 1 found 2 unique failures`. |
| Consumer request validation | Microsoft.OpenApi | suggested | 3.11.1 | Add `#:package Microsoft.OpenApi@3.11.1`, `#:package Microsoft.OpenApi.YamlReader@3.11.1`, and `#:package JsonSchema.Net@9.7.1` to the validator program | verified | Valid: `valid: POST /orders`. Defect: `invalid: required: Required properties ["quantity"] are not present`. |
| Consumer tolerance | prism | suggested | 5.16.0 | `npm install --save-exact @stoplight/prism-cli@5.16.0` | verified | Tolerant client: `ok: order o-1 x2 (widget)`. Strict client: `The JSON property 'note' could not be mapped to any .NET member contained in type 'Order'.`. |

## cli

| Test type | Tool | Role | Pin | Install | Mark | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Spec lint | spectral | suggested | 6.17.1 | `docker pull stoplight/spectral:6.17.1` | verified | Clean: `No results with a severity of 'error' found!`. Defect: `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)`. |
| Spec lint | redocly | alternative | 2.89.0 | `docker pull redocly/cli:2.89.0` | verified | Clean: `Woohoo! Your API description is valid.`. Defect: `Operation must have at least one 4XX response.`. |
| Breaking-change diff | oasdiff | suggested | 1.42.0 | `docker pull tufin/oasdiff:v1.42.0` | verified | Clean: `No breaking changes to report, but the specs are different.`. Defect: `4 changes: 4 error, 0 warning, 0 info`. |
| Provider conformance | schemathesis | suggested | 4.35.3 | `docker pull schemathesis/schemathesis:4.35.3` | verified | Clean: `4 generated, 4 passed`. Defect: `ST108 Response violates schema: 2`. |
| Provider fuzzing | schemathesis | suggested | 4.35.3 | `docker pull schemathesis/schemathesis:4.35.3` | verified | Clean: `114 generated, 114 passed`. Defect: `85 generated, 1 found 2 unique failures`. |
| Consumer request validation | prism-docker | suggested | 5.15.10 | `docker pull stoplight/prism:5.15.10` | verified | Valid: `[http 201]`. Defect: `NO_METHOD_MATCHED_ERROR`. |
| Consumer tolerance | prism-docker | suggested | 5.15.10 | `docker pull stoplight/prism:5.15.10` | verified | Mock serves `{"id":"o-1","sku":"widget","quantity":2,"note":"gift"}`. Strict reader: `strict reader rejects unknown field(s): note`. |
