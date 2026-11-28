# T8: hourly incremental live verification (H3)

A second scheduler, separate from T7. It runs the **unmodified** live verifier (`../live_verifier_v1/run_live_verifier.cjs`, the compiled verifier in `apps/api/dist`) in **incremental** scan mode, finality depth 12, once per hour until **2026-12-04 13:01 UTC**.

| | T7 (`../live_verifier_repeated_t7/`) | T8 (this folder) |
|---|---|---|
| Scan mode | full (default) | incremental (`VERIFIER_SCAN_MODE=incremental`) |
| Anchor folder | none | `anchors/`, its own; written by T8 runs only |
| Slots | T7 start + k h (hh:00:59 UTC) | T7 start + 30 min + k h (hh:30:59 UTC) |
| Ends | 2026-12-04 13:00:59 UTC | 2026-12-04 13:01:00 UTC (last slot 12:30:59) |

**Avoiding overlap:**
- The slots are 30 minutes apart, and a T7 run takes about 12 minutes.
- An incremental run takes about 1 minute once anchors exist. The first run seeds the empty anchor folder and takes as long as a full scan (about 11 minutes).
- Before each run, T8 reads T7's `state.json`. If a T7 run is still in progress, T8 waits for it (at most 45 minutes) and records `waited_for_t7_s`.
- After each run, it records `t7_overlap`, whether any T7 run overlapped it.
- T8 never starts, stops or changes T7.

## Files

| Path | What it is |
|---|---|
| `scheduler.cjs` | The scheduler. Options for tests: `--first-utc`, `--end-utc`, `--interval-s`, `--offset-s`, `--state-dir`, `--t7-state`, `--t7-wait-max-s`, `--anchor-dir`, `--command-json`. |
| `anchor_ages.cjs` | After each run, writes `runs/<run>/anchor_ages.csv`: per proposal the anchor status, the anchor block, its age in blocks (pin − anchor block) and seconds (observed time − the anchor's `created_at`), whether the file's SHA-256 matches the report, and the rejection reason, if any. |
| `summarize.py` | Summary: counts per outcome, verified rate, median staleness, median/p95 duration per proposal, anchor status counts, the anchor age distribution (min/median/p95/max, in seconds and blocks), and every rejected anchor. It also counts missed and failed slots and T7 overlaps. |
| `test_t8.py`, `fake_runner_for_tests.cjs` | Tests: 6, with no RPC and no database |
| `state.json`, `runs/`, `logs/`, `anchors/` | Live files, git-ignored like T7's. Results are committed as snapshots under `snapshots/`. |

## Commands (from `dao-platform/`)

- **Start** (hidden, no console):

  ```
  powershell -NoProfile -Command "Start-Process node -ArgumentList 'research_evaluation/live_verifier_incremental_t8/scheduler.cjs' -WorkingDirectory 'E:/DAO/cyber-chain-work/dao-platform' -WindowStyle Hidden"
  ```

- **Stop:** `New-Item research_evaluation/live_verifier_incremental_t8/STOP`. The flag is checked every 10 s, and a run in progress is allowed to finish.
- **Restart after a reboot or crash:** run the Start command again.
  - It resumes from `state.json` and records every slot it missed as `missed`.
  - It refuses to start (exit 2) if the PID in `state.json` is still alive.
  - If a STOP file was used, remove it first.
- **Snapshot:** `python research_evaluation/live_verifier_incremental_t8/summarize.py --out research_evaluation/live_verifier_incremental_t8/snapshots/summary_<UTC stamp>`. The folder must not exist yet.

## Started

2026-11-28 14:27:00 UTC, PID 54036. First slot 14:30:59.801 UTC, which is T7's start (2026-11-27 13:00:59.801) + 25 h 30 min. Status and results: `SESSION_REPORT_4.md`, H3.

**Trust caveat:** as for every incremental run, history up to an anchor comes from an earlier run of this scheduler against the same single RPC provider. The anchor's block hash is re-checked as canonical and the file's integrity is verified, but this is not an independent second read.
