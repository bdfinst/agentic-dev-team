# Tool detection, installs, and the version pin

Preflight (SKILL.md step 2) runs each detect command from the target repo root in a POSIX shell. A command that exits non-zero, or whose tool is not found, means the tool is missing. Docker is the only supported container runtime. Every stack needs the `container-runtime` row and the `cli` row (microcks-cli). A stack with a Testcontainers module also needs its own module row. A stack with no Testcontainers module uses only the `container-runtime` and `cli` rows.

## Stack detection

The Stack column of the Tools table uses the keys of `knowledge/test-stack-profiles/`, plus the two rows `cli` and `container-runtime`, which are not stack keys. Detection reads the manifests at the target repo root and maps them to a key. `--stack <id>` replaces detection.

| Key | Manifest signal |
| --- | --- |
| `spring-boot` | `pom.xml` or `build.gradle*` |
| `node` | `package.json` |
| `go` | `go.mod` |
| `dotnet` | `*.csproj` or `*.sln` |

A `package.json` project that the profiles name `react`, `vue`, or `ssr-htmx` uses the `node` row. Any other key, such as `django`, has no module row.

## Tools

| Stack | Tool | Detect command | Install (macOS) | Install (Linux) | Install (Windows) |
| --- | --- | --- | --- | --- | --- |
| spring-boot | `io.github.microcks:microcks-testcontainers` | `grep -rl microcks-testcontainers --include=pom.xml --include=build.gradle --include=build.gradle.kts .` | `pom.xml`: `<dependency><groupId>io.github.microcks</groupId><artifactId>microcks-testcontainers</artifactId><version><latest></version><scope>test</scope></dependency>`. `build.gradle`: `testImplementation 'io.github.microcks:microcks-testcontainers:<latest>'`. Replace `<latest>` with the latest release on Maven Central. | `pom.xml`: `<dependency><groupId>io.github.microcks</groupId><artifactId>microcks-testcontainers</artifactId><version><latest></version><scope>test</scope></dependency>`. `build.gradle`: `testImplementation 'io.github.microcks:microcks-testcontainers:<latest>'`. Replace `<latest>` with the latest release on Maven Central. | `pom.xml`: `<dependency><groupId>io.github.microcks</groupId><artifactId>microcks-testcontainers</artifactId><version><latest></version><scope>test</scope></dependency>`. `build.gradle`: `testImplementation 'io.github.microcks:microcks-testcontainers:<latest>'`. Replace `<latest>` with the latest release on Maven Central. |
| node | `@microcks/microcks-testcontainers` | `npm ls @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` | `npm install --save-dev @microcks/microcks-testcontainers` |
| go | `microcks.io/testcontainers-go` | `grep -rl microcks.io/testcontainers-go --include=go.mod .` | `go get microcks.io/testcontainers-go` | `go get microcks.io/testcontainers-go` | `go get microcks.io/testcontainers-go` |
| dotnet | `Microcks.Testcontainers` | `grep -r Microcks.Testcontainers --include=*.csproj .` | `dotnet add package Microcks.Testcontainers` | `dotnet add package Microcks.Testcontainers` | `dotnet add package Microcks.Testcontainers` |
| cli | `microcks-cli` | `microcks version` | `brew install microcks/tap/microcks` | `brew install microcks/tap/microcks` | Download the `windows` archive from https://github.com/microcks/microcks-cli/releases and put `microcks.exe` on `PATH` |
| container-runtime | Docker | `docker info` | `brew install --cask docker-desktop` | Follow https://docs.docker.com/engine/install/ | `winget install -e --id Docker.DockerDesktop` |

Print the install cell for each missing tool. Never run it. The `missing-tool` condition in [SKILL.md](../SKILL.md#stop-conditions) sets what happens next.

## Progress and timeout

Print one progress line before each image pull and before each container start, naming the image. Allow 300 seconds for each pull and each container start. When the time runs out, give the test the `setup-error` status with a cause line that names the image and the step.

## Version pin

This block is the only place that names the Microcks version or an image tag. Every other file and every generated test takes the version from here.

```microcks-pin
version: 1.16.0
uber: quay.io/microcks/microcks-uber:1.16.0@sha256:0e487a792d542595fe718ec278d22ad9f5f954bb2d84446388d570ca4452b618
uber-native: quay.io/microcks/microcks-uber:1.16.0-native@sha256:fb2eddd6cf566737c5e7cc816c956e8cd1e4a0c2112d864b897e4e64e0598561
async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0@sha256:a3b27ad7a9c52f3cd08d363a53368fa47b0c17812dc47b8ea77e8f17ffef985c
```

Each image reference is `image:tag@sha256:<digest>`. The digest is the manifest-list digest of the tag. Generated tests pass the full reference, digest included, so a moved tag cannot change the image.

Read the pin with the script, never by eye. It prints the pin as JSON and exits 2 with a message when the pin is missing, malformed, or unreadable. On exit 2, follow the `pin-unreadable` condition: write no test, and report `not-run`. The pin fault is no test status, because no test exists yet.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/microcks_pin.py" "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/references/tool-detection.md"
```
