// G2: snapshot every proposal's verifier-compared fields (read-only DB session).
// node research_evaluation/replay_backfill_g2/snapshot.cjs <out.json>
'use strict';
const { connect, plain, writeNew } = require('../repair_p32/lib.cjs');

// The SQL side of every comparison the verifier makes (blockchain-verification.service.ts),
// plus the indexer checkpoint it pins to.
const COMPARED = [
  'status', 'on_chain_id', 'metadata_hash', 'metadata_uri', 'starts_at', 'ends_at',
  'finalized_at', 'winning_option', 'tied', 'total_votes',
  'votes_count', 'active_assignments', 'canonical_events', 'option_vote_counts',
];

const QUERY = `
SELECT p.*,
  (SELECT count(*)::int FROM votes v WHERE v.proposal_id = p.id) AS votes_count,
  (SELECT count(*)::int FROM proposal_assignments a WHERE a.proposal_id = p.id AND a.assigned = true) AS active_assignments,
  (SELECT count(*)::int FROM governance_events e WHERE e.chain_id = p.chain_id AND e.contract_address = p.contract_address
     AND e.proposal_id = p.on_chain_id AND e.canonical = true) AS canonical_events,
  (SELECT coalesce(json_object_agg(o.option_index, o.n ORDER BY o.option_index), '{}'::json)
     FROM (SELECT option_index, count(*)::int AS n FROM votes v WHERE v.proposal_id = p.id GROUP BY option_index) o) AS option_vote_counts
FROM proposals p ORDER BY p.on_chain_id NULLS LAST, p.id`;

async function snapshot(db) {
  const proposals = plain((await db.query(QUERY)).rows);
  const checkpoints = plain((await db.query('SELECT * FROM indexer_checkpoints ORDER BY indexer_name')).rows);
  const assignment196 = plain((await db.query("SELECT id, assigned, updated_at FROM proposal_assignments WHERE id = 196")).rows);
  return { taken_utc: new Date().toISOString(), compared_fields: COMPARED, proposals, indexer_checkpoints: checkpoints, assignment_196: assignment196 };
}

module.exports = { COMPARED, QUERY, snapshot };

if (require.main === module) {
  (async () => {
    const out = process.argv[2];
    if (!out) throw new Error('usage: snapshot.cjs <out.json>');
    const db = await connect({ readOnly: true });
    try {
      const s = await snapshot(db);
      writeNew(out, s);
      const fin = s.proposals.filter((p) => p.finalized_at);
      console.log(`saved ${out}: ${s.proposals.length} proposals; finalized ${fin.map((p) => `${p.on_chain_id}:${p.winning_option}/${p.tied}`).join(' ')}`);
    } finally {
      await db.end();
    }
  })().catch((e) => {
    console.error(e.message);
    process.exitCode = 1;
  });
}
