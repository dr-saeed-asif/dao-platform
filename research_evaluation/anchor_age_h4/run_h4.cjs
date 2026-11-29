'use strict';
// H4: anchor-age test. Copies a source anchor folder into a NEW folder (the source is never used or
// changed), runs the unmodified verifier in incremental mode (finality depth 12) against the copy, and
// records the age of every reused anchor and every rejected one (anchor_ages.csv in the run folder).
//
//   node research_evaluation/anchor_age_h4/run_h4.cjs <label> <source anchor folder>
//       [--at <iso>]                wait until this time first (one-shot schedule; STOP file aborts)
//       [--command-json <json>]     tests only: replaces the runner
//       [--out-root <dir>] [--states-json <json list of state files>]   tests only
// Output: research_evaluation/anchor_age_h4/<label>/{anchors_copy/, runs/run_*/, h4_result.json, run.log}
// Before starting it waits while a T7 or T8 run is in progress, so the runs never overlap.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto'), { spawn } = require('node:child_process');
const { writeFor, digest } = require('../live_verifier_incremental_t8/anchor_ages.cjs');

const HERE = __dirname, ROOT = path.resolve(HERE, '../..');
const STOP = path.join(HERE, 'STOP');
const RUNNER = path.join(ROOT, 'research_evaluation/live_verifier_v1/run_live_verifier.cjs');
const STATES = ['research_evaluation/live_verifier_repeated_t7/state.json', 'research_evaluation/live_verifier_incremental_t8/state.json'].map((p) => path.join(ROOT, p));

function copyTree(src, dst) {
  let n = 0;
  fs.mkdirSync(dst, { recursive: false });
  for (const e of fs.readdirSync(src, { withFileTypes: true })) {
    const a = path.join(src, e.name), b = path.join(dst, e.name);
    if (e.isDirectory()) n += copyTree(a, b);
    else { fs.copyFileSync(a, b, fs.constants.COPYFILE_EXCL); n += 1; }
  }
  return n;
}

// Newest anchor per proposal in a folder, with its created_at (what an incremental run would pick at a later pin).
function inventory(dir) {
  const out = [];
  for (const p of fs.readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory())) {
    const files = fs.readdirSync(path.join(dir, p.name)).filter((f) => f.endsWith('.json')).sort();
    if (!files.length) continue;
    const newest = JSON.parse(fs.readFileSync(path.join(dir, p.name, files[files.length - 1]), 'utf8'));
    out.push({ proposal: p.name, files: files.length, newest_block: newest.anchor_block, newest_created_at: newest.created_at });
  }
  return out;
}

const busy = (states) => states.some((f) => {
  // A scheduler saves a slot as 'ran' before its run and adds finished_utc when the run ends.
  try { return (JSON.parse(fs.readFileSync(f, 'utf8')).slots || []).some((x) => x.status === 'ran' && !x.finished_utc); } catch { return false; }
});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

module.exports = { copyTree, inventory };

if (require.main === module) {
  const args = process.argv.slice(2);
  const opt = (n) => { const i = args.indexOf(n); return i >= 0 ? args[i + 1] : undefined; };
  const [label, source] = args;
  (async () => {
    if (!label || !source || label.startsWith('--')) throw new Error('usage: run_h4.cjs <label> <source anchor folder> [--at <iso>]');
    const outDir = path.join(opt('--out-root') ? path.resolve(opt('--out-root')) : HERE, label);
    const states = opt('--states-json') ? JSON.parse(opt('--states-json')) : STATES;
    if (fs.existsSync(outDir)) throw new Error(`${outDir} exists; use a new label`);
    const at = opt('--at') ? Date.parse(opt('--at')) : Date.now();
    while (Date.now() < at) { if (fs.existsSync(STOP)) return console.log('STOP file present; not run'); await sleep(Math.min(30_000, at - Date.now())); }
    const waitStart = Date.now();
    while (busy(states) && Date.now() - waitStart < 45 * 60e3) await sleep(10_000);
    fs.mkdirSync(path.join(outDir, 'runs'), { recursive: true });
    const copy = path.join(outDir, 'anchors_copy');
    const copiedUtc = new Date().toISOString();
    const files = copyTree(path.resolve(ROOT, source), copy);
    const inv = inventory(copy);
    const result = { label, source: path.relative(ROOT, path.resolve(ROOT, source)).replace(/\\/g, '/'), copied_utc: copiedUtc, files_copied: files,
      waited_for_t7_t8_s: Math.round((Date.now() - waitStart) / 1000), newest_anchor_per_proposal: inv,
      newest_anchor_age_h_at_copy: inv.map((x) => (Date.parse(copiedUtc) - Date.parse(x.newest_created_at)) / 3600e3).sort((a, b) => a - b).filter((_, i, a) => i === 0 || i === a.length - 1) };
    const log = fs.openSync(path.join(outDir, 'run.log'), 'w');
    const cmd = opt('--command-json') ? JSON.parse(opt('--command-json')) : [process.execPath, RUNNER, '12'];
    const env = { ...process.env, LIVE_VERIFIER_OUT_DIR: path.join(outDir, 'runs'), VERIFIER_SCAN_MODE: 'incremental', VERIFIER_SCAN_ANCHOR_DIR: copy };
    result.started_utc = new Date().toISOString();
    result.exit_code = await new Promise((resolve) => spawn(cmd[0], cmd.slice(1), { cwd: ROOT, env, stdio: ['ignore', log, log], windowsHide: true }).on('close', resolve));
    fs.closeSync(log);
    result.finished_utc = new Date().toISOString();
    const run = fs.readdirSync(path.join(outDir, 'runs')).find((d) => d.startsWith('run_'));
    result.run_dir = run ? `runs/${run}` : null;
    if (run) {
      const rows = writeFor(path.join(outDir, 'runs', run), copy);
      result.anchors = digest(rows);
      const summary = path.join(outDir, 'runs', run, 'summary.json');
      if (fs.existsSync(summary)) result.outcome_counts = JSON.parse(fs.readFileSync(summary, 'utf8')).outcome_counts;
    }
    result.source_unchanged_check = inventory(path.resolve(ROOT, source));
    fs.writeFileSync(path.join(outDir, 'h4_result.json'), JSON.stringify(result, null, 2) + '\n', { flag: 'wx' });
    console.log(JSON.stringify({ label, exit_code: result.exit_code, outcome_counts: result.outcome_counts, anchors: result.anchors && { ...result.anchors, rejected: result.anchors.rejected.length } }));
  })().catch((e) => { console.error(String(e.message || e)); process.exitCode = 1; });
}
