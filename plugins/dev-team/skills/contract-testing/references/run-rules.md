# Run rules

[consumer-tests](consumer-tests.md) and [provider-tests](provider-tests.md) share these rules. They apply to every container that a test starts and to every mutation.

## Containers

1. Take each Microcks image reference, digest included, from the pin block in [tool-detection](tool-detection.md#version-pin). A generated test copies the reference as the pin block gives it. Never type a version or an image tag by hand, and never write one in a reference file.
2. Bind each Microcks port to loopback only. Use the stack's port-binding option, so the published port reads `127.0.0.1:<host>:<container>`.
3. Wait for each container to answer before the first call. Apply the timeout in [tool-detection](tool-detection.md#progress-and-timeout).
4. Stop each container when the test ends.
5. A container that calls a service on the host reaches it through Testcontainers host-port exposure, as [provider tests](provider-tests.md#reach-the-sut-from-a-container) says. Never use `host.docker.internal`.

## Scratch directory

The scratch directory is named `contract-testing-scratch`. It is a directory in the build tree that version control ignores, so a copy compiles against the project. When the build does not compile that directory, add it as a test source root in a test-only build profile, which is a test configuration change. Remove it at the end of the run and at the start of the next run, with the command in [write boundary](report-and-rerun.md#write-boundary). The scratch directory and the hash record have fixed paths, so run one contract-testing run at a time in a checkout.

## Mutations

A mutation shows that a test can fail. Run each one after the unmutated run passes. A mutated test that still passes gets the `vacuous` status.

1. Make each mutation on a scratch copy in the scratch directory. Never edit the generated test, the approved artifact, production code, or a hand-written file.
2. Give each scratch copy a test class name that no other class in the build uses, and name its file for that class. The build compiles the scratch directory beside the original tests, so a copy with the original's class name in the same package fails with `duplicate class`. Choose a name that the `-Dtest=<copy>` filter selects alone.
3. Run one mutation at a time. Delete its scratch copy before the next one.
4. Name the failing check in the report. A copy counts as failed only when the expected check ran and failed. A copy that stops earlier, such as with a compile error, does not count. The test gets the `setup-error` status ([statuses](report-and-rerun.md#statuses)).
