# Provider tests

SKILL.md step 5 (write) and step 6 (verify) follow the rules here. A provider test runs the Microcks runner for the contract artifact against the component's own system under test (SUT), which the test starts locally. General contract-test rules, such as type matchers over exact values and no business logic in contracts, are in [microservice-testing](../../../knowledge/microservice-testing.md#contract-test-checks). This file adds only the Microcks rules.

## Runners

Take the runner from the Runner column of the API types table in [contract-artifacts](contract-artifacts.md#api-types). Give the runner the approved contract artifact. The Target column is what the runner connects to.

| Runner | Target |
| --- | --- |
| `OPEN_API_SCHEMA` | The base URL of the local SUT. |
| `ASYNC_API_SCHEMA` | The Kafka address and the private topic of the test broker. |
| `GRPC_PROTOBUF` | The host and port of the local SUT. |
| `GRAPHQL_SCHEMA` | The GraphQL endpoint URL of the local SUT. |
| `SOAP_HTTP` | The endpoint URL of the local SUT. |
| `SOAP_UI` | The endpoint URL of the local SUT. |

Pick the SOAP runner from the contract artifact. A SoapUI project that carries assertions runs on `SOAP_UI`, which runs those assertions. A WSDL, or a SoapUI project with no assertions, runs on `SOAP_HTTP`, which validates against the WSDL schema.

## System under test

1. Start the SUT locally for the test, from the component's own code.
2. Replace each dependency of the SUT, such as a database or a downstream service, with an in-process fake or a local stub. The SUT makes no call outside the machine.
3. Point the runner only at the local SUT. Never use a URL from the artifact's `servers` section. The one exception is the [provider mutation](#mutation), which points a scratch copy of the test at a mock.
4. Stop the SUT when the test ends.
5. A Microcks container reaches the SUT as [Reach the SUT from a container](#reach-the-sut-from-a-container) says.

### Reach the SUT from a container

Use Testcontainers host-port exposure, because it works on every Docker runtime, including Linux CI. Never use `host.docker.internal`: Docker Desktop and OrbStack define it, and a Linux Docker Engine does not.

1. Start the SUT.
2. Expose the SUT port before any container starts.
3. Give the runner the target `host.testcontainers.internal:<SUT port>`.

| Module | Expose the SUT port |
| --- | --- |
| Java | `Testcontainers.exposeHostPorts(<port>)` |
| Node | `TestContainers.exposeHostPorts(<port>)` |
| Go | The `testcontainers.WithHostPortAccess(<port>)` container option. The constant `testcontainers.HostInternal` holds the host name. |
| Any other module | The host-port exposure API of that module. |

Only the Java form has been run. The Node and Go rows come from the Testcontainers documentation for each language. The claim above that a Linux Docker Engine lacks that host name is not yet run: no run on a Linux host has confirmed it.

## Run path

Use the stack's Microcks module when it has one, except for `ASYNC_API_SCHEMA`, which follows [Async provider tests](#async-provider-tests). Start the pinned `uber` image through the module, load the artifact, and run the test through the module. For the spring-boot module, set up the image name and the port bindings as the spring-boot row in [consumer tests](consumer-tests.md#setup-by-stack) says.

A stack with no module (the `cli` row of [tool-detection](tool-detection.md#tools)) uses one of two paths. Pick the first that applies. Every stack with Docker and `microcks-cli` can take the server run, so no stack is limited to the dry-run path:

| Path | Applies when | Image from the pin block |
| --- | --- | --- |
| Dry-run | The runner is `OPEN_API_SCHEMA` and the contract artifact holds its examples inline. | `uber-native` |
| Server run | Every other case: the examples are in a separate examples artifact, or the runner is another one. | `uber` |

Dry-run needs the `uber-native` image, and the CLI rejects the plain `uber` image for it. It loads one `--artifact`, so the examples must be inline (see [Examples](contract-artifacts.md#examples)):

```bash
microcks test '<service>:<version>' <target> OPEN_API_SCHEMA --dry-run \
  --image <uber-native image> --waitFor 30sec --artifact <artifact path>
```

A server run starts the pinned `uber` image, loads the artifact and the examples artifact with `microcks import`, and runs the test against that server:

```bash
microcks test '<service>:<version>' <target> <runner> \
  --microcksURL=<server URL>/api/ --waitFor 30sec
```

The dry-run path and an `ASYNC_API_SCHEMA` server run were each run to a pass before this rule was written. An `OPEN_API_SCHEMA` server run was not. When a test takes that path, say so in the coverage section of the report.

Neither path uses Testcontainers, so neither has a checked way to reach a SUT on the host of a Linux Docker Engine. On such a host, run the SUT as a container on the same Docker network as Microcks, and give its container name as the target. Report this in the coverage section of the report.

To limit a run to some operations, pass `--filteredOperations` as a JSON array of `VERB /path` names, such as `'["GET /orders/{id}"]'`. A plain name is a usage error.

## Async provider tests

`ASYNC_API_SCHEMA` always uses a server run on every stack, with the three containers below. Start them through the container API of the stack. Never use a dry-run for an async test. A dry-run of an async test failed when it was tried.

1. Start three containers on one private network: a single-node Kafka broker, the pinned `uber` image, and the pinned `async-minion` image. The pin block has no broker image. Pin the broker image by tag and digest, and never use `latest`.
2. Set these on the `uber` container: `ASYNC_API_ENABLED=true`, `ASYNC_MINION_URL`, `KAFKA_BOOTSTRAP_SERVER`, and `TEST_CALLBACK_URL`.
3. Set these on the minion: `MICROCKS_HOST_PORT`, `KAFKA_BOOTSTRAP_SERVER`, and `ASYNC_PROTOCOLS=,KAFKA`.
4. Follow the [container rules](run-rules.md#containers) for all three containers. The rule that takes an image from the pin block covers the two Microcks images only.
5. Make the SUT publish to a private topic that only this test uses. Keep it publishing for the whole `--waitFor` window, because the test passes or fails on the messages it reads in that window.
6. Never read the topic that the Microcks mock publishes to. It passes with no producer, so it is no evidence about the SUT.

A topic with no messages fails the test, and the output has no reason line. A failure with no reason line can also mean that Microcks or the SUT cannot reach the broker. In both cases the runner checked no message, so the run is not a contract failure. Report the test as `setup-error` with the cause line `no reason line; check broker reachability`, as [statuses](report-and-rerun.md#statuses) says.

## Exit code and output

1. Gate on the exit code of the `microcks test` command. Exit 0 means the test passed. Exit 1 means the test ran and failed, except for an async test with no reason line (see [Async provider tests](#async-provider-tests)). Any other code means the command did not run as written, so report a `setup-error`.
2. On exit 1, read the `[FAIL]` lines to name each failing operation. Read the reason lines to name the field.
3. A filter that matches no operation passes with exit 0 and no operation lines. Require every expected operation to appear as a `[PASS]` line in the output. An expected operation that is absent was not tested. Never report it as passing.
4. A module returns a result object, not an exit code. Its success flag takes the place of exit 0, and each test case's operation name takes the place of a `[PASS]` line. Require every expected operation among the test cases, then read the failed steps' messages to name the field.

## Mutation

Run the mutation on every provider test, after the unmutated run passes. Follow the [mutation rules](run-rules.md#mutations) and the [scratch directory](run-rules.md#scratch-directory) rule.

| Mutation | Target | Expected failing check | Restore |
| --- | --- | --- | --- |
| Change the declared type of one response field of one operation in a scratch copy of the contract artifact, so the examples no longer conform. Serve a Microcks mock from that copy. Run a scratch copy of the generated provider test against the mock URL, instead of against the local SUT. | A scratch copy of the contract artifact and a scratch copy of the generated test, both in the scratch directory. | The runner's schema check on the broken field of that operation. | Stop the mock and delete both scratch copies. The approved artifact and the generated test are unchanged. |
