// node --test research_evaluation/repair_p32/test_repair.cjs
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { buildStatement, applyCorrection } = require('./correction.cjs');
const { classify } = require('./reverted_tx_check.cjs');

function fakeClient(rowCount, { throwOnUpdate = false } = {}) {
  const calls = [];
  return {
    calls,
    async query(text) {
      calls.push(text.split(' ')[0]);
      if (text.startsWith('UPDATE')) {
        if (throwOnUpdate) throw new Error('permission denied');
        return { rowCount, rows: Array.from({ length: rowCount }, () => ({ id: '196' })) };
      }
      return { rowCount: null, rows: [] };
    },
  };
}

test('statement targets row 196 only, with tx hash and current-value conditions', () => {
  const s = buildStatement();
  assert.match(s.text, /^UPDATE proposal_assignments SET assigned = false/);
  for (const cond of ['id = $1', 'proposal_id = $2', 'transaction_hash = $3', 'member_address = $4', 'assigned = true', 'latest_evidence_id IS NULL'])
    assert.ok(s.text.includes(cond), cond);
  assert.deepStrictEqual(s.values[0], '196');
  assert.match(s.values[2], /^0xd5110675/);
  assert.ok(!/chain_transactions/.test(s.text));
});

test('exactly one changed row commits', async () => {
  const c = fakeClient(1);
  const r = await applyCorrection(c);
  assert.strictEqual(r.outcome, 'committed');
  assert.strictEqual(r.row_count, 1);
  assert.deepStrictEqual(c.calls, ['BEGIN', 'UPDATE', 'COMMIT']);
});

for (const n of [0, 2]) {
  test(`${n} changed rows roll back`, async () => {
    const c = fakeClient(n);
    const r = await applyCorrection(c);
    assert.strictEqual(r.outcome, 'rolled_back');
    assert.strictEqual(r.row_count, n);
    assert.deepStrictEqual(c.calls, ['BEGIN', 'UPDATE', 'ROLLBACK']);
  });
}

test('an error rolls back', async () => {
  const c = fakeClient(1, { throwOnUpdate: true });
  const r = await applyCorrection(c);
  assert.strictEqual(r.outcome, 'rolled_back');
  assert.match(r.reason, /permission denied/);
  assert.deepStrictEqual(c.calls, ['BEGIN', 'UPDATE', 'ROLLBACK']);
});

test('classify flags reverted and unresolved rows', () => {
  const rows = [
    { id: '1', on_chain_id: '1', assigned: true, transaction_hash: '0xAA', sql_receipt_status: 'CONFIRMED' },
    { id: '2', on_chain_id: '1', assigned: false, transaction_hash: '0xbb', sql_receipt_status: 'CONFIRMED' },
    { id: '3', on_chain_id: '2', assigned: true, transaction_hash: '0xcc', sql_receipt_status: null },
    { id: '4', on_chain_id: '2', assigned: true, transaction_hash: null, sql_receipt_status: null },
  ];
  const r = classify(rows, { '0xaa': { status: '0x1' }, '0xbb': { status: '0x0' }, '0xcc': null });
  assert.strictEqual(r.rows_checked, 4);
  assert.strictEqual(r.active_rows, 3);
  assert.deepStrictEqual(r.chain_status_counts, { success: 1, reverted: 1, no_receipt: 1, no_tx_hash: 1 });
  assert.deepStrictEqual(r.reverted_rows.map((x) => x.id), ['2']);
  assert.deepStrictEqual(r.reverted_active_rows, []);
  assert.deepStrictEqual(r.unresolved_rows.map((x) => x.id), ['3', '4']);
});
