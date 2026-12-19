import assert from 'node:assert/strict';
import { test } from 'node:test';
import { removeImageAfterRun } from '../src/images.js';

test('provider images are removed unless kept', () => {
  assert.equal(removeImageAfterRun({ keepImages: false, image: 'acme/provider:1' }), true);
  assert.equal(removeImageAfterRun({ keepImages: true, image: 'acme/provider:1' }), false);
});

test('shared base images are never removed', () => {
  assert.equal(removeImageAfterRun({ keepImages: false, image: 'registry.internal/base/node:22' }), false);
});
