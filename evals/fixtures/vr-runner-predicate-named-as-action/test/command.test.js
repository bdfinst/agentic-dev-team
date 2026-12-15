import assert from 'node:assert/strict';
import { test } from 'node:test';
import { platformCommand } from '../src/command.js';

test('posix platforms run the script with sh', () => {
  assert.deepEqual(platformCommand('linux', 'run.sh'), ['/bin/sh', '-c', 'run.sh']);
});

test('windows runs the script with cmd', () => {
  assert.deepEqual(platformCommand('win32', 'run.cmd'), ['cmd.exe', '/d', '/s', '/c', 'run.cmd']);
});
