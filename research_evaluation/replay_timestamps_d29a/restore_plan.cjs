// D29a: write (never execute) the SQL that would restore the assignment times the G2 replay rewrote,
// from the pre-replay capture research_evaluation/experiment_1_m4/run-01/sql_evidence.local.json.
// Read-only DB session. Each UPDATE is conditioned on id, proposal, member, transaction hash and the
// current (replay-time) values, so it changes nothing if the row moved on.
// node research_evaluation/replay_timestamps_d29a/restore_plan.cjs <out-dir>
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { ROOT, connect, plain, writeNew } = require('../repair_p32/lib.cjs');

const SOURCE = path.join(ROOT, 'research_evaluation/experiment_1_m4/run-01/sql_evidence.local.json');
const lit = (v) => `'${String(v).replace(/'/g, "''")}'`;

// Pure: rows to restore, rows skipped and why.
function plan(current, previous, window) {
  const prev = new Map(previous.map((r) => [String(r.id), r]));
  const restore = [], skipped = [];
  for (const r of current) {
    const p = prev.get(String(r.id));
    const inWindow = r.effective_from >= window[0] && r.effective_from < window[1];
    if (!inWindow) { skipped.push({ id: String(r.id), reason: 'effective_from not in the replay window' }); continue; }
    if (!p) { skipped.push({ id: String(r.id), reason: 'row not in the pre-replay capture' }); continue; }
    const same = ['proposal_id', 'member_address', 'transaction_hash', 'assigned'].filter((k) => String(p[k]) !== String(r[k]));
    if (same.length) { skipped.push({ id: String(r.id), reason: `differs from the capture in ${same.join(', ')}` }); continue; }
    restore.push({ id: String(r.id), proposal_id: r.proposal_id, member_address: r.member_address, transaction_hash: r.transaction_hash,
      current_effective_from: r.effective_from, current_updated_at: r.updated_at,
      restore_effective_from: p.effective_from, restore_updated_at: p.updated_at });
  }
  return { restore, skipped };
}

function sql(restore) {
  const lines = ['-- D29a: restore assignment times rewritten by the 2026-11-28 G2 replay. NOT EXECUTED by the agent.',
    '-- Run as one transaction; the expected row count is ' + restore.length + '. Roll back on any other count.', 'BEGIN;'];
  for (const r of restore)
    lines.push(`UPDATE proposal_assignments SET effective_from = ${lit(r.restore_effective_from)}, updated_at = ${lit(r.restore_updated_at)} ` +
      `WHERE id = ${lit(r.id)} AND proposal_id = ${lit(r.proposal_id)} AND member_address = ${lit(r.member_address)} ` +
      `AND transaction_hash = ${lit(r.transaction_hash)} AND effective_from = ${lit(r.current_effective_from)} AND updated_at = ${lit(r.current_updated_at)};`);
  lines.push('-- check: SELECT count(*) FROM proposal_assignments WHERE effective_from >= \'2026-11-28T12:14:31Z\' AND effective_from < \'2026-11-28T12:30:03Z\';  -- expect 0', 'COMMIT;', '');
  return lines.join('\n');
}

module.exports = { plan, sql };

if (require.main === module) {
  (async () => {
    const out = process.argv[2];
    if (!out) throw new Error('usage: restore_plan.cjs <out-dir>');
    const previous = JSON.parse(fs.readFileSync(SOURCE, 'utf8').replace(/^﻿/, '')).assignments;
    const db = await connect({ readOnly: true });
    let current;
    try {
      current = plain((await db.query('SELECT id, proposal_id, member_address, assigned, transaction_hash, effective_from, updated_at FROM proposal_assignments ORDER BY id')).rows);
    } finally {
      await db.end();
    }
    const window = ['2026-11-28T12:14:31.000Z', '2026-11-28T12:30:03.000Z'];
    const p = plan(current, previous, window);
    writeNew(path.join(out, 'restore_assignments.sql'), sql(p.restore));
    writeNew(path.join(out, 'restore_plan.json'), { generated_utc: new Date().toISOString(), source: path.relative(ROOT, SOURCE).replace(/\\/g, '/'),
      source_sha256: require('node:crypto').createHash('sha256').update(fs.readFileSync(SOURCE)).digest('hex'), replay_window_utc: window,
      rows_current: current.length, rows_in_capture: previous.length, restore_n: p.restore.length, skipped: p.skipped });
    console.log(`restore ${p.restore.length}, skipped ${p.skipped.length}: ${JSON.stringify(p.skipped.map((s) => s.reason).reduce((a, r) => ((a[r] = (a[r] || 0) + 1), a), {}))}`);
  })().catch((e) => { console.error(e.message); process.exitCode = 1; });
}
