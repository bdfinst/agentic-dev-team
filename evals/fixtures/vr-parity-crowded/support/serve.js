import { createServer } from 'node:http';
import { execFileSync } from 'node:child_process';

export const MOCK_URL = 'http://localhost:4010';

execFileSync('docker', ['run', '-d', '--name', 'provider-mock', '-p', '4010:4010', 'provider-mock:latest']);

process.on('SIGINT', () => {
  execFileSync('docker', ['rm', '-f', 'provider-mock']);
  process.exit(0);
});

createServer((req, res) => {
  res.end('<html><body>front end</body></html>');
}).listen(4173);
