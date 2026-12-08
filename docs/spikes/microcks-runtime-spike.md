# Microcks runtime spike

Purpose: settle how the Microcks mock and `microcks test --dry-run` behave before Slice 3 writes generation rules that depend on them. Each row below was run, not read from documentation.

Microcks version run: 1.16.0

Tools: `microcks` CLI 1.0.3, Docker. Dry-run needs the `-native` image variant, so it ran `1.16.0-native`. Fixtures are in `docs/spikes/microcks-runtime-spike/`: `openapi.yaml` (inline examples), `examples.yaml` (secondary `APIExamples` artifact), `stub_provider.py` (stub provider), and `asyncapi.yaml` (AsyncAPI 2.6.0, one Kafka operation).

## Setup

Run from the repository root. The spike stops if the `docker info` precheck fails. Rows 1 and 2 need the mock container with `openapi.yaml` loaded. Row 3 also needs `examples.yaml`. Rows 4 to 10 need the stub provider.

```bash
docker info >/dev/null
docker run -d --rm --name microcks-spike -p 127.0.0.1:18585:8080 quay.io/microcks/microcks-uber:1.16.0
curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/openapi.yaml 'http://localhost:18585/api/artifact/upload?mainArtifact=true'
curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/examples.yaml 'http://localhost:18585/api/artifact/upload?mainArtifact=false'
python3 docs/spikes/microcks-runtime-spike/stub_provider.py 18080
```

### Async setup

Rows 11 to 16 need a broker, the uber image with async enabled, and the async minion on one network. Stop the `microcks-spike` container first. The Kafka broker is `apache/kafka:3.9.1`; the minion is `quay.io/microcks/microcks-uber-async-minion:1.16.0`.

```bash
docker network create microcks-spike-net
docker run -d --rm --name microcks-spike-kafka --network microcks-spike-net \
  -e KAFKA_NODE_ID=1 -e KAFKA_PROCESS_ROLES=broker,controller \
  -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 \
  -e KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://microcks-spike-kafka:9092 \
  -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER \
  -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT \
  -e KAFKA_CONTROLLER_QUORUM_VOTERS=1@microcks-spike-kafka:9093 \
  -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 \
  -e KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1 \
  -e KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1 \
  apache/kafka:3.9.1
docker run -d --rm --name microcks-spike-uber --network microcks-spike-net -p 127.0.0.1:18586:8080 \
  -e ASYNC_API_ENABLED=true -e ASYNC_MINION_URL=http://microcks-spike-minion:8081 \
  -e KAFKA_BOOTSTRAP_SERVER=microcks-spike-kafka:9092 \
  -e TEST_CALLBACK_URL=http://microcks-spike-uber:8080 \
  quay.io/microcks/microcks-uber:1.16.0
docker run -d --rm --name microcks-spike-minion --network microcks-spike-net \
  -e MICROCKS_HOST_PORT=microcks-spike-uber:8080 \
  -e KAFKA_BOOTSTRAP_SERVER=microcks-spike-kafka:9092 -e ASYNC_PROTOCOLS=,KAFKA \
  quay.io/microcks/microcks-uber-async-minion:1.16.0
curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/asyncapi.yaml 'http://localhost:18586/api/artifact/upload?mainArtifact=true'
produce() { for _ in $(seq 25); do printf '%s\n' "$2" | docker exec -i microcks-spike-kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server microcks-spike-kafka:9092 --topic "$1" >/dev/null; sleep 1; done; }
```

Teardown: `docker rm -f microcks-spike-minion microcks-spike-uber microcks-spike-kafka` then `docker network rm microcks-spike-net`.

## Results

Rows 1 to 10, 12, and 16 were run twice; the second run matched the exit code and, for `curl` rows, the HTTP status. Rows 11, 13, 14, 15, 17, and 18 were run once. Rows 17 and 18 ran on a fresh `microcks-uber:1.16.0` container on port 18590 with `openapi.yaml` loaded, as in Setup, with `microcks` CLI 1.0.3.

