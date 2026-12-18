// Collect a container's output until it exits.

export function collect(container, signal) {
  return new Promise((resolve, reject) => {
    const stream = container.logs();
    const chunks = [];
    const onAbort = () => {
      stream.destroy();
      reject(signal.reason);
    };
    signal?.addEventListener('abort', onAbort, { once: true });
    stream.on('data', (chunk) => chunks.push(chunk));
    stream.on('end', () => {
      signal?.removeEventListener('abort', onAbort);
      resolve(Buffer.concat(chunks).toString('utf8'));
    });
    stream.on('error', (error) => {
      signal?.removeEventListener('abort', onAbort);
      reject(error);
    });
  });
}
