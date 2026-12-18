import assert from 'node:assert/strict';
import { test } from 'node:test';
import { shouldRemoveImage } from '../src/images.js';

test('provider images are removed unless kept', () => {
  assert.equal(shouldRemoveImage({ keepImages: false, image: 'acme/provider:1' }), true);
  assert.equal(shouldRemoveImage({ keepImages: true, image: 'acme/provider:1' }), false);
});

test('shared base images are never removed', () => {
  assert.equal(shouldRemoveImage({ keepImages: false, image: 'registry.internal/base/node:22' }), false);
});
