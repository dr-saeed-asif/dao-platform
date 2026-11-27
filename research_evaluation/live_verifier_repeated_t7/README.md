# T7: repeated live verification (hourly for 7 days)

`scheduler.cjs` runs the unmodified live verifier (`../live_verifier_v1/run_live_verifier.cjs`, finality depth 12) once per hour for 168 hours.

- **Output:** each run goes into `runs/run_<UTC stamp>_depth12/`, through `LIVE_VERIFIER_OUT_DIR`, with the usual CSV, reports, summary and manifest. Each manifest records the verifier and runner hashes as loaded **at the start** of that run.
- **State:** `state.json` lists every hourly slot: when it was scheduled, started and finished, the exit code and the run folder. Slots missed because the host was asleep or a run overran are recorded as `missed`, never dropped.
- **Logs:** `logs/` holds each run's console output.
- **Summary:** `summarize.py` writes `summary_runs.csv` (one row per run) and `summary.json`. They give outcome counts, verified rate (failures stay in the denominator), median staleness, median and nearest-rank p95 verification duration per proposal, and missed or failed slots.

## Start

```
powershell -NoProfile -Command "Start-Process node -ArgumentList 'research_evaluation/live_verifier_repeated_t7/scheduler.cjs' -WorkingDirectory 'E:/DAO/cyber-chain-work/dao-platform' -WindowStyle Hidden"
```

It runs without a console window, so a console freeze cannot stall it (see `../paper_v2_results/notes/b3_original_1979s.md`). A second scheduler on the same folder refuses to start.

## Stop

Create the file `research_evaluation/live_verifier_repeated_t7/STOP`, for example with `New-Item research_evaluation/live_verifier_repeated_t7/STOP`. The scheduler checks for it every 10 seconds and ends as `stopped` after the current run finishes. If it must stop immediately, end the `node` process whose PID is in `state.json` (`Stop-Process -Id <pid>`). The completed runs remain.

## Summarise (any time, read-only)

```
python research_evaluation/live_verifier_repeated_t7/summarize.py
```

## Caveats

- **Sleep:** if the laptop sleeps, those hours are recorded as missed. Keep it on AC power with sleep disabled for the week (`PENDING_HUMAN.md`, T3/T7).
- **Restarts:** the scheduler does not survive a reboot or logoff. To resume the same 7-day window, start it again; it skips slots that already have a record and records past ones as missed.
- **Verifier version:** each run uses the compiled verifier in `apps/api/dist/` at that moment. The development API in watch mode rebuilds it when source files change, and each run's manifest records the hash it loaded.
- **Tests:** `python -m unittest research_evaluation/live_verifier_repeated_t7/test_t7.py` (7 tests; a fake command stands in for the verifier).
