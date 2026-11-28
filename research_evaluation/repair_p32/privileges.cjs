// H2: read-only record of the API role's privileges on chain_transactions (why the update was refused).
// Prints privilege names only; the role name is replaced by "<api role>".
// node research_evaluation/repair_p32/privileges.cjs <out.json>
'use strict';
const { connect, plain, writeNew } = require('./lib.cjs');
(async () => {
  const out = process.argv[2];
  if (!out) throw new Error('usage: privileges.cjs <out.json>');
  const db = await connect({ readOnly: true });
  try {
    const q = async (sql) => plain((await db.query(sql)).rows);
    const table = await q("SELECT privilege_type FROM information_schema.role_table_grants WHERE table_name = 'chain_transactions' AND grantee = current_user ORDER BY 1");
    const cols = await q("SELECT privilege_type, column_name FROM information_schema.column_privileges WHERE table_name = 'chain_transactions' AND grantee = current_user AND privilege_type = 'UPDATE' ORDER BY 2");
    const has = await q("SELECT has_table_privilege(current_user, 'public.chain_transactions', 'UPDATE') AS table_update, has_column_privilege(current_user, 'public.chain_transactions', 'receipt_status', 'UPDATE') AS receipt_status_update, has_table_privilege(current_user, 'public.proposal_assignments', 'UPDATE') AS assignments_update");
    const record = { checked_utc: new Date().toISOString(), role: '<api role from .env; name not recorded>', chain_transactions_table_privileges: table.map((r) => r.privilege_type), chain_transactions_update_columns: cols.map((r) => r.column_name), ...has[0] };
    writeNew(out, record);
    console.log(JSON.stringify(record));
  } finally {
    await db.end();
  }
})().catch((e) => { console.error(e.message); process.exitCode = 1; });
