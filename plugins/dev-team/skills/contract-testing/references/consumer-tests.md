# Consumer tests

SKILL.md step 5 (write) and step 6 (verify) follow the rules here. A consumer test runs the consumer's own client code against a Microcks mock that serves the approved contract artifact. General contract-test rules, such as type matchers over exact values and no business logic in contracts, are in [microservice-testing](../../../knowledge/microservice-testing.md#contract-test-checks). This file adds only the Microcks rules.

## Setup by stack

The Stack column uses the keys in [tool-detection](tool-detection.md#tools). Each row uses the `uber` image from the pin block. Follow the [container rules](run-rules.md#containers).

| Stack | Setup |
| --- | --- |
| spring-boot | Create the mock container with the `io.github.microcks:microcks-testcontainers` module. Pass the pinned `uber` image as a `DockerImageName` that you declare with `asCompatibleSubstituteFor` to the reference's repository, because the module rejects a digest-pinned reference without it. Bind ports 8080 and 9090 to loopback in a `withCreateContainerCmdModifier` callback. Without a binding, an exposed port times out the module's start check. |
| node | Create the mock container with the `@microcks/microcks-testcontainers` module. Pass the pinned `uber` image. |
| go | Create the mock container with the `microcks.io/testcontainers-go` module. Pass the pinned `uber` image. |
| dotnet | Create the mock container with the `Microcks.Testcontainers` module. Pass the pinned `uber` image. |
| cli | Use this row for a stack with no module row above. Start the pinned `uber` image through the generic container API of the test framework. Load the artifact with `microcks import` against the container's `/api/` URL. |

1. Load the approved contract artifact, and its examples artifact when one exists, into the mock before the test calls it.
2. Point the consumer's client at the mock URL. The mock serves a REST operation at `/rest/<service name with + for spaces>/<version>/<path>`. A module helper that builds this URL, such as the Java `getRestMockEndpoint`, writes the service name as you give it, so pass the name with `+` for each space.

## Assertions

Every consumer test makes all three assertions. A test with fewer is not generated. Write them in the order of the table. A failed assertion ends the test, so this order lets each mutation reach its own check.

| Assertion | Rule |
| --- | --- |
| Mock invoked | Read the invocation count for the service and version from `GET /api/metrics/invocations/<service>/<version>` on the mock, with the service name URL-encoded. Read it before the consumer call and again after. Assert that `dailyCount` grew by at least 1. An empty body means a count of 0. Do not use the consumer's own response as proof of the call. |
| Request conforms | Record the request that the consumer sends, with an interceptor, a spy, or a recording transport on the consumer's HTTP client. Assert the recorded method, path, and each required body field with its type, as the artifact defines them. |
| Consumer behavior | Assert what the consumer does with the mock's response, such as the value it returns or the state it sets. Assert only fields that the consumer reads. |

The invocation endpoint was run on the pinned image: before any call it answers with an empty body, and after a call it answers with JSON that holds `dailyCount`. The mock returns the example response for any request, so it never rejects a request that breaks the artifact. The request assertion on the recorded request is the only check on what the consumer sends.

## Mutations

Run every row against every consumer test, after the unmutated run passes. Follow the [mutation rules](run-rules.md#mutations) and the [scratch directory](run-rules.md#scratch-directory) rule.

| Mutation | Target | Expected failing check | Restore |
| --- | --- | --- | --- |
| Change the test's input so that the consumer sends a request that breaks the artifact, such as a missing required field. | A scratch copy of the generated test in the scratch directory. | The request assertion. | Delete the scratch copy. The generated test is unchanged. |
| Skip the call to the mock. | A scratch copy of the generated test in the scratch directory. | The mock-invoked assertion. | Delete the scratch copy. The generated test is unchanged. |
