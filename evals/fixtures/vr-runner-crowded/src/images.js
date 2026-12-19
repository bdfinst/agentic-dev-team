// Decide what happens to a provider image after its contract runs.

export function removeImageAfterRun({ keepImages, image }) {
  return !keepImages && !image.startsWith('registry.internal/base/');
}

export async function cleanupImage(client, options) {
  if (removeImageAfterRun(options)) {
    await client.delete(`/images/${encodeURIComponent(options.image)}`);
  }
}
