#!/usr/bin/env node
import { execSync } from 'node:child_process';
import { appendFileSync } from 'node:fs';

const base = process.argv[2] || process.env.STRYKER_BASE || 'origin/main';

function gitLines(cmd) {
  try {
    return execSync(cmd, { encoding: 'utf8' })
      .trim()
      .split('\n')
      .filter(Boolean);
  } catch {
    return [];
  }
}

const changed = gitLines(`git diff --name-only ${base}...HEAD`);
const prod = changed.filter(
  (f) =>
    f.startsWith('src/') &&
    /\.(ts|tsx)$/.test(f) &&
    !/\.(test|spec)\.(ts|tsx)$/.test(f) &&
    !f.includes('.d.ts')
);

const inScope = prod.filter(
  (f) => f.startsWith('src/lib/') || f.startsWith('src/services/')
);

if (inScope.length === 0) {
  console.log('STRYKER_RUN=false');
  process.exit(0);
}

console.log('STRYKER_RUN=true');
console.log('STRYKER_MUTATE=' + inScope.join(','));
if (process.env.GITHUB_OUTPUT) {
  appendFileSync(process.env.GITHUB_OUTPUT, `run=true\nmutate=${inScope.join(',')}\n`);
}
