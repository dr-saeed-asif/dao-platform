// Shared helpers for the proposal 32 repair (G1). No secret is ever printed or written:
// the DSN and RPC URL come from dao-platform/.env and are only used to connect.
'use strict';
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '../..');
const need = (m) => require(require.resolve(m, { paths: [path.join(ROOT, 'apps/api')] }));

const PROPOSAL_ID = 'd79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21';
const ROW_ID = '196';
const TX_HASH = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957';
const MEMBER = '0x43b30c380b465d4fe632cadb7bbf0be8ea53a04b';

function loadEnv() {
  return need('dotenv').parse(fs.readFileSync(path.join(ROOT, '.env')));
}

// readOnly=true forces every transaction of the session to be read-only.
async function connect({ readOnly }) {
  const { Client } = need('pg');
  const dsn = new URL(loadEnv().POSTGRES_URL);
  if (readOnly) dsn.searchParams.set('options', '-c default_transaction_read_only=on');
  const client = new Client({ connectionString: dsn.toString() });
  await client.connect();
  return client;
}

// JSON-safe copy of query rows (bigint, Date).
function plain(rows) {
  return JSON.parse(
    JSON.stringify(rows, (_, v) => (typeof v === 'bigint' ? v.toString() : v)),
  );
}

// Remove anything that looks like a URL, in case an error message carries one.
function scrub(v) {
  if (typeof v === 'string') return v.replace(/[a-z]+:\/\/\S+/gi, '[url]');
  if (Array.isArray(v)) return v.map(scrub);
  if (v && typeof v === 'object')
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, scrub(x)]));
  return v;
}

async function rpc(method, params) {
  const url = loadEnv().CYBERCHAIN_RPC_URL;
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  });
  const body = await res.json();
  if (body.error) throw new Error(`${method}: ${scrub(JSON.stringify(body.error))}`);
  return body.result;
}

function writeNew(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, typeof data === 'string' ? data : JSON.stringify(data, null, 2) + '\n', {
    flag: 'wx',
  });
}

module.exports = { ROOT, PROPOSAL_ID, ROW_ID, TX_HASH, MEMBER, connect, plain, scrub, rpc, writeNew };
