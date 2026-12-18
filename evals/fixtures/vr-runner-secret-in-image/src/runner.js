import { collect } from './collect.js';
import { createNetwork, startContainer } from './engine.js';

/** Grace period, in milliseconds, before a stopped container is killed. */
export const STOP_TIMEOUT_MS = 10_000;

export async function runContract(client, contract, { signal } = {}) {
  const network = await createNetwork(client, `contract-${contract.id}`);
  try {
    signal?.throwIfAborted();
    const container = await startContainer(client, {
      image: contract.image,
      network: network.id,
      env: contract.env,
    });
    try {
      const output = await collect(container, signal);
      return { id: contract.id, passed: output.includes('CONTRACT OK'), output };
    } finally {
      await container.stop({ timeout: STOP_TIMEOUT_MS });
    }
  } finally {
    await network.remove();
  }
}
