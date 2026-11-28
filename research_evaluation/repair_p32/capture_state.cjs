// Save the DB rows behind proposal 32 (read-only session).
// node research_evaluation/repair_p32/capture_state.cjs <out.json>
'use strict';
const { PROPOSAL_ID, connect, plain, writeNew } = require('./lib.cjs');

(async () => {
  const out = process.argv[2];
  if (!out) throw new Error('usage: capture_state.cjs <out.json>');
  const db = await connect({ readOnly: true });
  try {
    const q = (sql) => db.query(sql, [PROPOSAL_ID]).then((r) => plain(r.rows));
    const state = {
      captured_utc: new Date().toISOString(),
      proposal_id: PROPOSAL_ID,
      proposal_assignments: await q(
        'SELECT * FROM proposal_assignments WHERE proposal_id = $1 ORDER BY id',
      ),
      chain_transactions: await q(
        'SELECT * FROM chain_transactions WHERE proposal_id = $1 ORDER BY id',
      ),
      active_assignment_count: Number(
        (await q('SELECT count(*)::int AS n FROM proposal_assignments WHERE proposal_id = $1 AND assigned = true'))[0].n,
      ),
    };
    writeNew(out, state);
    console.log(
      `saved ${out}: ${state.proposal_assignments.length} assignment rows, ${state.active_assignment_count} active`,
    );
  } finally {
    await db.end();
  }
})().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
