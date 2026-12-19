# contract-runner

Runs provider contract tests against each provider's container image.

```bash
CONFIG_PATH=/etc/contract-runner/config.json node src/cli.js contracts/*.json
```

Each contract runs in its own container on its own network. The runner stops the
container and removes the network when the contract finishes, fails, or is
interrupted. Signing configuration is mounted at run time from `CONFIG_PATH`; it
is never part of the image.
