// Check that every version of every manuscript file in the repo reads and
// writes back byte for byte.  Run from the repo root:  node studio/test_roundtrip.mjs
import { parseBlocks, serializeBlocks } from './static/markdown.js';
import { execSync } from 'node:child_process';

const run = cmd => execSync(cmd, { maxBuffer: 1e8 }).toString();
const seen = new Set();
let files = 0, bad = 0;
for (const rev of run('git rev-list --all').trim().split('\n')) {
  for (const line of run(`git ls-tree ${rev} manuscript/`).trim().split('\n')) {
    const [meta, path] = line.split('\t');
    const blob = meta.split(' ')[2];
    if (!path?.endsWith('.md') || seen.has(blob)) continue;
    seen.add(blob);
    files++;
    const text = run(`git cat-file -p ${blob}`);
    if (serializeBlocks(parseBlocks(text)) !== text) { bad++; console.log('changed on round trip:', rev.slice(0, 7), path); }
  }
}
console.log(`${files} file versions checked, ${bad} changed`);
process.exit(bad ? 1 : 0);