| # | Question | Command | Exit code | Observed result | Consequence for Slice 3 | Verified |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Does the mock reject a request that omits a required body field? | `curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget"}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders` | 0 | HTTP 201. The mock returns the example response. | Do not rely on the mock to reject a bad request. The mock returns the example for any request, so a consumer test's bad-request check must come from the test's own request assertion or from a changed copy of the served artifact. | yes |
| 2 | Does the mock reject a body field of the wrong type? | `curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget","quantity":"two"}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders` | 0 | HTTP 201. The mock returns the example response. | Consumer tests must assert the request they send. The mock does not validate requests. | yes |
| 3 | Does a secondary `APIExamples` artifact add examples to the mock? | `curl -s -o /dev/null -w '%{http_code}' http://localhost:18585/rest/Spike+Orders+API/1.0.0/orders/o-2` | 0 | HTTP 200. The `o-2` example exists only in `examples.yaml`. | Secondary examples work on a server. Operation keys must read `VERB /path`, such as `GET /orders/{id}`. | yes |
| 4 | Does dry-run run an artifact with inline examples? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml` | 0 | `SUCCESS`; `[PASS] GET /orders/{id}` and `[PASS] POST /orders`. | Put the examples inline in the main artifact so dry-run tests them. | yes |
| 5 | Does dry-run accept a secondary examples artifact? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --artifact docs/spikes/microcks-runtime-spike/examples.yaml` | 1 | `FAILURE`; `[FAIL] GET /orders/{id}` and `[FAIL] POST /orders`. Same `--waitFor 30sec` as row 4. The output does not show which artifact loaded. Likely cause: `--artifact` takes one file, so the last flag wins and only `examples.yaml` loads. | Dry-run failed with the secondary artifact in this setup; which artifact loaded is not shown. Cause not isolated. Do not generate one for dry-run. | yes |
| 6 | Does dry-run accept two artifacts in one comma-separated value? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --artifact docs/spikes/microcks-runtime-spike/openapi.yaml,docs/spikes/microcks-runtime-spike/examples.yaml` | 2 | First error line: `cannot read --artifact file`. The value is treated as one path. | A comma list does not attach a secondary artifact. | yes |
| 7 | Does `--filteredOperations` limit a dry-run to one operation? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations '["GET /orders/{id}"]'` | 0 | `SUCCESS`; only `[PASS] GET /orders/{id}` runs. | Pass the filter as a JSON array of `VERB /path` names. | yes |
| 8 | Does `--filteredOperations` accept a plain operation name? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations 'GET /orders/{id}'` | 2 | First error line: `creating test: parsing filteredOperations JSON: invalid character 'G' looking for beginning of value`. | A plain name is a usage error. Generate the JSON array form only. | yes |
| 9 | Does a filter that matches no operation fail the dry-run? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/openapi.yaml --filteredOperations '["DELETE /nothing"]'` | 0 | `SUCCESS` with no operation lines. Zero tests ran and the exit code stayed 0. | A zero-operation pass is vacuous. Require each expected operation to appear in the output. | yes |
| 10 | Does dry-run accept the non-native pinned image? | `microcks test 'Spike Orders API:1.0.0' http://host.docker.internal:18080 OPEN_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0 --artifact docs/spikes/microcks-runtime-spike/openapi.yaml` | 2 | First error line: `--dry-run requires the uber-native image variant`. | Pin the `-native` tag for dry-run and the plain tag for a server run. | yes |
| 11 | Does the server import an AsyncAPI 2.6.0 artifact and expose its operation? | `curl -s -o /dev/null -F file=@docs/spikes/microcks-runtime-spike/asyncapi.yaml 'http://localhost:18586/api/artifact/upload?mainArtifact=true'`, then `curl -s http://localhost:18586/api/services` | 0 | The service `Spike Order Events API:1.0.0` has type `EVENT` and one operation, `SUBSCRIBE orders-created`. The mock creates topic `SpikeOrderEventsAPI-1.0.0-orders-created`. | Async operation keys read `SUBSCRIBE <channel>`; a `subscribe` block in the artifact becomes that key. | yes |
| 12 | Does a conforming message on the broker pass an `ASYNC_API_SCHEMA` test? | `produce spike-orders-ok '{"id":"o-9","sku":"gadget","quantity":3}' &` then `microcks test 'Spike Order Events API:1.0.0' kafka://microcks-spike-kafka:9092/spike-orders-ok ASYNC_API_SCHEMA --microcksURL=http://localhost:18586/api/ --waitFor 30sec` | 0 | `SUCCESS` after about 28 s; `[PASS] SUBSCRIBE orders-created`. The producer published for about 25 s, which is why the test took about the `--waitFor` budget. | Publish from an external producer to a private topic. Budget each async test at about `--waitFor` seconds. | yes |
| 13 | Does a message with a wrong field type fail the test? | `produce spike-orders-bad '{"id":"o-9","sku":"gadget","quantity":"three"}' &` then `microcks test 'Spike Order Events API:1.0.0' kafka://microcks-spike-kafka:9092/spike-orders-bad ASYNC_API_SCHEMA --microcksURL=http://localhost:18586/api/ --waitFor 30sec` | 1 | `FAILURE`; `[FAIL] SUBSCRIBE orders-created` with one `string found, integer expected` line per bad message. The producer published for about 25 s, which is why the test took about the `--waitFor` budget. | A schema mismatch fails the run. Read the reason lines to name the bad field. | yes |
| 14 | Does a topic with no messages fail the test? | `microcks test 'Spike Order Events API:1.0.0' kafka://microcks-spike-kafka:9092/spike-orders-silent ASYNC_API_SCHEMA --microcksURL=http://localhost:18586/api/ --waitFor 30sec` | 1 | `FAILURE`; `[FAIL] SUBSCRIBE orders-created` with no reason line. | A silent topic is a failure, not a vacuous pass. No reason line means no message arrived. | yes |
| 15 | Does Microcks' own mock serve as the producer for a test? | `microcks test 'Spike Order Events API:1.0.0' kafka://microcks-spike-kafka:9092/SpikeOrderEventsAPI-1.0.0-orders-created ASYNC_API_SCHEMA --microcksURL=http://localhost:18586/api/ --waitFor 30sec` | 0 | `SUCCESS` after about 28 s with no external producer; `[PASS] SUBSCRIBE orders-created`. | Do not test the mock topic as evidence for a provider. It passes without any real producer. | yes |
| 16 | Does `--dry-run` run an `ASYNC_API_SCHEMA` test? | `microcks test 'Spike Order Events API:1.0.0' kafka://microcks-spike-kafka:9092/spike-orders-ok ASYNC_API_SCHEMA --dry-run --image quay.io/microcks/microcks-uber:1.16.0-native --waitFor 30sec --artifact docs/spikes/microcks-runtime-spike/asyncapi.yaml` | 1 | `FAILURE`; `[FAIL] SUBSCRIBE orders-created` with no reason line. The ephemeral container was off the broker network and had no minion, so the cause is not isolated. | Async dry-run failed in this setup; cause not isolated. Run async provider tests on a server stack with a broker and the async minion. | yes |
| 17 | Does the invocation count endpoint report a call that the mock served? | `curl -s -w '[http %{http_code}]' http://localhost:18590/api/metrics/invocations/Spike%20Orders%20API/1.0.0`, then `curl -s -o /dev/null http://localhost:18590/rest/Spike+Orders+API/1.0.0/orders/o-1`, then the first command again | 0 | Before any call: HTTP 200 with an empty body. After one call: HTTP 200 with a JSON body that holds `"dailyCount":1`. | Treat an empty body as a count of 0. Read `dailyCount` before and after the consumer call, and assert that it grew. | yes |
| 18 | Does the CLI need the Keycloak flags against a Microcks with no authentication? | `microcks import docs/spikes/microcks-runtime-spike/openapi.yaml:true --microcksURL http://localhost:18590/api/`, then the same command with `--keycloakClientId x --keycloakClientSecret y` | 2 | Without the flags, `import` exits 2 with `please login to perform this operation`. With both flags set to dummy values, it exits 0 and prints `Microcks has discovered 'Spike Orders API:1.0.0'`. `microcks test ... --microcksURL http://localhost:18590/api/` with no flags also ran: it exited 1 only because its target was unreachable. | Pass both flags to `import`, with any non-empty value against a Microcks that has no authentication. `test` needed neither here, and a Microcks with authentication on was not tried. | yes |
