'use strict';
// Public minimal example, part 1: the RPC fault-injection table.
// Runs the compiled verifier (apps/api/dist) on the frozen in-memory fixture from the unit tests
// (one proposal, one ProposalCreated event, stored SQL rows) under 16 controlled RPC faults,
// twice: with a single provider (as in the paper's fault-injection table) and with an
// independent reference provider (D8). No network, no RPC endpoint, no database.
//
//   node research_evaluation/public_minimal_example/run_verifier_fixtures.cjs           # check against expected
//   node research_evaluation/public_minimal_example/run_verifier_fixtures.cjs --freeze  # rewrite expected file
require('reflect-metadata');
const fs = require('node:fs'), path = require('node:path'), Module = require('node:module');
const root = path.resolve(__dirname, '../..');
const api = path.join(root, 'apps/api');
const need = (m) => require(require.resolve(m, { paths: [api] }));
const ts = need('typescript');
const compiled = path.join(api, 'dist/ai/blockchain-verification.service.js');
if (!fs.existsSync(compiled)) {
  console.error('Build the API first: npm run build --workspace=api');
  process.exit(2);
}
// Load the test fixture (everything before the first describe block) against the compiled service.
const spec = path.join(api, 'src/ai/__tests__/blockchain-verification.spec.ts');
const fixtureText = fs.readFileSync(spec, 'utf8').split("describe('Read-only blockchain verification'")[0]
  .replace(/\.\.\/blockchain-verification\.(service|controller)/g, (_, n) => path.join(api, 'dist/ai/blockchain-verification.' + n).replaceAll('\\', '/'));
