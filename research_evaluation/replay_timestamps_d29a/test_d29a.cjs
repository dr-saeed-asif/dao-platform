// node --test research_evaluation/replay_timestamps_d29a/test_d29a.cjs
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { plan, sql } = require('./restore_plan.cjs');

const W = ['2026-11-28T12:14:31.000Z', '2026-11-28T12:30:03.000Z'];
const row = (id, extra = {}) => ({ id, proposal_id: 'p', member_address: `0x${id}`, assigned: true, transaction_hash: `0xt${id}`,
  effective_from: '2026-11-28T12:20:00.000Z', updated_at: '2026-11-28T12:20:00.000Z', ...extra });

test('restores only rows rewritten in the replay window that still match the capture', () => {
  const current = [row('1'), row('2', { effective_from: '2026-10-18T15:47:07.682Z' }), row('3'), row('4', { transaction_hash: '0xother' })];
  const previous = [row('1', { effective_from: '2026-10-09T05:52:34.000Z', updated_at: '2026-10-09T05:52:34.000Z' }), row('2'), row('4')];
  const p = plan(current, previous, W);
  assert.deepStrictEqual(p.restore.map((r) => [r.id, r.restore_effective_from]), [['1', '2026-10-09T05:52:34.000Z']]);
  assert.deepStrictEqual(p.skipped, [
    { id: '2', reason: 'effective_from not in the replay window' },
    { id: '3', reason: 'row not in the pre-replay capture' },
    { id: '4', reason: 'differs from the capture in transaction_hash' },
  ]);
});

test('every generated UPDATE is conditioned on identity and current values, inside one transaction', () => {
  const p = plan([row('1')], [row('1', { effective_from: '2026-10-09T05:52:34.000Z', updated_at: "2026-10-09T05:52:34.000Z" })], W);
  const text = sql(p.restore);
  assert.match(text, /^-- D29a/);
  assert.match(text, /\nBEGIN;\n/);
  assert.match(text, /\nCOMMIT;\n$/);
  const update = text.split('\n').find((l) => l.startsWith('UPDATE'));
  for (const c of ["id = '1'", "proposal_id = 'p'", "member_address = '0x1'", "transaction_hash = '0xt1'",
    "effective_from = '2026-11-28T12:20:00.000Z'", "updated_at = '2026-11-28T12:20:00.000Z'"]) assert.ok(update.includes(c), c);
  assert.ok(update.includes("SET effective_from = '2026-10-09T05:52:34.000Z'"));
  assert.match(text, /expected row count is 1/);
});

test('quotes are escaped', () => {
  const p = plan([row("o'1")], [row("o'1", { effective_from: 'x' })], W);
  assert.ok(sql(p.restore).includes("id = 'o''1'"));
});
