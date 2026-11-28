// node --test research_evaluation/anchor_age_h4/test_h4.cjs   (no RPC, no database)
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path'), crypto = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { copyTree, inventory } = require('./run_h4.cjs');
const { ages, digest } = require('../live_verifier_incremental_t8/anchor_ages.cjs');

function anchorTree(root) {
  const d = path.join(root, '1212_0xab_1');
  fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(d, `${'100'.padStart(20, '0')}.json`), JSON.stringify({ anchor_block: '100', created_at: '2026-11-27T12:00:00.000Z' }));
  fs.writeFileSync(path.join(d, `${'200'.padStart(20, '0')}.json`), JSON.stringify({ anchor_block: '200', created_at: '2026-11-28T12:00:00.000Z' }));
  return d;
}

test('copyTree copies every file and never overwrites; inventory names the newest anchor per proposal', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'h4-'));
  anchorTree(path.join(tmp, 'src'));
  assert.strictEqual(copyTree(path.join(tmp, 'src'), path.join(tmp, 'dst')), 2);
  assert.throws(() => copyTree(path.join(tmp, 'src'), path.join(tmp, 'dst')), /EEXIST/);
  assert.deepStrictEqual(inventory(path.join(tmp, 'dst')), [{ proposal: '1212_0xab_1', files: 2, newest_block: '200', newest_created_at: '2026-11-28T12:00:00.000Z' }]);
});

test('anchor ages: used anchor age in seconds and blocks, sha check, rejected and none rows kept', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'h4-'));
  const d = anchorTree(tmp);
  const sha = crypto.createHash('sha256').update(fs.readFileSync(path.join(d, `${'200'.padStart(20, '0')}.json`))).digest('hex');
  const rows = ages([
    { proposal_id: 'a', on_chain_id: '1', chain_id: '1212', contract: '0xAB', status: 'verified', block_number: '260', observed_at: '2026-11-29T12:00:00.000Z',
      event_scan: { anchor: { status: 'used', block: '200', file_sha256: sha } } },
    { proposal_id: 'b', on_chain_id: '2', chain_id: '1212', contract: '0xab', status: 'unverified', block_number: '260', observed_at: '2026-11-29T12:00:00.000Z',
      event_scan: { anchor: { status: 'rejected', block: '150', reason: 'Anchor block hash is no longer canonical.' } } },
    { proposal_id: 'c', on_chain_id: '3', status: 'verified', event_scan: { anchor: { status: 'none', reason: 'No stored anchor for this proposal.' } } },
    { proposal_id: 'draft', on_chain_id: null, status: 'unverified' },
  ], tmp);
  assert.strictEqual(rows.length, 3);
  assert.deepStrictEqual([rows[0].age_blocks, rows[0].age_s, rows[0].anchor_file_sha256_matches], ['60', '86400.0', 'true']);
  assert.strictEqual(rows[1].anchor_status, 'rejected');
  assert.strictEqual(rows[1].age_s, '');                  // file 150 does not exist: no age invented
  const dg = digest(rows);
  assert.deepStrictEqual(dg.anchor_status_counts, { used: 1, rejected: 1, none: 1 });
  assert.deepStrictEqual(dg.rejected, [{ on_chain_id: '2', reason: 'Anchor block hash is no longer canonical.' }]);
  assert.strictEqual(dg.age_s_median, 86400);
});

test('run_h4 end to end with a fake runner: copy used, source untouched, result recorded', () => {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'h4-'));
  const src = path.join(tmpRoot, 'src');
  anchorTree(src);
  const before = fs.readdirSync(path.join(src, '1212_0xab_1'));
  const label = 'h4_test';
  const outRoot = path.join(tmpRoot, 'out');
  const testArgs = ['--out-root', outRoot, '--states-json', JSON.stringify([path.join(tmpRoot, 'no_state.json')])];
  const fake = path.join(__dirname, '..', 'live_verifier_incremental_t8', 'fake_runner_for_tests.cjs');
  {
    const out = execFileSync(process.execPath, [path.join(__dirname, 'run_h4.cjs'), label, src, '--command-json', JSON.stringify([process.execPath, fake]), ...testArgs], { encoding: 'utf8' });
    const r = JSON.parse(fs.readFileSync(path.join(outRoot, label, 'h4_result.json'), 'utf8'));
    assert.strictEqual(r.exit_code, 0);
    assert.strictEqual(r.files_copied, 2);
    assert.ok(r.run_dir.startsWith('runs/run_'));
    assert.strictEqual(r.anchors.used_n, 1);
    assert.deepStrictEqual(fs.readdirSync(path.join(src, '1212_0xab_1')), before);      // fake writes only into the copy
    assert.ok(fs.existsSync(path.join(outRoot, label, 'anchors_copy', '1212_' + '0x' + 'ab'.repeat(20) + '_1')));
    assert.match(out, /"exit_code":0/);
    assert.throws(() => execFileSync(process.execPath, [path.join(__dirname, 'run_h4.cjs'), label, src, ...testArgs], { stdio: 'pipe' }), /exists; use a new label/);
  }
});
