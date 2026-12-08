# Tool detection, installs, and the version pin

Preflight (SKILL.md step 2) runs each detect command from the project root in a POSIX shell. A command that exits non-zero, or whose tool is not found, means the tool is missing. Every stack needs the `runtime` row and the `other` row (microcks-cli) as well as its own module row. A stack with no Testcontainers module uses the `other` row alone.

## Tools

| Stack | Tool | Detect command | Install (macOS) | Install (Linux) | Install (Windows) |
| --- | --- | --- | --- | --- | --- |
| Java | `io.github.microcks:microcks-testcontainers` | `grep -rl microcks-testcontainers --include=pom.xml --include=build.gradle --include=build.gradle.kts .` | Add test dependency `io.github.microcks:microcks-testcontainers` to `pom.xml` or `build.gradle` | Add test dependency `io.github.microcks:microcks-testcontainers` to `pom.xml` or `build.gradle` | Add test dependency `io.github.microcks:microcks-testcontainers` to `pom.xml` or `build.gradle` |
| Node | `@microcks/microcks-testcontainers` | `npm ls @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` |
| Go | `microcks.io/testcontainers-go` | `go list -m microcks.io/testcontainers-go` | `go get microcks.io/testcontainers-go` | `go get microcks.io/testcontainers-go` | `go get microcks.io/testcontainers-go` |
| .NET | `Microcks.Testcontainers` | `grep -r Microcks.Testcontainers --include=*.csproj .` | `dotnet add package Microcks.Testcontainers` | `dotnet add package Microcks.Testcontainers` | `dotnet add package Microcks.Testcontainers` |
| other | `microcks-cli` | `microcks version` | `brew install microcks/tap/microcks` | `brew install microcks/tap/microcks` | Download the `windows` archive from https://github.com/microcks/microcks-cli/releases and put `microcks.exe` on `PATH` |
| runtime | container runtime | `docker info` | `brew install --cask docker-desktop` | Follow https://docs.docker.com/engine/install/ | `winget install -e --id Docker.DockerDesktop` |

Print the install cell for each missing tool. Never run it.

## Missing tool

- `--unattended`: write no test. End with `contract-testing-result: not-run`.
- Interactive: the user may continue without the tool. Report each written file as `not-run`.

## Progress and timeout

Print one progress line before each image pull and before each container start, naming the image. Allow 300 seconds for each pull and each container start. When the time runs out, give the test the `setup-error` status with a cause line that names the image and the step.

## Version pin

This block is the only place that names the Microcks version or an image tag. Every other file and every generated test takes the version from here.

```microcks-pin
version: 1.16.0
uber: quay.io/microcks/microcks-uber:1.16.0
uber-native: quay.io/microcks/microcks-uber:1.16.0-native
async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0
```

To bump the pin, edit this block, then re-run the spike's report check and `tests/skills/test_contract_testing_tools.py`.
