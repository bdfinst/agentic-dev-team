// HTTP client for the container engine.

import { Readable } from 'node:stream';

export function connect(baseUrl) {
  const request = async (method, path, body) => {
    const response = await fetch(new URL(path, baseUrl), {
      method,
      headers: body ? { 'content-type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
      throw new Error(`${method} ${path}: ${response.status}`);
    }
    return response.status === 204 ? {} : response.json();
  };
  return {
    post: (path, body) => request('POST', path, body),
    delete: (path) => request('DELETE', path),
    stream: (path) => fetchStream(new URL(path, baseUrl)),
  };
}

async function* chunks(url) {
  const response = await fetch(url);
  for await (const chunk of response.body) {
    yield chunk;
  }
}

function fetchStream(url) {
  return Readable.from(chunks(url));
}
