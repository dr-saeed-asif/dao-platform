// D5 live verifier run.
// Runs the compiled, unmodified BlockchainVerificationService (no rpc override, no
// SQL snapshot injection) on every proposal against the live chain, with a finality
// depth. The database connection is read-only. Writes into a fresh run directory.
//
//   node research_evaluation/live_verifier_v1/run_live_verifier.cjs [finality_depth=12]
require('reflect-metadata');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const os = require('node:os');
const { execFileSync } = require('node:child_process');

const root = path.resolve(__dirname, '../..');
const api = path.join(root, 'apps/api');
const need = (m) => require(require.resolve(m, { paths: [api] }));
const { ConfigService } = need('@nestjs/config');
const { createPostgresDatabase } = need('@dao-platform/database');
const dotenv = need('dotenv');
const compiled = path.join(api, 'dist/ai/blockchain-verification.service.js');
const source = path.join(api, 'src/ai/blockchain-verification.service.ts');
const { BlockchainVerificationService } = require(compiled);

const depth = process.argv[2] ?? '12';
if (!/^(0|[1-9][0-9]*)$/.test(depth)) throw Error('finality depth must be a non-negative integer');
// D28: scan mode comes from the caller's environment only (default 'full', as before).
const scanMode = process.env.VERIFIER_SCAN_MODE || 'full';
const anchorDir = process.env.VERIFIER_SCAN_ANCHOR_DIR ? path.resolve(process.env.VERIFIER_SCAN_ANCHOR_DIR) : undefined;
const env = { ...dotenv.parse(fs.readFileSync(path.join(root, '.env'))), VERIFIER_FINALITY_DEPTH: depth,
  VERIFIER_SCAN_MODE: scanMode, ...(anchorDir ? { VERIFIER_SCAN_ANCHOR_DIR: anchorDir } : {}) };
const sha = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const git = (...a) => execFileSync('git', ['-C', root, ...a], { encoding: 'utf8' }).trim();

const FIELDS = ['proposal_id', 'dao_id', 'on_chain_id', 'db_status', 'status', 'pin_source', 'finality_depth',
  'head_block_number', 'pinned_block_number', 'block_hash', 'staleness_blocks', 'indexer_checkpoint_status',
  'checkpoint_lag_blocks', 'event_scan_status', 'events_n', 'transactions_n', 'mismatched_fields',
  'unverified_fields_n', 'errors', 'observed_at', 'duration_ms',
  // D28 columns, appended so earlier column positions are unchanged.
  'scan_mode', 'scan_from_block', 'scan_start_block', 'scanned_through', 'anchor_status', 'anchor_block', 'anchor_written_block'];
const cell = (v) => {
  const s = v == null ? '' : String(v);
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
};
// Reports carry no credentials; strip any URL defensively before saving.
const clean = (v) => typeof v === 'string' ? v.replace(/https?:\/\/\S+/g, '[url]')
  : Array.isArray(v) ? v.map(clean)
  : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, clean(x)])) : v;

