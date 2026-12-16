import { readFile } from 'node:fs/promises';
import { connect } from './client.js';
import { cleanupImage } from './images.js';
import { runContract } from './runner.js';

const config = JSON.parse(await readFile(process.env.CONFIG_PATH, 'utf8'));
const client = connect(config.engineUrl);
const controller = new AbortController();
process.once('SIGINT', () => controller.abort(new Error('interrupted')));
process.once('SIGTERM', () => controller.abort(new Error('terminated')));

let failed = 0;
for (const path of process.argv.slice(2)) {
  const contract = JSON.parse(await readFile(path, 'utf8'));
  const result = await runContract(client, contract, { signal: controller.signal });
  await cleanupImage(client, { keepImages: config.keepImages, image: contract.image });
  console.log(`${result.passed ? 'PASS' : 'FAIL'} ${result.id}`);
  failed += result.passed ? 0 : 1;
}
process.exitCode = failed ? 1 : 0;
