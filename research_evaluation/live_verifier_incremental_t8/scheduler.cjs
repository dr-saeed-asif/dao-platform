'use strict';
// T8: run the unmodified live verifier in INCREMENTAL scan mode (finality depth 12) once per hour,
// offset 30 minutes from T7, until 2026-12-04T13:01:00Z. Separate from T7: its own state.json, runs/,
// logs/ and anchor folder (anchors/). Each run writes a timestamped folder under runs/ (via
// LIVE_VERIFIER_OUT_DIR); afterwards the scheduler adds runs/<run>/anchor_ages.csv with the age of every
// anchor the run reused (anchor_ages.cjs). It never stops, starts or changes T7.
//
// Slots are due at T7's start + 30 min + k hours (T7's start is read from its state.json), so T8 starts
// at hh:30:59 while T7 starts at hh:00:59. If a T7 run is still in progress when a T8 slot is due, the
// T8 run waits for it (recorded as waited_for_t7_s). Each slot records whether it overlapped a T7 run.
//
// Start (hidden, no console):
//   powershell -NoProfile -Command "Start-Process node -ArgumentList 'research_evaluation/live_verifier_incremental_t8/scheduler.cjs' -WorkingDirectory 'E:/DAO/cyber-chain-work/dao-platform' -WindowStyle Hidden"
// Stop: create research_evaluation/live_verifier_incremental_t8/STOP (checked every 10 s).
// Restart after a reboot: run the same Start command; it resumes from state.json, records the slots it
// missed, and refuses to start if another scheduler on this folder is alive.
//
// Options (tests use them): --end-utc --interval-s 3600 --offset-s 1800 --depth 12 --state-dir <dir>
//   --t7-state <file> --t7-wait-max-s 2700 --late-max-s 600 --settle-s 20 --anchor-dir <dir> --first-utc <iso> --command-json '["node","-e","..."]'
const fs = require('node:fs'), path = require('node:path'), { spawn } = require('node:child_process');
const { writeFor, digest } = require('./anchor_ages.cjs');

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const ROOT = path.resolve(__dirname, '../..');
const DIR = path.resolve(opt('--state-dir', __dirname));
const END = Date.parse(opt('--end-utc', '2026-12-04T13:01:00Z'));
const INTERVAL_MS = Number(opt('--interval-s', '3600')) * 1000;
const OFFSET_MS = Number(opt('--offset-s', '1800')) * 1000;
const DEPTH = opt('--depth', '12');
const T7_WAIT_MAX_MS = Number(opt('--t7-wait-max-s', '2700')) * 1000;
// A slot reached more than LATE_MAX after its due time (host asleep) is recorded as missed, not run late:
// a late T8 run could collide with T7, which also resumes after a wake. SETTLE lets T7 record its own
// resumed run before T8 checks it.
const LATE_MAX_MS = Number(opt('--late-max-s', '600')) * 1000;
const SETTLE_MS = Number(opt('--settle-s', '20')) * 1000;
const T7_STATE = path.resolve(opt('--t7-state', path.join(ROOT, 'research_evaluation/live_verifier_repeated_t7/state.json')));
const ANCHORS = path.resolve(opt('--anchor-dir', path.join(DIR, 'anchors')));
const RUNNER = path.join(ROOT, 'research_evaluation/live_verifier_v1/run_live_verifier.cjs');
const COMMAND = opt('--command-json') ? JSON.parse(opt('--command-json')) : [process.execPath, RUNNER, DEPTH];
const RUNS = path.join(DIR, 'runs'), LOGS = path.join(DIR, 'logs'), STATE = path.join(DIR, 'state.json'), STOP = path.join(DIR, 'STOP');
if (!Number.isFinite(END) || !(INTERVAL_MS > 0) || !(OFFSET_MS >= 0)) throw Error('invalid --end-utc/--interval-s/--offset-s');

const readT7 = () => { try { return JSON.parse(fs.readFileSync(T7_STATE, 'utf8')); } catch { return null; } };
// T7 saves a slot as {status: 'ran'} before its run and adds started_utc/finished_utc only when the run
// ends, so a T7 run is in progress exactly when a 'ran' slot has no finished_utc.
const t7Running = (t7) => !!t7 && (t7.slots || []).some((x) => x.status === 'ran' && !x.finished_utc);
const overlapsT7 = (t7, from, to) => (t7?.slots || []).filter((x) => x.status === 'ran').some((x) => {
  const a = Date.parse(x.started_utc || x.scheduled_utc), b = x.finished_utc ? Date.parse(x.finished_utc) : Date.now();
  return a < to && from < b;
});

// First due time: T7 start + offset + k * interval, the first one not before now (or --first-utc).
function firstDue(nowMs) {
  if (opt('--first-utc')) return Date.parse(opt('--first-utc'));
  const t7 = readT7();
  const base = (t7 && Date.parse(t7.started_utc)) || nowMs;
  const k = Math.max(0, Math.ceil((nowMs - (base + OFFSET_MS)) / INTERVAL_MS));
  return base + OFFSET_MS + k * INTERVAL_MS;
}