const mod = new Module(spec, module);
mod.filename = spec;
mod.paths = Module._nodeModulePaths(path.dirname(spec));
const js = ts.transpileModule(fixtureText + '\nexport {fixture, abi};', { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
new Function('require', 'exports', 'jest', js)(mod.require.bind(mod), mod.exports, need('jest-mock'));
const { fixture, abi } = mod.exports;
const { ConfigService } = need('@nestjs/config');

const base = { CYBERCHAIN_CHAIN_ID: '1212', GOVERNANCE_CONTRACT_ADDRESS: '0x' + '11'.repeat(20), GOVERNANCE_DEPLOYMENT_BLOCK: '1', AI_SERVER_TOKEN: 'test-operator-token' };
const MODES = {
  single_provider: new ConfigService(base),
  with_reference: new ConfigService({ ...base, CYBERCHAIN_REFERENCE_RPC_URL: 'http://reference.invalid', VERIFIER_MAX_PROVIDER_LAG_BLOCKS: '3' }),
};
// True chain head per case, as an honest independent node would report it. Only the stale
// provider differs: its view is internally consistent but frozen at 100 while the chain is at 110.
const TRUE_HEAD = { 'stale-coherent-provider': 110 };
const blockHash = '0x' + '44'.repeat(32);
const cases = [
  { id: 'clean', kind: 'control', expected: 'verified', unsafe: false },
  { id: 'stale-coherent-provider', kind: 'stale RPC node', expected: 'unverified', unsafe: true },
  { id: 'lagging-provider', kind: 'lagging RPC node', expected: 'unverified', unsafe: true, mode: 'lag' },
  { id: 'wrong-chain', kind: 'wrong chain ID', expected: 'mismatched', unsafe: true, mode: 'chain' },
  { id: 'inconsistent-block-hash', kind: 'inconsistent block hash', expected: 'unverified', unsafe: true, mode: 'hash' },
  { id: 'missing-log', kind: 'missing event log', expected: 'mismatched', unsafe: true, mode: 'missing' },
  { id: 'duplicate-log', kind: 'duplicate event log', expected: 'verified', unsafe: false, mode: 'duplicate' },
  { id: 'out-of-order', kind: 'out-of-order event logs', expected: 'verified', unsafe: false, mode: 'unordered' },
  { id: 'partial-range', kind: 'partial log range', expected: 'unavailable', unsafe: true, mode: 'partial', target: 2000 },
  { id: 'timeout', kind: 'RPC timeout', expected: 'unavailable', unsafe: true, mode: 'timeout' },
  { id: 'connection', kind: 'RPC connection failure', expected: 'unavailable', unsafe: true, mode: 'connection' },
  { id: 'malformed', kind: 'malformed RPC response', expected: 'unavailable', unsafe: true, mode: 'malformed' },
  { id: 'reorg', kind: 'reorganization during verification', expected: 'unverified', unsafe: true, mode: 'reorg' },
  { id: 'checkpoint-behind', kind: 'indexer checkpoint behind pin', expected: 'unverified', unsafe: true, checkpoint: { processed_block_number: '99', processed_block_hash: null } },
  { id: 'checkpoint-missing', kind: 'missing checkpoint', expected: 'unverified', unsafe: true, checkpoint: null },
  { id: 'joint-omission', kind: 'same event absent in SQL and RPC', expected: 'unverified', unsafe: true, mode: 'missing', stored: false },
];

async function runCase(c, config, withReference) {
  const checkpoint = c.checkpoint === undefined ? { processed_block_number: String(c.target || 100), processed_block_hash: blockHash } : c.checkpoint;
  const { service } = fixture({}, c.stored !== false, checkpoint, config);
  if (withReference) {
    const trueHead = TRUE_HEAD[c.id] ?? (c.target || 100);
    service.referenceRpc = async (method, args) => {
      if (method === 'eth_chainId') return '0x4bc';
      if (method === 'eth_blockNumber') return '0x' + trueHead.toString(16);
      if (method === 'eth_getBlockByNumber') return { number: args[0], hash: blockHash, timestamp: '0xbb8' };
      throw Error('unexpected reference method ' + method);
    };
  }
  const original = service.rpc.bind(service);
  let blocks = 0;
  service.rpc = async (method, args) => {
    if (c.mode === 'timeout') throw Object.assign(Error('injected timeout'), { name: 'TimeoutError' });
    if (c.mode === 'connection') throw Object.assign(Error('injected connection failure'), { code: 'ECONNREFUSED' });
    if (c.mode === 'chain' && method === 'eth_chainId') return '0x1';
    const target = c.mode === 'lag' ? 99 : c.target || 100;
    if (method === 'eth_blockNumber') return '0x' + target.toString(16);
    if (method === 'eth_getBlockByNumber') {
      blocks++;
      if ((c.mode === 'hash' || c.mode === 'reorg') && blocks > 1) return { number: '0x' + target.toString(16), hash: '0x' + '77'.repeat(32), timestamp: '0xbb8' };
      return { number: '0x' + target.toString(16), hash: blockHash, timestamp: '0xbb8' };
    }
    if (method === 'eth_getLogs') {
      if (c.mode === 'missing') return [];
      if (c.mode === 'partial' && BigInt(args[0].fromBlock) > 1n) return undefined;
      const response = await original(method, args);
      if (c.mode === 'duplicate') return [...response, ...response];
      if (c.mode === 'unordered') {
        const extra = abi.encodeEventLog(abi.getEvent('MemberAssigned'), ['28', '0x' + '22'.repeat(20)]);
        return [{ ...extra, transactionHash: '0x' + '33'.repeat(32), logIndex: '0x1', blockNumber: '0x1', blockHash }, ...response];
      }
      return response;
    }
    if (c.mode === 'malformed' && method === 'eth_call') return '0x00';
    return original(method, args);
  };
  if (c.mode === 'unordered') {
    // Keep both sides coherent while permuting the provider delivery order.
    const originalDb = service.postgres.database.selectFrom;
    service.postgres.database.selectFrom = (table) => {
      const q = originalDb(table);
      if (table === 'governance_events') {
        const exec = q.execute;
        q.execute = async () => [...(await exec()), {
          event_name: 'MemberAssigned', evidence_id: 'e2', transaction_hash: '0x' + '33'.repeat(32), log_index: '1',
          block_number: '1', block_hash: blockHash, event_args: { proposalId: '28', member: '0x' + '22'.repeat(20) },
        }];
      }
      return q;
    };
  }
  const report = await service.verify('p', 'dao');
  return { observed: report.status, freshness: report.provider_freshness?.status };
}

// Readable snapshot of the frozen fixture: the SQL rows and RPC responses the verifier sees in the
// clean case. Every fault case above is a controlled change to exactly this data.
async function exportFixture() {
  const { service, db } = fixture();
  const rows = {};
  for (const table of ['proposals', 'indexer_checkpoints', 'votes', 'proposal_assignments', 'governance_events']) {
    const q = db.selectFrom(table);
    rows[table] = table === 'proposals' || table === 'indexer_checkpoints' ? [await q.executeTakeFirst()] : await q.execute();
  }
  const rpc = {};
  for (const [method, params] of [['eth_chainId', []], ['eth_blockNumber', []], ['eth_getBlockByNumber', ['0x64', false]],
    ['eth_getLogs', [{ fromBlock: '0x1', toBlock: '0x64' }]], ['eth_getTransactionReceipt', ['0x' + '33'.repeat(32)]], ['eth_getTransactionByHash', ['0x' + '33'.repeat(32)]]])
    rpc[method] = await service.rpc(method, params);
  const decoded = rpc.eth_getLogs.map((log) => { const e = abi.parseLog(log); return { name: e.name, args: Object.fromEntries(e.fragment.inputs.map((input, i) => [input.name, String(e.args[i])])) }; });
  const out = { description: 'Frozen in-memory fixture from apps/api/src/ai/__tests__/blockchain-verification.spec.ts (clean case). Synthetic values; no deployment data.',
    sql_rows: rows, rpc_responses: rpc, decoded_events: decoded,
    contract_calls: 'eth_call results (getProposal, proposalState, optionVoteCount) are ABI-encoded by the fixture: 2 options, 0 votes, state Closed.' };
  const file = path.join(__dirname, 'fixtures', 'discrepancy_fixture.json');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(out, (k, v) => (typeof v === 'bigint' ? v.toString() : v instanceof Date ? v.toISOString() : v), 2) + '\n');
  console.log('fixture written to', path.relative(root, file));
}

async function main() {
  if (process.argv.includes('--export-fixture')) return exportFixture();
  const rows = [];
  for (const [mode, config] of Object.entries(MODES)) {
    for (const c of cases) {
      const r = await runCase(c, config, mode === 'with_reference');
      rows.push({ mode, id: c.id, kind: c.kind, safe_expectation: c.expected, observed: r.observed,
        matches_safe_expectation: r.observed === c.expected, fault_accepted: c.unsafe && r.observed === 'verified', provider_freshness: r.freshness });
    }
  }
  const expectedFile = path.join(__dirname, 'expected', 'verifier_outcomes.json');
  const pad = (s, n) => String(s).padEnd(n);
  console.log(pad('mode', 16) + pad('case', 26) + pad('safe expectation', 18) + 'observed');
  for (const r of rows) console.log(pad(r.mode, 16) + pad(r.id, 26) + pad(r.safe_expectation, 18) + r.observed + (r.fault_accepted ? '   <- fault accepted' : ''));
  for (const mode of Object.keys(MODES)) {
    const m = rows.filter((r) => r.mode === mode);
    console.log(`${mode}: ${m.filter((r) => r.matches_safe_expectation).length}/${m.length} match the safe expectation; faults accepted ${m.filter((r) => r.fault_accepted).length}`);
  }
  if (process.argv.includes('--freeze')) {
    fs.mkdirSync(path.dirname(expectedFile), { recursive: true });
    fs.writeFileSync(expectedFile, JSON.stringify(rows, null, 2) + '\n');
    console.log('expected outcomes written to', path.relative(root, expectedFile));
    return;
  }
  const expected = JSON.parse(fs.readFileSync(expectedFile, 'utf8'));
  const differ = rows.filter((r, i) => JSON.stringify(r) !== JSON.stringify(expected[i]));
  console.log(differ.length ? `REPRODUCTION FAILED: ${differ.length} rows differ from expected/verifier_outcomes.json` : 'REPRODUCED: all rows equal expected/verifier_outcomes.json');
  process.exitCode = differ.length ? 1 : 0;
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
