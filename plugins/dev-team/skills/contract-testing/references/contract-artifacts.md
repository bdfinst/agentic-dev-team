# Contract artifacts, drafts, and other contract tools

SKILL.md step 2 (other-tool check) and step 4 (artifact approval) follow the rules here.

## API types

| API | Contract artifact | Runner |
| --- | --- | --- |
| REST | OpenAPI or Swagger | `OPEN_API_SCHEMA` |
| Events | AsyncAPI, one operation per test | `ASYNC_API_SCHEMA` |
| gRPC | `.proto` plus examples | `GRPC_PROTOBUF` |
| GraphQL | `.graphql` plus examples | `GRAPHQL_SCHEMA` |
| SOAP | SoapUI project | `SOAP_HTTP` or `SOAP_UI` |

## Existing artifact

1. Reuse an existing contract artifact unchanged. Never edit it, and never add examples to it.
2. Parse-check the artifact before any other work.
3. If it does not parse, stop. Write no test. Report the file and the parse error.

## Drafts

1. With no contract artifact, draft one from the code. Mark it `unverified`.
2. Write no test until the user approves the draft.
3. If the user declines the draft, write no test. Report the artifact as not approved.
4. Under `--unattended` or `--approved`, write the drafts and no test. The result is `draft-only`. List the draft paths. The next command is `/contract-testing <component>`.

## Examples

Draft missing examples as a separate examples artifact. The same approval rule applies.

`microcks test --dry-run` loads one `--artifact` only. A dry-run therefore cannot use a separate examples artifact. A server accepts one, and its operation keys read `VERB /path`. Put examples inline only in a main artifact that the skill drafted itself. Source: rows 3, 4, and 5 of `docs/spikes/microcks-runtime-spike.md`.

## AI Copilot

Microcks AI Copilot is off by default. The Microcks property `ai-copilot.enabled` turns it on, and the `ai-copilot.openai.*` properties configure it. This skill never sets any `ai-copilot` property. It never writes one into a generated file, a printed command, or a container environment. It drafts examples by hand.

## Other contract tools

| Tool | Detect signal |
| --- | --- |
| Pact | Dependency `au.com.dius.pact`, `@pact-foundation/pact`, `pact-python`, `PactNet`, or `github.com/pact-foundation/pact-go`; files matching `pacts/*.json` |
| Spring Cloud Contract | Dependency `spring-cloud-starter-contract-verifier`; plugin `spring-cloud-contract-maven-plugin` or `org.springframework.cloud.contract`; a `contracts/` directory under `src/test/resources/` |
| Specmatic | File `specmatic.json`, `specmatic.yaml`, or `specmatic.yml`; dependency `io.specmatic` or `specmatic` |

- Interactive: name the tool and ask before you add Microcks.
- `--unattended` or `--approved`: add nothing. The result is `blocked`.
