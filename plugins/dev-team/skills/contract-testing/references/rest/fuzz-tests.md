# REST provider fuzzing

The rules of the provider fuzzing test type of the [REST profile](../profiles/rest.md#test-types). The run reads the OpenAPI file, sends requests to a running provider, and fails when an answer breaks a check. It covers requirements P-7, P-8, and P-9.

The checklist items are in the [contract test checklist](../../../../knowledge/contract-test-checklist.md).

Four placeholders stand for the inputs of every command:

- `<spec>` is the path of the spec file under test.
- `<base-url>` is the base URL of the running provider, such as its non-production endpoint.
- `<seed>` is the seed of the run. The [seed](#seed) section says what the run does with it.
- `<credential-header>` is a header that carries a valid credential, as `Name: value`. A spec with a [secured operation](#credentials) needs it, so that the requests of the other checks pass the credential check of the provider. A spec with no secured operation has no such header.

## Checks

Each check is named for what it asserts. A check reports one finding for each request that breaks it. The run fails when one check reports a finding. Each check names the status it expects, not the body.

| Check | Requirement | Fails when | Tool signal | Fix hint |
| --- | --- | --- | --- | --- |
| `malformed-request-server-error` | P-7 | The provider answers a [malformed request](#malformed-requests) with a `5xx` status. | `ST101` | `return a 4xx status for a malformed request, not a 5xx status.` |
| `boundary-request-rejected` | P-8 | The provider answers a [boundary request](#boundary-requests) with a status outside `200` to `299`. | `ST202` | `accept a request whose value is at a documented minimum or maximum.` |
| `credential-status-undocumented` | P-9 | The provider answers a request with [missing or invalid credentials](#credentials) with a status that the operation does not document. | `ST103` | `return a status that the operation documents for missing or invalid credentials.` |

A status is documented when the `responses` of the operation hold its code, its range (`4XX`), or `default`.

## Malformed requests

For each operation with a JSON request body, the check sends one request for each kind below, and for each field that the kind applies to. The other fields hold a valid value. A request carries the valid credential, so the provider checks the body and not the credential.

| Kind | The request |
| --- | --- |
| `not-json` | The body is text that is not JSON. |
| `not-an-object` | The body is a JSON array, where the schema asks for an object. |
| `missing-required-field` | The body leaves out one field that the `required` list names. |
| `wrong-type` | One field holds a value of another type. |
| `above-maximum` | A field with a `maximum` holds the value `maximum + 1`. |
| `below-minimum` | A field with a `minimum` holds the value `minimum - 1`. |
| `too-long` | A field with a `maxLength` holds a string of `maxLength + 1` characters. |
| `too-short` | A field with a `minLength` above zero holds a string of `minLength - 1` characters. |

The check does not ask which `4xx` status the provider uses. A `4xx` answer and a dropped connection with no status both pass it. A `5xx` answer fails it.

## Boundary requests

A boundary request holds one value at a documented minimum or maximum. For each operation with a JSON request body, and for each field of the body with a `minimum`, `maximum`, `minLength`, or `maxLength`, the check sends one request for each bound the field has. The field holds the bound. The other fields hold a valid value away from their own bounds.

The check fails on a request that the spec allows and the provider rejects. A `2xx` status passes it.

## Credentials

An operation is secured when its `security` list, or the `security` list of the spec when the operation has none, is not empty and has no empty requirement (`{}`). An empty requirement makes authentication optional.

For each secured operation, the check sends a valid request twice:

- with no credentials; and
- with an invalid credential in each header that the operation's security scheme names. An invalid credential is a value that no one issued, such as `invalid-credential`.

A spec with no secured operation sends neither request. The run then reports the credential check as `not applicable`, and does not fail. The skip is a result, not a pass of the check: the report says so.

```text
credential check: not applicable (no operation has a security requirement)
```

## Failure message

Each finding is one message with three parts, in this order.

1. The check.
2. The location in the spec: a JSON pointer to the operation, such as `#/paths/~1orders/post`. Write `/` inside a path as `~1`.
3. The request, the status that the provider answered, and one fix hint, in the form `Request <request> returned status <status>. Fix: <hint>`.

The request is the method and path in backticks. A request with a body adds `with body` and the body in backticks. A request of the [credential check](#credentials) adds `and no credentials` or `and invalid credentials`. The status is in backticks.

The [failure shape](../profiles/rest.md#failure-shape) of the profile applies: the check is what failed, the location is where in the spec, and the hint is the one next step. The request and the status show a reviewer what to replay.

After the findings, the report prints the count of requests that the run sent, the seed, and a replay command.

```text
boundary-request-rejected #/paths/~1orders/post Request `POST /orders` with body `{"sku": "sstqjppxrrgtrwwsmkh", "quantity": 100}` returned status `400`. Fix: accept a request whose value is at a documented minimum or maximum.
requests: 18
seed: 42
replay: schemathesis run <spec> --url <base-url> --phases coverage,fuzzing --checks all --seed 42 --generation-database none --max-examples 50
```

A run that passes prints no finding and no replay command. It prints the count of requests, which is more than zero, and the seed.

```text
requests: 18
seed: 42
```

A run with no request has tested nothing. Treat a count of zero as a failure of the run.

## Seed

The run uses one fixed seed. The same seed, spec, and provider give the same requests and the same verdict, so the merge gate does not pass on one run and fail on the next. Another seed gives other requests, and can find a defect that the first seed misses.

- The default seed is `42`. A user may name another integer.
- The report prints the seed in its `seed:` line, and the replay command holds it. The command in the pipeline of the project holds it too, as a literal value. A rerun reads the seed from that command and keeps it. The skill picks a new seed only when the user asks for one.
- The run passes the seed to the tool with `--seed <seed>`, and `--generation-database none` of the [command](#commands) keeps a stored example of an earlier run out of the requests, so that the seed alone decides them.
- The tool has a second mode, `--generation-deterministic`. Do not use it. The mode ignores the seed and prints `Seed: not used in the deterministic mode`, so the report would hold no seed to replay.

The bound or the fault that a request tests does not depend on the seed. The seed chooses the other values of the request.

## Commands

The suggested fuzzing tool for each stack, and its pin, is in [tool-stacks](../tool-stacks.md). `<pin>` in a command is that pin. The tool decides the exit code. A non-zero exit code fails the merge gate.

| Stack | Command |
| --- | --- |
| `node` | `schemathesis run <spec> --url <base-url> --phases coverage,fuzzing --checks all --seed <seed> --generation-database none --max-examples 50` |
| `spring-boot` | `schemathesis run <spec> --url <base-url> --phases coverage,fuzzing --checks all --seed <seed> --generation-database none --max-examples 50` |
| `dotnet` | `schemathesis run <spec> --url <base-url> --phases coverage,fuzzing --checks all --seed <seed> --generation-database none --max-examples 50` |
| `cli` | `docker run --rm -v "$PWD:/work:ro" -w /tmp schemathesis/schemathesis:<pin> run /work/<spec> --url <base-url> --phases coverage,fuzzing --checks all --seed <seed> --generation-database none --max-examples 50` |

For a spec with a secured operation, add `-H '<credential-header>'` to the command. The `cli` command runs in a container, so `<base-url>` must name an address that the container reaches. `localhost` inside the container is not the host machine.

Two options of the command decide what the run checks:

- `--phases coverage,fuzzing` is required. The `coverage` phase sends the values at a bound and the requests with no credentials. The `fuzzing` phase alone sends neither, so with `--phases fuzzing` the run passes a provider that rejects a boundary request or answers missing credentials with an undocumented status.
- `--generation-database none` keeps the tool from writing a cache into the working directory and from replaying an earlier run's failures.

The [seed](#seed) section says what the seed option does. The tool prints the seed as `Seed: <seed>`.

## Limits

- The reference checks above read OpenAPI 3.0 request bodies as JSON. They compare `properties` and `required`. They do not follow `allOf`, `oneOf`, `anyOf`, or a `$ref` that points outside the file.
- The reference credential check reads the headers of an `apiKey` scheme in a header, and the `Authorization` header of an `http`, `oauth2`, or `openIdConnect` scheme. It sends no credential in a query string or a cookie.
- The `credential-status-undocumented` check does not ask whether the provider rejects the credential. A provider that answers a missing credential with a documented `2xx` status passes it.
- The tool checks more than the three checks. It also reports a wrong response schema, a wrong answer to a method that the spec does not list, and a wrong `Allow` header. Each of these fails the run.
