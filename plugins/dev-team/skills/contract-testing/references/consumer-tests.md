# Consumer tests

SKILL.md step 5 (write) and step 6 (verify) follow the rules here. A consumer test runs the consumer's own client code against a Microcks mock that serves the approved contract artifact.

## Setup by stack

The Stack column uses the keys in [tool-detection](tool-detection.md#tools). Take the mock image from the `uber` line of the pin block in [tool-detection](tool-detection.md#version-pin). Never write a version or an image tag in a generated test or in this file.

| Stack | Setup |
| --- | --- |
| spring-boot | Create the mock container with the `io.github.microcks:microcks-testcontainers` module. Pass the pinned `uber` image. |
| node | Create the mock container with the `@microcks/microcks-testcontainers` module. Pass the pinned `uber` image. |
| go | Create the mock container with the `microcks.io/testcontainers-go` module. Pass the pinned `uber` image. |
| dotnet | Create the mock container with the `Microcks.Testcontainers` module. Pass the pinned `uber` image. |
| cli | Start the pinned `uber` image with the test framework's generic container support. Load the artifact with `microcks import` against the container's `/api/` URL. |

1. Bind each Microcks port to loopback only. Use the stack's port-binding option, so the published port reads `127.0.0.1:<host>:<container>`.
2. Wait for the container to answer before the first test call. Apply the timeout in [tool-detection](tool-detection.md#progress-and-timeout).
3. Load the approved contract artifact, and its examples artifact when one exists, into the mock before the test calls it.
4. Point the consumer's client at the mock URL. The mock serves a REST operation at `/rest/<service name with + for spaces>/<version>/<path>`.
5. Stop the container when the test ends.

## Assertions

Every consumer test makes all three assertions. A test with fewer is not generated.

| Assertion | Rule |
| --- | --- |
| Consumer behavior | Assert what the consumer does with the mock's response, such as the value it returns or the state it sets. Assert only fields that the consumer reads. |
| Mock invoked | After the consumer call, read the invocation count for the service and version from `GET /api/metrics/invocations/<service>/<version>` on the mock. Assert that `dailyCount` is at least 1. An empty body means no call arrived, so treat it as 0. Do not use the consumer's own response as proof of the call. |
| Request conforms | Assert the request that the consumer sent: the method, the path, and each required body field with its type, as the artifact defines them. Do this in the test. |

The mock returns the example response for any request, so it never rejects a request that breaks the artifact. The request assertion is the only check on what the consumer sends.

## Mutations

Mutations show that the assertions can fail. Run every row against every consumer test, after the unmutated run passes. A mutated test that still passes gets the `vacuous` status.

| Mutation | Target | Expected failing check | Restore |
| --- | --- | --- | --- |
| Send a request that breaks the artifact: remove a required body field, or give a field the wrong type. | A scratch copy of the generated test in the scratch directory. | The request assertion. | Delete the scratch copy. The generated test is unchanged. |
| Skip the call to the mock. | A scratch copy of the generated test in the scratch directory. | The mock-invoked assertion. | Delete the scratch copy. The generated test is unchanged. |

Rules for every mutation:

1. Make each mutation on a scratch copy. Never edit the generated test, production code, or a hand-written file.
2. Put the scratch directory inside the build tree, in a directory that version control ignores, so the copy compiles against the project. Remove the directory at the end of the run and at the start of the next run.
3. Run one mutation at a time. Delete its scratch copy before the next one.
4. Name the failing check in the report. A copy that fails on a different check, such as a compile error, does not count as a failure of the expected check.
