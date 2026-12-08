# Microcks runtime spike

Purpose: settle how the Microcks mock and `microcks test --dry-run` behave before Slice 3 writes generation rules that depend on them. Each row below was run, not read from documentation.

Microcks version run: 1.16.0

Tools: `microcks` CLI 1.0.3, Docker. Dry-run needs the `-native` image variant, so it ran `1.16.0-native`. Fixtures are in `docs/spikes/microcks-runtime-spike/`: `openapi.yaml` (inline examples), `examples.yaml` (secondary `APIExamples` artifact), and `stub_provider.py` (stub provider).

## Setup

Run from the repository root. Rows 1 to 3 need the mock container and both artifacts loaded. Rows 4 to 10 need the stub provider.

```bash
docker run -d --rm --name microcks-spike -p 18585:8080 quay.io/microcks/microcks-uber:1.16.0
curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/openapi.yaml 'http://localhost:18585/api/artifact/upload?mainArtifact=true'
curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/examples.yaml 'http://localhost:18585/api/artifact/upload?mainArtifact=false'
python3 docs/spikes/microcks-runtime-spike/stub_provider.py 18080
```

## Results

| Question | Command | Exit code | Observed result | Consequence for Slice 3 | Verified |
| --- | --- | --- | --- | --- | --- |
| Does the mock reject a request that omits a required body field? | `curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget"}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders` | 0 | HTTP 201. The mock returns the example response. | Do not rely on the mock to reject a bad request. Fail first by mutating the served artifact. | yes |
| Does the mock reject a body field of the wrong type? | `curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget","quantity":"two"}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders` | 0 | HTTP 201. The mock returns the example response. | Consumer tests must assert the response shape themselves. The mock does not validate requests. | yes |
| Does a secondary `APIExamples` artifact add examples to the mock? | `curl -s -o /dev/null -w '%{http_code}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders/o-2` | 0 | HTTP 200. The `o-2` example exists only in `examples.yaml`. | Secondary examples work on a server. Operation keys must read `VERB /path`, such as `GET /orders/{id}`. | yes |
| Does dry-run run an artifact with inline examples? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml` | 0 | `SUCCESS`; `[PASS] GET /orders/{id}` and `[PASS] POST /orders`. | Put the examples inline in the main artifact so dry-run tests them. | yes |
| Does dry-run accept a secondary examples artifact? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 10sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --artifact docs/spikes/microcks-runtime-spike/examples.yaml` | 1 | `FAILURE`; `[FAIL] GET /orders/{id}` and `[FAIL] POST /orders`. `--artifact` takes one file, so the last flag wins and only `examples.yaml` loads. | Dry-run cannot load a secondary artifact. Do not generate one for dry-run. | yes |
| Does dry-run accept two artifacts in one comma-separated value? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --artifact docs/spikes/microcks-runtime-spike/openapi.yaml,docs/spikes/microcks-runtime-spike/examples.yaml` | 2 | First error line: `cannot read --artifact file`. The value is treated as one path. | A comma list does not attach a secondary artifact. | yes |
| Does `--filteredOperations` limit a dry-run to one operation? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations '["GET /orders/{id}"]'` | 0 | `SUCCESS`; only `[PASS] GET /orders/{id}` runs. | Pass the filter as a JSON array of `VERB /path` names. | yes |
| Does `--filteredOperations` accept a plain operation name? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations 'GET /orders/{id}'` | 2 | First error line: `creating test: parsing filteredOperations JSON: invalid character 'G' looking for beginning of value`. | A plain name is a usage error. Generate the JSON array form only. | yes |
| Does a filter that matches no operation fail the dry-run? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations '["DELETE /nothing"]'` | 0 | `SUCCESS` with no operation lines. Zero tests ran and the exit code stayed 0. | A zero-operation pass is vacuous. Require each expected operation to appear in the output. | yes |
| Does dry-run accept the non-native pinned image? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0 --artifact docs/spikes/microcks-runtime-spike/openapi.yaml` | 2 | First error line: `--dry-run requires the uber-native image variant`. | Pin the `-native` tag for dry-run and the plain tag for a server run. | yes |
