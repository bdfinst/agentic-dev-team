# Contract artifacts, drafts, and other contract tools

SKILL.md step 2 (other-tool check) and step 4 (artifact approval) follow the rules here.

## API types

| API | Contract artifact | Runner |
| --- | --- | --- |
| REST | OpenAPI or Swagger | `OPEN_API_SCHEMA` |
| Events | AsyncAPI, one operation per test | `ASYNC_API_SCHEMA` |
| gRPC | `.proto` plus examples | `GRPC_PROTOBUF` |
| GraphQL | `.graphql` plus examples | `GRAPHQL_SCHEMA` |
| SOAP | SoapUI project or WSDL | `SOAP_UI` for a SoapUI project that carries assertions; `SOAP_HTTP` for a WSDL, or for a SoapUI project with no assertions |

## Existing contract artifact

1. Reuse an existing contract artifact unchanged. Never edit it, and never add examples to it. The one exception is an approved [spec patch](#spec-patch).
2. Parse-check the contract artifact before any other work.
3. If it does not parse, follow the `unparseable-artifact` condition in [SKILL.md](../SKILL.md#stop-conditions).

## Drafts

A draft starts `unapproved` and becomes approved only when a human approves it.

1. With no contract artifact, draft one from the code. Mark it `unapproved`.
2. Write no test until the user approves the draft.
3. If the user declines the draft, follow the `draft-declined` condition in [SKILL.md](../SKILL.md#stop-conditions).
4. When the run is unattended or `--yes`, follow the `drafts-unapproved` condition in [SKILL.md](../SKILL.md#stop-conditions).

## Spec patch

A spec that fails lint gets a [spec patch](spec-patch.md), a new file next to the spec. The approval rule of [drafts](#drafts) applies to the patch.

1. Apply the patch only after the user answers `apply`. Any other answer declines it, and the spec stays unchanged.
2. Never apply it when the run is unattended or `--yes`. Write the patch file, leave the spec byte-identical, and stop at the lint-failure stop. The [write boundary](report-and-rerun.md#write-boundary) says which paths the tree check allows.

## Examples

Draft missing examples as a separate examples artifact. The same approval rule applies.

`microcks test --dry-run` loads one `--artifact` only. A dry-run therefore cannot use a separate examples artifact. A Microcks server accepts one, and its operation keys read `VERB /path`. Put examples inline only in a contract artifact that the skill drafted itself.

No stack is limited to the dry-run, so an existing contract artifact whose examples are in a separate artifact takes the server run, which loads that examples artifact ([run path](provider-tests.md#run-path)). Report an operation as uncovered with the reason "no examples" only when no examples exist anywhere and none were drafted or approved.

## Redaction

Drafts and reports must not leak secrets.

| Where | Rule |
| --- | --- |
| Drafted examples | Use synthetic placeholder values, such as `example-id-1` or `user@example.com`. |
| Values from the project | Never copy a value from config, `.env` files, secrets, or fixtures when it looks like a credential: a key, token, password, connection string, or auth header. |
| Setup-error cause lines | Replace each auth header, credential, and token with `<redacted>`. |
| Reports | Replace each auth header, credential, and token with `<redacted>`. |

## AI Copilot

Microcks AI Copilot is off by default. The Microcks property `ai-copilot.enabled` turns it on, and the `ai-copilot.openai.*` properties configure it. This skill never sets any `ai-copilot` property. It never writes one into a generated file, a printed command, or a container environment. It drafts examples by hand.

## Other contract tools

| Tool | Detect signal |
| --- | --- |
| Pact | Dependency `au.com.dius.pact`, `@pact-foundation/pact`, `pact-python`, `PactNet`, or `github.com/pact-foundation/pact-go`; files matching `pacts/*.json` or `*.pact.json` |
| Spring Cloud Contract | Dependency `spring-cloud-starter-contract-verifier`; plugin `spring-cloud-contract-maven-plugin` or `org.springframework.cloud.contract`; a `contracts/` directory under `src/test/resources/` |
| Specmatic | File `specmatic.json`, `specmatic.yaml`, or `specmatic.yml`; dependency `io.specmatic` or `specmatic` |

- Interactive: name the tool and ask before you add Microcks. If the user declines, follow the `other-tool-declined` condition in [SKILL.md](../SKILL.md#stop-conditions).
- Unattended or `--yes`: add nothing. Follow the `other-tool-unattended` condition in [SKILL.md](../SKILL.md#stop-conditions).
