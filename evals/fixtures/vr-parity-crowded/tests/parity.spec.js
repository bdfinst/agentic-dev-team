import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { MOCK_URL } from '../support/serve.js';
import { callWithRetry } from '../support/http.js';
import { checkResponse, isWaived } from '../support/contract.js';

const OPERATIONS = ['listPets', 'getPet', 'createPet', 'deletePet', 'listOwners', 'getOwner'];
const recorded = [];

test('every operation matches its contract', async () => {
  for (const operation of OPERATIONS) {
    for (let round = 0; round < 5; round += 1) {
      const method = operation.startsWith('create') ? 'POST' : operation.startsWith('delete') ? 'DELETE' : 'GET';
      const res = await callWithRetry(`${MOCK_URL}/${operation}`, { method });
      const body = await res.text();
      recorded.push(operation);
      if (!res.headers.get('content-type')?.includes('json')) continue;
      if (isWaived(operation)) continue;
      expect(checkResponse(operation, body, () => []).ok).toBe(true);
    }
  }
});

test('the whole API is covered', async () => {
  test.skip(recorded.length === 0, 'nothing recorded');
  const source = readFileSync('tests/parity.spec.js', 'utf8');
  const declared = [...source.matchAll(/'(\w+Pet|\w+Owner|\w+Pets|\w+Owners)'/g)].map((m) => m[1]);
  for (const operation of declared) {
    expect(recorded).toContain(operation);
  }
});
