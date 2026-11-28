'use strict';
// Test double for run_live_verifier.cjs (no RPC, no database). Writes a run folder into
// LIVE_VERIFIER_OUT_DIR the way the real runner does, with one proposal that reused an anchor from
// VERIFIER_SCAN_ANCHOR_DIR (created here with created_at = now - 3600 s on first use).
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const out = process.env.LIVE_VERIFIER_OUT_DIR, anchors = process.env.VERIFIER_SCAN_ANCHOR_DIR;
const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z') + '_' + process.hrtime.bigint().toString().slice(-6);
const dir = path.join(out, `run_${stamp}_depth12`);
fs.mkdirSync(dir, { recursive: true });
const contract = '0x' + 'ab'.repeat(20);
const aDir = path.join(anchors, `1212_${contract}_1`);
fs.mkdirSync(aDir, { recursive: true });
const aFile = path.join(aDir, `${'100'.padStart(20, '0')}.json`);
if (!fs.existsSync(aFile)) fs.writeFileSync(aFile, JSON.stringify({ version: 1, anchor_block: '100', created_at: new Date(Date.now() - 3600e3).toISOString() }));
const sha = crypto.createHash('sha256').update(fs.readFileSync(aFile)).digest('hex');
const observed = new Date().toISOString();
const reports = [
  { status: 'verified', proposal_id: 'onchain-1', on_chain_id: '1', chain_id: '1212', contract, observed_at: observed, block_number: '130',
    event_scan: { status: 'complete', scan_mode: process.env.VERIFIER_SCAN_MODE, anchor: { status: 'used', block: '100', file_sha256: sha }, anchor_written: { block: '130' } } },
  { status: 'unverified', proposal_id: 'draft', on_chain_id: null },
];
fs.writeFileSync(path.join(dir, 'verifier_reports.json'), JSON.stringify(reports));
fs.writeFileSync(path.join(dir, 'verifier_results.csv'),
  'proposal_id,on_chain_id,status,staleness_blocks,duration_ms\nonchain-1,1,verified,12,1500\ndraft,,unverified,,\n');
fs.writeFileSync(path.join(dir, 'env_seen.json'), JSON.stringify({ mode: process.env.VERIFIER_SCAN_MODE, anchors: !!anchors }));
