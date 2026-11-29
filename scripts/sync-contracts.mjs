#!/usr/bin/env node
// Copies the shared HTTP contract from the server repository into ./contracts, then regenerates
// src/api/schema.d.ts. Run after every server contract change.
// Usage: node scripts/sync-contracts.mjs [path/to/MobiClues/contracts]
// Default source: $MOBICLUES_CONTRACTS, else ../MobiClues/MobiClues/contracts next to this repo.
import { execSync } from 'node:child_process';
import { cpSync, existsSync, rmSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const source = resolve(process.argv[2] ?? process.env.MOBICLUES_CONTRACTS ?? join(root, '..', 'MobiClues', 'MobiClues', 'contracts'));

if (!existsSync(join(source, 'openapi.yaml'))) {
  console.error(`No openapi.yaml in ${source}. Pass the contracts folder as an argument or set MOBICLUES_CONTRACTS.`);
  process.exit(1);
}

const target = join(root, 'contracts');
rmSync(join(target, 'fixtures'), { recursive: true, force: true });
for (const name of ['openapi.yaml', 'pii_patterns.json', 'CHANGELOG.md', 'fixtures']) {
  cpSync(join(source, name), join(target, name), { recursive: true });
}
console.log(`Copied contracts from ${source}`);
execSync('npm run gen:api', { cwd: root, stdio: 'inherit' });