fs.mkdirSync(RUNS, { recursive: true });
fs.mkdirSync(LOGS, { recursive: true });
fs.mkdirSync(ANCHORS, { recursive: true });
const now = () => new Date();
const state = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, 'utf8')) : null;
if (state && state.status === 'running') {
  try { process.kill(state.pid, 0); console.error('scheduler already running, pid', state.pid); process.exit(2); } catch { /* stale pid: resume */ }
}
const s = state ?? { created_utc: now().toISOString(), first_due_utc: new Date(firstDue(Date.now())).toISOString(), end_utc: new Date(END).toISOString(),
  interval_s: INTERVAL_MS / 1000, offset_from_t7_s: OFFSET_MS / 1000, depth: Number(DEPTH), scan_mode: 'incremental',
  anchor_dir: path.relative(ROOT, ANCHORS).replace(/\\/g, '/'), command: COMMAND.map((c) => path.basename(String(c))), slots: [] };
s.pid = process.pid;
s.status = 'running';
const save = () => fs.writeFileSync(STATE, JSON.stringify(s, null, 2) + '\n');
save();

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitUntil(t) {
  while (Date.now() < t) {
    if (fs.existsSync(STOP)) return false;
    await sleep(Math.min(10_000, Math.max(0, t - Date.now())));
  }
  return !fs.existsSync(STOP);
}
function runOnce(slot) {
  return new Promise((resolve) => {
    const stamp = now().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
    const log = fs.openSync(path.join(LOGS, `run_${stamp}.log`), 'w');
    const before = new Set(fs.readdirSync(RUNS));
    const env = { ...process.env, LIVE_VERIFIER_OUT_DIR: RUNS, VERIFIER_SCAN_MODE: 'incremental', VERIFIER_SCAN_ANCHOR_DIR: ANCHORS };
    const child = spawn(COMMAND[0], COMMAND.slice(1), { cwd: ROOT, env, stdio: ['ignore', log, log], windowsHide: true });
    slot.started_utc = now().toISOString();
    child.on('close', (code) => {
      fs.closeSync(log);
      slot.finished_utc = now().toISOString();
      slot.exit_code = code;
      slot.run_dir = fs.readdirSync(RUNS).filter((d) => !before.has(d))[0] ?? null;
      slot.log = `logs/run_${stamp}.log`;
      resolve();
    });
  });
}

(async () => {
  const first = Date.parse(s.first_due_utc), end = Date.parse(s.end_utc);
  for (let k = 0; first + k * INTERVAL_MS < end; k++) {
    const due = first + k * INTERVAL_MS;
    if (s.slots.some((x) => x.index === k)) continue;
    if (Date.now() - due > INTERVAL_MS) {
      s.slots.push({ index: k, scheduled_utc: new Date(due).toISOString(), status: 'missed' });
      save();
      continue;
    }
    if (!(await waitUntil(due))) break;
    if (Date.now() - due > LATE_MAX_MS) {
      s.slots.push({ index: k, scheduled_utc: new Date(due).toISOString(), status: 'missed', reason: 'reached too late (host asleep)',
        late_by_s: Math.round((Date.now() - due) / 1000) });
      save();
      continue;
    }
    const slot = { index: k, scheduled_utc: new Date(due).toISOString(), status: 'ran' };
    const waitStart = Date.now();
    await sleep(SETTLE_MS);
    while (t7Running(readT7()) && Date.now() - waitStart < T7_WAIT_MAX_MS) {          // never start while T7 runs
      if (fs.existsSync(STOP)) break;
      await sleep(Math.min(10_000, T7_WAIT_MAX_MS));
    }
    if (fs.existsSync(STOP)) break;
    slot.waited_for_t7_s = Math.round((Date.now() - waitStart) / 1000);
    s.slots.push(slot);
    save();
    const running = runOnce(slot);
    save();                                                                          // records started_utc now
    await running;
    slot.t7_overlap = overlapsT7(readT7(), Date.parse(slot.started_utc), Date.parse(slot.finished_utc));
    if (slot.run_dir && fs.existsSync(path.join(RUNS, slot.run_dir, 'verifier_reports.json'))) {
      try { slot.anchors = digest(writeFor(path.join(RUNS, slot.run_dir), ANCHORS)); } catch (e) { slot.anchor_ages_error = String(e).slice(0, 300); }
    }
    save();
  }
  s.status = fs.existsSync(STOP) ? 'stopped' : 'finished';
  s.ended_utc = now().toISOString();
  save();
})().catch((e) => { s.status = 'crashed'; s.error = String(e).slice(0, 300); save(); process.exitCode = 1; });
