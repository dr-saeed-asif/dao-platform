// G2: run the approved governance replay (GOVERNANCE_REPLAY_BACKFILL) on the dev API only.
// POST /proposals/sync/governance {"full":true} as the configured DAO admin wallet.
// node research_evaluation/replay_backfill_g2/replay.cjs <out.json>
'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { ROOT, scrub, writeNew } = require('../repair_p32/lib.cjs');

function guard(env) {
  if (env.NODE_ENV === 'production') throw new Error('refusing: NODE_ENV=production');
  if (String(env.DEV_AUTH_BYPASS_ENABLED).toLowerCase() !== 'true') throw new Error('refusing: DEV_AUTH_BYPASS_ENABLED is not true (not the dev API)');
  if (!env.DAO_ADMIN_ADDRESS) throw new Error('refusing: DAO_ADMIN_ADDRESS not set');
  return { port: Number(env.PORT || 3000), admin: env.DAO_ADMIN_ADDRESS };
}

function post(port, pathName, headers, body) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(body);
    const req = http.request(
      { host: '127.0.0.1', port, path: pathName, method: 'POST', headers: { 'content-type': 'application/json', 'content-length': Buffer.byteLength(data), ...headers } },
      (res) => {
        let text = '';
        res.on('data', (c) => (text += c));
        res.on('end', () => resolve({ status: res.statusCode, text }));
      },
    );
    req.setTimeout(0);
    req.on('error', reject);
    req.end(data);
  });
}

module.exports = { guard };

if (require.main === module) {
  (async () => {
    const out = process.argv[2];
    if (!out) throw new Error('usage: replay.cjs <out.json>');
    const env = require(require.resolve('dotenv', { paths: [path.join(ROOT, 'apps/api')] })).parse(fs.readFileSync(path.join(ROOT, '.env')));
    const { port, admin } = guard(env);
    const started = new Date();
    console.log(`replay started ${started.toISOString()}`);
    const res = await post(port, '/v1/proposals/sync/governance', { 'x-wallet-address': admin }, { full: true });
    const finished = new Date();
    let body;
    try { body = JSON.parse(res.text); } catch { body = res.text.slice(0, 2000); }
    const record = scrub({ request: { method: 'POST', path: '/v1/proposals/sync/governance', body: { full: true }, header: 'x-wallet-address: DAO_ADMIN_ADDRESS' }, node_env: env.NODE_ENV, started_utc: started.toISOString(), finished_utc: finished.toISOString(), duration_s: (finished - started) / 1000, http_status: res.status, response: body });
    writeNew(out, record);
    console.log(`HTTP ${res.status} after ${record.duration_s}s: ${JSON.stringify(record.response).slice(0, 400)}`);
    if (res.status < 200 || res.status >= 300) process.exitCode = 2;
  })().catch((e) => {
    console.error(scrub(e.message));
    process.exitCode = 1;
  });
}
