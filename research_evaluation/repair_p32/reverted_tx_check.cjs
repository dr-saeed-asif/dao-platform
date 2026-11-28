// G1: check every proposal_assignments row against the on-chain receipt of its transaction.
// Read-only DB session; receipts come from the configured RPC endpoint (never printed).
// node research_evaluation/repair_p32/reverted_tx_check.cjs <out.json>
'use strict';
const { connect, plain, rpc, writeNew } = require('./lib.cjs');

const QUERY =
  'SELECT pa.id, pa.proposal_id, p.on_chain_id, pa.member_address, pa.assigned, pa.transaction_hash, ' +
  'ct.receipt_status AS sql_receipt_status ' +
  'FROM proposal_assignments pa JOIN proposals p ON p.id = pa.proposal_id ' +
  'LEFT JOIN chain_transactions ct ON ct.transaction_hash = pa.transaction_hash ' +
  'ORDER BY pa.id';

// receipts: { [txHash]: receipt | null }. Pure, so it can be tested without a chain.
function classify(rows, receipts) {
  const out = rows.map((r) => {
    const tx = r.transaction_hash;
    const rc = tx ? receipts[tx.toLowerCase()] : undefined;
    const chain_status = !tx ? 'no_tx_hash' : rc == null ? 'no_receipt' : rc.status === '0x1' ? 'success' : rc.status === '0x0' ? 'reverted' : `other:${rc.status}`;
    return { ...r, chain_status };
  });
  const by = (f) => out.filter(f).map((r) => ({ id: String(r.id), on_chain_id: r.on_chain_id, assigned: r.assigned, transaction_hash: r.transaction_hash, sql_receipt_status: r.sql_receipt_status }));
  return {
    rows_checked: out.length,
    active_rows: out.filter((r) => r.assigned).length,
    distinct_transactions: new Set(out.map((r) => r.transaction_hash).filter(Boolean)).size,
    chain_status_counts: out.reduce((a, r) => ((a[r.chain_status] = (a[r.chain_status] || 0) + 1), a), {}),
    reverted_rows: by((r) => r.chain_status === 'reverted'),
    reverted_active_rows: by((r) => r.chain_status === 'reverted' && r.assigned),
    unresolved_rows: by((r) => r.chain_status === 'no_receipt' || r.chain_status === 'no_tx_hash' || r.chain_status.startsWith('other')),
  };
}

module.exports = { QUERY, classify };

if (require.main === module) {
  (async () => {
    const out = process.argv[2];
    if (!out) throw new Error('usage: reverted_tx_check.cjs <out.json>');
    const db = await connect({ readOnly: true });
    let rows;
    try {
      rows = plain((await db.query(QUERY)).rows);
    } finally {
      await db.end();
    }
    const receipts = {};
    for (const tx of new Set(rows.map((r) => r.transaction_hash).filter(Boolean))) {
      const rc = await rpc('eth_getTransactionReceipt', [tx]);
      receipts[tx.toLowerCase()] = rc && { status: rc.status, blockNumber: rc.blockNumber, logs: rc.logs.length };
    }
    const result = classify(rows, receipts);
    writeNew(out, { checked_utc: new Date().toISOString(), query: QUERY, receipts, ...result });
    console.log(JSON.stringify({ rows_checked: result.rows_checked, active_rows: result.active_rows, distinct_transactions: result.distinct_transactions, chain_status_counts: result.chain_status_counts, reverted_rows: result.reverted_rows.map((r) => `${r.id}${r.assigned ? '(active)' : '(inactive)'}`), unresolved: result.unresolved_rows.length }));
  })().catch((e) => {
    console.error(e.message);
    process.exitCode = 1;
  });
}
