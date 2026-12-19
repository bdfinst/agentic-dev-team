import assert from 'node:assert/strict';
import { PassThrough } from 'node:stream';
import { test } from 'node:test';
import { runContract, STOP_TIMEOUT_MS } from '../src/runner.js';

function recordingClient(output) {
  const calls = [];
  return {
    calls,
    post: async (path, body) => {
      calls.push(['POST', path, body]);
      return { id: path.includes('networks') ? 'net-1' : 'ctr-1' };
    },
    delete: async (path) => calls.push(['DELETE', path]),
    stream: () => {
      const stream = new PassThrough();
      setImmediate(() => stream.end(output));
      return stream;
    },
  };
}

test('a passing contract stops its container and removes its network', async () => {
  const client = recordingClient('CONTRACT OK');
  const result = await runContract(client, { id: 'a', image: 'img', env: {} });
  assert.equal(result.passed, true);
  assert.ok(client.calls.some(([m, p]) => m === 'POST' && p === '/containers/ctr-1/stop?t=10'));
  assert.ok(client.calls.some(([m, p]) => m === 'DELETE' && p === '/networks/net-1'));
});

test('the stop grace period is ten seconds', () => {
  assert.equal(STOP_TIMEOUT_MS, 10_000);
});

test('an aborted run still removes its network', async () => {
  const client = recordingClient('');
  const controller = new AbortController();
  controller.abort(new Error('interrupted'));
  await assert.rejects(runContract(client, { id: 'b', image: 'img', env: {} }, { signal: controller.signal }));
  assert.ok(client.calls.some(([m, p]) => m === 'DELETE' && p === '/networks/net-1'));
});