async function main() {
  // Capture the verifier's version before verifying: watch-mode rebuilds or edits during a
  // long run must not change what the manifest says was loaded.
  const verifierCommit = git('log', '-1', '--format=%H', '--', 'apps/api/src/ai/blockchain-verification.service.ts');
  const verifierAtStart = {
    repository_head: git('rev-parse', 'HEAD'),
    last_commit_touching_verifier: verifierCommit,
    source_uncommitted_changes: git('status', '--porcelain', '--', 'apps/api/src/ai').split('\n').filter((l) => l && !l.endsWith('.results.json')),
    source_sha256: sha(source),
    source_sha256_at_commit: crypto.createHash('sha256').update(execFileSync('git', ['-C', root, 'show', `${verifierCommit}:apps/api/src/ai/blockchain-verification.service.ts`])).digest('hex'),
    compiled_sha256: sha(compiled),
    captured: 'at start, before any verification',
  };
  const runnerShaAtStart = sha(__filename);
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
  // LIVE_VERIFIER_OUT_DIR lets the T7 scheduler collect runs in its own folder; default: next to this script.
  const out = path.join(process.env.LIVE_VERIFIER_OUT_DIR || __dirname, `run_${stamp}_depth${depth}`);
  fs.mkdirSync(out);
  const dsn = new URL(env.POSTGRES_URL);
  dsn.searchParams.set('options', '-c default_transaction_read_only=on');
  const db = createPostgresDatabase(dsn.toString());
  const verifier = new BlockchainVerificationService({ database: db }, new ConfigService(env));
  const started = new Date().toISOString();
  const proposals = await db.selectFrom('proposals').select(['id', 'dao_id', 'status', 'on_chain_id'])
    .orderBy('created_at').orderBy('id').execute();
  const rows = [], reports = [];
  try {
    for (const [i, p] of proposals.entries()) {
      let report, failure = null;
      try {
        report = await verifier.verify(p.id);
      } catch (e) {
        failure = `${e.name}: ${e.message}`;
      }
      const r = report ?? {};
      const comparisons = r.comparisons ?? [];
      rows.push({
        proposal_id: p.id, dao_id: p.dao_id, on_chain_id: p.on_chain_id, db_status: p.status,
        status: report ? r.status : 'exception', pin_source: r.pin_source, finality_depth: r.finality_depth,
        head_block_number: r.head_block_number, pinned_block_number: r.block_number, block_hash: r.block_hash,
        staleness_blocks: r.staleness_blocks, indexer_checkpoint_status: r.indexer_checkpoint?.status,
        checkpoint_lag_blocks: r.indexer_checkpoint?.lag_blocks, event_scan_status: r.event_scan?.status,
        events_n: r.events?.length, transactions_n: r.transactions?.length,
        mismatched_fields: comparisons.filter((c) => c.status === 'mismatched').map((c) => c.field).join('; '),
        unverified_fields_n: comparisons.filter((c) => c.status === 'unverified').length,
        errors: failure ?? (r.errors ?? []).join(' | '), observed_at: r.observed_at,
        duration_ms: r.duration_ms == null ? '' : Math.round(r.duration_ms),
        scan_mode: r.event_scan?.scan_mode, scan_from_block: r.event_scan?.from_block,
        scan_start_block: r.event_scan?.scan_start_block, scanned_through: r.event_scan?.scanned_through,
        anchor_status: r.event_scan?.anchor?.status, anchor_block: r.event_scan?.anchor?.block,
        anchor_written_block: r.event_scan?.anchor_written?.block,
      });
      reports.push(clean(report ?? { proposal_id: p.id, exception: failure }));
      console.log(`${i + 1}/${proposals.length} ${p.id} ${rows.at(-1).status} pin=${r.block_number ?? '-'} stale=${r.staleness_blocks ?? '-'}`);
    }
  } finally {
    await db.destroy();
  }
  fs.writeFileSync(path.join(out, 'verifier_results.csv'),
    [FIELDS.join(','), ...rows.map((r) => FIELDS.map((f) => cell(r[f])).join(','))].join('\n') + '\n');
  fs.writeFileSync(path.join(out, 'verifier_reports.json'), JSON.stringify(reports, null, 2) + '\n');
  const count = (key) => rows.reduce((a, r) => ((a[r[key] ?? ''] = (a[r[key] ?? ''] || 0) + 1), a), {});
  const stale = rows.map((r) => Number(r.staleness_blocks)).filter(Number.isFinite);
  const summary = {
    started_utc: started, finished_utc: new Date().toISOString(), proposals_n: rows.length,
    finality_depth: Number(depth), outcome_counts: count('status'), pin_source_counts: count('pin_source'),
    checkpoint_status_counts: count('indexer_checkpoint_status'), event_scan_status_counts: count('event_scan_status'),
    scan_mode: scanMode, anchor_status_counts: count('anchor_status'),
    staleness_blocks: stale.length ? { min: Math.min(...stale), max: Math.max(...stale) } : null,
    distinct_pinned_blocks: new Set(rows.map((r) => r.pinned_block_number).filter(Boolean)).size,
    head_range: [Math.min(...rows.map((r) => Number(r.head_block_number)).filter(Number.isFinite)),
      Math.max(...rows.map((r) => Number(r.head_block_number)).filter(Number.isFinite))],
  };
  fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(summary, null, 2) + '\n');
  const manifest = {
    purpose: 'D5 live run of the unmodified verifier on all proposals with a finality depth',
    verifier: { ...verifierAtStart, tag_paper_v2: git('rev-parse', 'paper-v2^{commit}'),
      compiled_from: 'nest build of the source before this run (dist/ is git-ignored)',
    },
    invocation: {
      runner: 'research_evaluation/live_verifier_v1/run_live_verifier.cjs', runner_sha256: runnerShaAtStart,
      call: 'BlockchainVerificationService.verify(proposal_id) with no dao scope, no rpc override and no injected SQL snapshot',
      database: 'Postgres from .env POSTGRES_URL with default_transaction_read_only=on; the verifier opens its own REPEATABLE READ transaction',
      rpc: 'CYBERCHAIN_RPC_URL from .env (URL not recorded)', rpc_url_sha256: crypto.createHash('sha256').update(env.CYBERCHAIN_RPC_URL).digest('hex'),
      chain_id: env.CYBERCHAIN_CHAIN_ID, contract: env.GOVERNANCE_CONTRACT_ADDRESS, finality_depth: Number(depth),
      scan_mode: scanMode, scan_anchor_dir: anchorDir ? path.relative(root, anchorDir) : null,
      node: process.version,
      hardware: { os: `${os.type()} ${os.release()}`, cpu: os.cpus()[0]?.model?.trim() ?? null, logical_cores: os.cpus().length,
        ram_total_gib: Math.round(os.totalmem() / 2 ** 30 * 100) / 100, note: 'Verifier is network/RPC bound; GPU not used' },
    },
    outputs_sha256: Object.fromEntries(['verifier_results.csv', 'verifier_reports.json', 'summary.json'].map((f) => [f, sha(path.join(out, f))])),
  };
  fs.writeFileSync(path.join(out, 'RUN_MANIFEST.json'), JSON.stringify(manifest, null, 2) + '\n');
  console.log(JSON.stringify({ out: path.relative(root, out), ...summary }, null, 1));
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
