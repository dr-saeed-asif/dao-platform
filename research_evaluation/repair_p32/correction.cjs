// G1: the approved single-row correction (PROPOSAL_32_TARGETED_CORRECTION, option a, row 196 only).
// One transaction. Commits only if exactly one row changed; otherwise rolls back.
// node research_evaluation/repair_p32/correction.cjs <out.json>
'use strict';
const { PROPOSAL_ID, ROW_ID, TX_HASH, MEMBER } = require('./lib.cjs');

// Every current value of row 196 that the correction relies on is a WHERE condition,
// so the statement changes nothing if the row is not exactly as captured.
function buildStatement() {
  return {
    text:
      'UPDATE proposal_assignments SET assigned = false, updated_at = now() ' +
      'WHERE id = $1 AND proposal_id = $2 AND transaction_hash = $3 AND member_address = $4 ' +
      'AND assigned = true AND latest_evidence_id IS NULL ' +
      'RETURNING id, proposal_id, member_address, assigned, transaction_hash, latest_evidence_id, updated_at',
    values: [ROW_ID, PROPOSAL_ID, TX_HASH, MEMBER],
  };
}

async function applyCorrection(client) {
  const stmt = buildStatement();
  await client.query('BEGIN');
  try {
    const r = await client.query(stmt.text, stmt.values);
    if (r.rowCount !== 1) {
      await client.query('ROLLBACK');
      return {
        statement: stmt,
        row_count: r.rowCount,
        outcome: 'rolled_back',
        reason: `expected exactly 1 changed row, got ${r.rowCount}`,
      };
    }
    await client.query('COMMIT');
    return { statement: stmt, row_count: 1, outcome: 'committed', returned: r.rows };
  } catch (e) {
    await client.query('ROLLBACK');
    return { statement: stmt, row_count: null, outcome: 'rolled_back', reason: e.message };
  }
}

module.exports = { buildStatement, applyCorrection };

if (require.main === module) {
  const { connect, plain, scrub, writeNew } = require('./lib.cjs');
  (async () => {
    const out = process.argv[2];
    if (!out) throw new Error('usage: correction.cjs <out.json>');
    const db = await connect({ readOnly: false });
    try {
      const started = new Date().toISOString();
      const res = await applyCorrection(db);
      const record = scrub(plain({ started_utc: started, finished_utc: new Date().toISOString(), ...res }));
      writeNew(out, record);
      console.log(`${record.outcome}, row_count=${record.row_count}${record.reason ? ', ' + record.reason : ''}`);
      if (record.outcome !== 'committed') process.exitCode = 2;
    } finally {
      await db.end();
    }
  })().catch((e) => {
    console.error(e.message);
    process.exitCode = 1;
  });
}
