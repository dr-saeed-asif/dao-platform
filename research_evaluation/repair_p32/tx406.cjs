// H2 (D29b): mark chain_transactions row 406 as failed (receipt_status REVERTED), matching its on-chain
// receipt (status 0x0). Approval TX_406_CORRECTION = yes, session-4 brief.
//   node research_evaluation/repair_p32/tx406.cjs capture <out.json>   read-only state of row 406 + constraint
//   node research_evaluation/repair_p32/tx406.cjs apply <out.json>     the single conditioned UPDATE, one transaction
'use strict';
const { PROPOSAL_ID, TX_HASH } = require('./lib.cjs');

const ROW = { id: '406', transaction_hash: TX_HASH, proposal_id: PROPOSAL_ID, receipt_status: 'CONFIRMED',
  operation: 'ASSIGN_MEMBERS', block_number: '19347983', gas_used: '27210' };

function buildStatement() {
  return {
    text:
      "UPDATE chain_transactions SET receipt_status = 'REVERTED', updated_at = now() " +
      'WHERE id = $1 AND transaction_hash = $2 AND proposal_id = $3 AND receipt_status = $4 ' +
      'AND operation = $5 AND block_number = $6 AND gas_used = $7 ' +
      'RETURNING id, transaction_hash, proposal_id, receipt_status, operation, block_number, gas_used, updated_at',
    values: [ROW.id, ROW.transaction_hash, ROW.proposal_id, ROW.receipt_status, ROW.operation, ROW.block_number, ROW.gas_used],
  };
}

async function apply(client) {
  const stmt = buildStatement();
  await client.query('BEGIN');
  try {
    const r = await client.query(stmt.text, stmt.values);
    if (r.rowCount !== 1) {
      await client.query('ROLLBACK');
      return { statement: stmt, row_count: r.rowCount, outcome: 'rolled_back', reason: `expected exactly 1 changed row, got ${r.rowCount}` };
    }
    await client.query('COMMIT');
    return { statement: stmt, row_count: 1, outcome: 'committed', returned: r.rows };
  } catch (e) {
    await client.query('ROLLBACK');
    return { statement: stmt, row_count: null, outcome: 'rolled_back', reason: e.message };
  }
}

module.exports = { ROW, buildStatement, apply };

if (require.main === module) {
  const { connect, plain, rpc, scrub, writeNew } = require('./lib.cjs');
  (async () => {
    const [mode, out] = process.argv.slice(2);
    if (!['capture', 'apply'].includes(mode) || !out) throw new Error('usage: tx406.cjs capture|apply <out.json>');
    const db = await connect({ readOnly: mode === 'capture' });
    try {
      if (mode === 'capture') {
        const rows = plain((await db.query('SELECT * FROM chain_transactions WHERE id = 406 OR proposal_id = $1 ORDER BY id', [PROPOSAL_ID])).rows);
        const constraint = plain((await db.query("SELECT conname, pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conname = 'chain_transactions_receipt_status_ck'")).rows);
        const receipt = await rpc('eth_getTransactionReceipt', [TX_HASH]);
        const state = { captured_utc: new Date().toISOString(), row_406: rows.find((r) => String(r.id) === '406') ?? null,
          chain_transactions_proposal_32: rows, receipt_status_constraint: constraint,
          chain_receipt: receipt && { status: receipt.status, blockNumber: receipt.blockNumber, gasUsed: receipt.gasUsed, logs: receipt.logs.length } };
        writeNew(out, state);
        console.log(`saved ${out}: row 406 receipt_status=${state.row_406?.receipt_status}, chain receipt status=${state.chain_receipt?.status}`);
      } else {
        const started = new Date().toISOString();
        const res = await apply(db);
        const record = scrub(plain({ started_utc: started, finished_utc: new Date().toISOString(), ...res }));
        writeNew(out, record);
        console.log(`${record.outcome}, row_count=${record.row_count}${record.reason ? ', ' + record.reason : ''}`);
        if (record.outcome !== 'committed') process.exitCode = 2;
      }
    } finally {
      await db.end();
    }
  })().catch((e) => { console.error(e.message); process.exitCode = 1; });
}
