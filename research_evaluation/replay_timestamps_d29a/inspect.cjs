// D29a: read-only inspection of the timestamps the G2 replay (2026-11-28 12:14:31-12:30:02 UTC) rewrote.
// node research_evaluation/replay_timestamps_d29a/inspect.cjs <out.json>
'use strict';
const { connect, plain, writeNew } = require('../repair_p32/lib.cjs');

const FROM = '2026-11-28T12:14:31Z';
const TO = '2026-11-28T12:30:03Z';

(async () => {
  const out = process.argv[2];
  if (!out) throw new Error('usage: inspect.cjs <out.json>');
  const db = await connect({ readOnly: true });
  try {
    const q = async (sql, params = []) => plain((await db.query(sql, params)).rows);
    const proposal2 = await q("SELECT id, on_chain_id, status, cancelled_at, updated_at FROM proposals WHERE on_chain_id = '2'");
    const cancelEvent = await q(
      "SELECT e.event_name, e.transaction_hash, e.block_number, e.block_timestamp, e.canonical FROM governance_events e JOIN proposals p ON p.chain_id = e.chain_id AND p.contract_address = e.contract_address AND p.on_chain_id = e.proposal_id WHERE p.on_chain_id = '2' AND e.event_name = 'ProposalCancelled'");
    const assignmentsInWindow = await q(
      `SELECT p.on_chain_id, count(*)::int AS rows, sum(CASE WHEN a.assigned THEN 1 ELSE 0 END)::int AS active,
              min(a.effective_from) AS min_effective_from, max(a.effective_from) AS max_effective_from
         FROM proposal_assignments a JOIN proposals p ON p.id = a.proposal_id
        WHERE a.effective_from >= $1 AND a.effective_from < $2 GROUP BY p.on_chain_id ORDER BY p.on_chain_id::int`, [FROM, TO]);
    const totals = await q(
      `SELECT count(*)::int AS all_rows,
              sum(CASE WHEN effective_from >= $1 AND effective_from < $2 THEN 1 ELSE 0 END)::int AS rows_in_replay_window,
              sum(CASE WHEN updated_at >= $1 AND updated_at < $2 THEN 1 ELSE 0 END)::int AS updated_in_replay_window
         FROM proposal_assignments`, [FROM, TO]);
    const votesInWindow = await q('SELECT count(*)::int AS n FROM votes WHERE created_at >= $1 AND created_at < $2', [FROM, TO]);
    const txInWindow = await q('SELECT count(*)::int AS created, (SELECT count(*)::int FROM chain_transactions WHERE updated_at >= $1 AND updated_at < $2) AS updated FROM chain_transactions WHERE created_at >= $1 AND created_at < $2', [FROM, TO]);
    const record = { inspected_utc: new Date().toISOString(), replay_window_utc: [FROM, TO], proposal2, cancelEvent, assignment_totals: totals[0], assignmentsInWindow, votes_created_in_window: votesInWindow[0].n, chain_transactions_in_window: txInWindow[0] };
    writeNew(out, record);
    console.log(JSON.stringify({ proposal2, cancelEvent, totals: totals[0], byProposal: assignmentsInWindow.length, votes: votesInWindow[0].n, tx: txInWindow[0] }, null, 1));
  } finally {
    await db.end();
  }
})().catch((e) => { console.error(e.message); process.exitCode = 1; });
