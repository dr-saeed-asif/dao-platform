'use strict';
// T7: run the unmodified live verifier (finality depth 12) once per hour for 7 days.
// Each run writes a timestamped folder under runs/ (via LIVE_VERIFIER_OUT_DIR). The scheduler keeps
// state.json: every scheduled slot with its start/finish time, exit code and run folder, and slots
// missed because the host was asleep or the previous run overran (recorded, never silently dropped).
//
// Start (hidden, no console, so console freezes cannot stall it):
//   powershell -NoProfile -Command "Start-Process node -ArgumentList 'research_evaluation/live_verifier_repeated_t7/scheduler.cjs' -WorkingDirectory 'E:/DAO/cyber-chain-work/dao-platform' -WindowStyle Hidden"
// Stop: create the file research_evaluation/live_verifier_repeated_t7/STOP (checked every 10 s).
//
// Options (tests use them): --hours 168 --interval-s 3600 --depth 12 --state-dir <dir> --command-json '["node","-e","..."]'
const fs = require('node:fs'), path = require('node:path'), { spawn } = require('node:child_process');

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const HOURS = Number(opt('--hours', '168'));
const INTERVAL_MS = Number(opt('--interval-s', '3600')) * 1000;
const DEPTH = opt('--depth', '12');
const DIR = path.resolve(opt('--state-dir', __dirname));
const ROOT = path.resolve(__dirname, '../..');
const RUNNER = path.join(ROOT, 'research_evaluation/live_verifier_v1/run_live_verifier.cjs');
const COMMAND = opt('--command-json') ? JSON.parse(opt('--command-json')) : [process.execPath, RUNNER, DEPTH];
const RUNS = path.join(DIR, 'runs'), LOGS = path.join(DIR, 'logs'), STATE = path.join(DIR, 'state.json'), STOP = path.join(DIR, 'STOP');
if (!Number.isFinite(HOURS) || HOURS <= 0 || !Number.isFinite(INTERVAL_MS) || INTERVAL_MS <= 0) throw Error('invalid --hours/--interval-s');
fs.mkdirSync(RUNS, { recursive: true });
fs.mkdirSync(LOGS, { recursive: true });

const now = () => new Date();
const state = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, 'utf8')) : null;
if (state && state.status === 'running') {
  // Never run two schedulers on the same folder; a crashed one must be resumed explicitly.
  try { process.kill(state.pid, 0); console.error('scheduler already running, pid', state.pid); process.exit(2); } catch { /* stale pid: resume */ }
}
const s = state ?? { started_utc: now().toISOString(), end_utc: new Date(Date.now() + HOURS * 3600e3).toISOString(),
  interval_s: INTERVAL_MS / 1000, depth: Number(DEPTH), command: COMMAND.map((c) => path.basename(String(c))), slots: [] };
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
    const child = spawn(COMMAND[0], COMMAND.slice(1), { cwd: ROOT, env: { ...process.env, LIVE_VERIFIER_OUT_DIR: RUNS }, stdio: ['ignore', log, log], windowsHide: true });
    const before = new Set(fs.readdirSync(RUNS));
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
  const start = Date.parse(s.started_utc), end = Date.parse(s.end_utc);
  for (let k = 0; start + k * INTERVAL_MS < end; k++) {
    const due = start + k * INTERVAL_MS;
    if (s.slots.some((x) => x.index === k)) continue;                    // resumed: slot already handled
    if (Date.now() - due > INTERVAL_MS) {                                // host asleep or previous run overran
      s.slots.push({ index: k, scheduled_utc: new Date(due).toISOString(), status: 'missed' });
      save();
      continue;
    }
    if (!(await waitUntil(due))) break;
    const slot = { index: k, scheduled_utc: new Date(due).toISOString(), status: 'ran' };
    s.slots.push(slot);
    save();
    await runOnce(slot);
    save();
  }
  s.status = fs.existsSync(STOP) ? 'stopped' : 'finished';
  s.ended_utc = now().toISOString();
  save();
})().catch((e) => { s.status = 'crashed'; s.error = String(e).slice(0, 300); save(); process.exitCode = 1; });
