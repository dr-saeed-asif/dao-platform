// Print the indexer checkpoints (read-only), to follow the replay's progress.
// node research_evaluation/replay_backfill_g2/checkpoint.cjs
'use strict';
const { connect } = require('../repair_p32/lib.cjs');
(async () => {
  const db = await connect({ readOnly: true });
  try {
    const r = await db.query('SELECT indexer_name, processed_block_number, updated_at FROM indexer_checkpoints ORDER BY indexer_name');
    console.log(new Date().toISOString(), r.rows.map((x) => `${x.indexer_name}=${x.processed_block_number}`).join(' '));
  } finally {
    await db.end();
  }
})().catch((e) => { console.error(e.message); process.exitCode = 1; });
