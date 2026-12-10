# REST contract tools spike

Purpose: record that each tool suggested for a REST test type runs, at a pinned version, on a clean spec and on a planted defect. Slice 4 quotes these rows in `tool-stacks.md`. Each row below was run, not read from documentation.

This report covers the Node stack. The Java, C#, and command-line rows are added by later steps of the same slice.

A row is `checked` when the tool ran at its pin, passed on the clean input, and failed on the planted defect. Any other outcome is `not checked`: the row keeps the failing output and names an alternative.

Run on 2026-12-10, macOS arm64, Node 26.14.0, Python 3.15.3, Go 1.27.5 (builds oasdiff only).

## Pins

| Tool | Pin | Installed with |
| --- | --- | --- |
| spectral | 6.17.1 | `npm install --save-exact @stoplight/spectral-cli@6.17.1` |
| redocly | 2.89.0 | `npm install --save-exact @redocly/cli@2.89.0` |
| oasdiff | 1.42.0 | `go install github.com/oasdiff/oasdiff@v1.42.0` |
| dredd | 14.1.0 | `npm install --save-exact dredd@14.1.0` |
| schemathesis | 4.35.3 | `uv pip install schemathesis==4.35.3` |
| prism | 5.16.0 | `npm install --save-exact @stoplight/prism-cli@5.16.0` |

## Fixtures

All files are in `docs/spikes/rest-contract-tools-spike/`.

| File | Role |
| --- | --- |
| `openapi.yaml` | Clean spec. Closed responses, open request, explicit `required`, 4xx responses, examples, and an extra-field request example |
| `openapi-additive.yaml` | Clean spec plus an optional `note` on `Order`. Clean input for the diff row, and the provider-newer-than-client case for the tolerance row |
| `openapi-defect.yaml` | Planted defects: open response schema, no error response on `getOrder`, `Order.sku` removed, `NewOrder.currency` newly required |
| `stub_provider.py` | Stdlib stub provider with modes `conforming`, `extra-field` (undocumented response field), and `server-error` (500 on a non-integer `quantity`) |
| `spectral-ruleset.yaml`, `redocly.yaml`, `oasdiff-severity-levels.txt`, `dredd-hooks.cjs` | Tool configuration used by the commands below |
| `tolerant_client.mjs` | Minimal consumer. Ignores unknown response fields; with `--strict` it rejects them |

## Setup

Install the tools from the Pins table into a scratch directory, then run every command from `docs/spikes/rest-contract-tools-spike/` with the tool binaries on `PATH`. Start the stub and the Prism mocks before the rows that need them, and stop them afterward.

```bash
python3 stub_provider.py 18080 conforming          # or extra-field, server-error
prism mock openapi.yaml -p 14010 -h 127.0.0.1      # rows that use port 14010
prism mock openapi-additive.yaml -p 14011 -h 127.0.0.1
```

## Results

Rows with a stub provider ran the clean input against the `conforming` stub and the defect input against the stub mode named in the Defect result column. The seeded fuzz row ran twice per input with the same seed; both runs gave the same counts and verdict.

