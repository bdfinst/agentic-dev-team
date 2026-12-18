// Decide what happens to a provider image after its contract runs.

export function shouldRemoveImage({ keepImages, image }) {
  return !keepImages && !image.startsWith('registry.internal/base/');
}

export async function cleanupImage(client, options) {
  if (shouldRemoveImage(options)) {
    await client.delete(`/images/${encodeURIComponent(options.image)}`);
  }
}
