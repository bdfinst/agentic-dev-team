// Minimal client for the container engine's HTTP API.

export class Container {
  constructor(id, client) {
    this.id = id;
    this.client = client;
  }

  /**
   * Stop the container.
   * @param {object} [options]
   * @param {number} [options.timeout=10000] Grace period in milliseconds
   *   before the engine sends SIGKILL.
   */
  async stop({ timeout = 10_000 } = {}) {
    const seconds = Math.ceil(timeout / 1000);
    await this.client.post(`/containers/${this.id}/stop?t=${seconds}`);
  }

  /** A readable stream of the container's output. */
  logs() {
    return this.client.stream(`/containers/${this.id}/logs?follow=1`);
  }
}

export async function createNetwork(client, name) {
  const { id } = await client.post('/networks/create', { name });
  return {
    id,
    remove: () => client.delete(`/networks/${id}`),
  };
}

export async function startContainer(client, { image, network, env }) {
  const { id } = await client.post('/containers/create', { image, network, env });
  await client.post(`/containers/${id}/start`);
  return new Container(id, client);
}