| Row id | Test type | Stack | Tool | Command | Version | Output excerpt | Clean result | Defect result | State |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| node-lint-spectral | spec lint | node | spectral | `spectral lint -r spectral-ruleset.yaml --fail-severity=error openapi.yaml` | 6.17.1 | Clean: `No results with a severity of 'error' found!`. Defect (`openapi-defect.yaml`): `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)` and `response-schema-closed #/components/schemas/Order: response schema is open; set additionalProperties: false` | pass (exit 0) | fail (exit 1; open response schema, no error response, two examples missing `currency`) | checked |
| node-lint-redocly | spec lint | node | redocly | `redocly lint --config redocly.yaml openapi.yaml` | 2.89.0 | Clean: `Woohoo! Your API description is valid.`. Defect (`openapi-defect.yaml`): `Operation must have at least one 4XX response.` and `❌ Validation failed with 3 errors.` | pass (exit 0) | fail (exit 1; no error response and two examples missing `currency`; the open response schema is not reported without a plugin rule) | checked |
| node-diff-oasdiff | provider diff | node | oasdiff | `oasdiff breaking openapi.yaml openapi-additive.yaml --severity-levels oasdiff-severity-levels.txt --fail-on ERR` | 1.42.0 | Clean: `No breaking changes to report, but the specs are different.`. Defect (`openapi-defect.yaml`): `4 changes: 4 error, 0 warning, 0 info` with `[new-required-request-property]`, `[response-required-property-removed]` twice, and `[response-non-success-status-removed] ... removed the non-success response with the status 404` | pass (exit 0; additive change) | fail (exit 1; removed field, removed status code, added required field) | checked |
| node-conformance-dredd | provider conformance | node | dredd | `dredd openapi.yaml http://127.0.0.1:18080 --hookfiles ./dredd-hooks.cjs` | 14.1.0 | Without hooks: `fail: GET (404) /orders/o-1`, `fail: POST (400) /orders`, `complete: 2 passing, 2 failing`, and `'Schema Object' contains invalid key 'additionalProperties'`. With hooks that skip 4xx: `complete: 2 passing, 0 failing, 0 errors, 2 skipped, 4 total` on both stubs. Alternative: schemathesis | pass (exit 0 with hooks; exit 1 without) | not detected (exit 0 against the `extra-field` stub; the closed-schema keyword is ignored) | not checked |
| node-conformance-schemathesis | provider conformance | node | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases examples --checks all` | 4.35.3 | Clean: `4 generated, 4 passed` and `No issues found`. Defect: `ST108 Response violates schema: 2` and `2 generated, 2 found 2 unique failures` | pass (exit 0; the extra-field request example is accepted) | fail (exit 1 against the `extra-field` stub) | checked |
| node-fuzz-schemathesis | provider fuzzing | node | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases fuzzing --checks all --seed 42 --generation-database none --max-examples 50` | 4.35.3 | Clean, both runs: `63 generated, 63 passed` and `Seed: 42`. Defect, both runs: `ST101 Server error: 1`, `ST103 Undocumented status code: 1`, and `81 generated, 1 found 2 unique failures` | pass (exit 0; same counts on two runs) | fail (exit 1 against the `server-error` stub; same verdict on two runs) | checked |
| node-consumer-request-prism | consumer request validation | node | prism | `curl -s -w ' [http %{http_code}]' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget","quantity":2}' http://127.0.0.1:14010/orders` | 5.16.0 | Valid request: `{"id":"o-1","sku":"widget","quantity":2} [http 201]`. Extra field: `[http 201]`. Missing `quantity`: `{"code":"invalid_request","message":"quantity must be an integer from 1 to 1000."} [http 400]`. Undefined operation: `NO_METHOD_MATCHED_ERROR` `[http 405]` | pass (HTTP 201; an extra request field is also accepted) | fail (HTTP 400 for a missing required field, HTTP 405 for an undefined operation) | checked |
| node-consumer-tolerance-prism | consumer tolerance | node | prism | `node tolerant_client.mjs http://127.0.0.1:14011/orders/o-1 --prefer=example=with-note` | 5.16.0 | Prism serves `{"id":"o-1","sku":"widget","quantity":2,"note":"gift"}` for `Prefer: example=with-note`. Tolerant client: `ok: order o-1 x2 (widget)`. Strict client (`--strict`): `strict client rejects unknown field(s): note` | pass (exit 0; tolerant client accepts the extra field) | fail (exit 1; strict client rejects the extra field) | checked |

## Findings for Slice 4

- Dredd cannot prove conformance. Its OpenAPI 3 parser ignores `additionalProperties`, `minimum`, `maximum`, and `minLength`, and it creates one transaction per documented status without a way to build the request for a 4xx. Use Schemathesis for conformance.
- oasdiff reports a removed non-success status as `info`, which `--fail-on` cannot select. The `oasdiff-severity-levels.txt` file raises `response-non-success-status-removed` to `err`.
- Redocly's `no-invalid-media-type-examples` rejects the extra-field request example, because it treats an open schema as closed. Set `allowAdditionalProperties: true`. Redocly has no built-in rule for an open response schema.
- Schemathesis `--generation-deterministic` ignores `--seed` and prints `Seed: not used in the deterministic mode`. Pass `--seed` and `--generation-database none` for a seeded run.
- Prism answers an invalid request with the spec's documented 400 example, not a 422.
- `oasdiff` and `schemathesis` are not npm packages. A Node component runs them as separate command-line tools.
