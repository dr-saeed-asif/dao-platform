# Why the original 4B B3 run shows a 1,979 s case despite the 200 s deadline (T3)

## Evidence

| Case | wall (s) | Recorded end (UTC) | Single /api/chat call | Client error |
|---|---:|---|---:|---|
| PDF-004, MS-003 | 1979, 1976 | 2026-11-11 16:45:46 | 1976 s, 1975 s | ReadTimeout |
| MS-027, DB-038 | 1682, 1572 | 16:02:26 | 1584 s, 1572 s | ReadTimeout |
| DB-008, MS-005 | 619, 621 | 16:12:46 | ~620 s | ReadTimeout |

Sources: `CYBERDAO_FINAL_Q1_RESULTS/live_campaign/raw/responses.jsonl.gz`. For B3, `started_utc` records completion time (see `timestamp_semantics` in `per_question_automatic_metrics.csv`).

- **No other progress.** The whole live campaign recorded no other completion, in any condition, between 16:12:46 and 16:45:46 UTC.
- **Ollama's view** (`CYBERDAO_FINAL_Q1_RESULTS/raw/ollama-server.log`, local time = UTC+1): the requests ended with HTTP 500 after 25m47s and 25m35s (17:02:26 local), 10m19s (17:12:46) and 32m54s/32m55s (17:45:46). Each ended at exactly the second the client recorded its `ReadTimeout`.
- **Windows System log, 2026-11-11:**
  - Kernel-Power 42 "entering sleep" at 15:37:21 UTC.
  - Kernel-General "system time has changed to 16:01:40Z" and Modern Standby exit at 16:01:43 UTC.
  - No power or time event between 16:05 and 16:50 UTC.

## Cause

The per-call read timeout (100 s) and the per-case `asyncio.timeout(200)` are timers inside the runner's event loop. They can only fire while that process runs.

- **The 16:02 cases: confirmed.** The machine slept from about 15:37 to 16:01 UTC. On wake the overdue timers fired, the client raised `ReadTimeout` and closed its connections, and Ollama logged the aborted requests as 500. The wall time therefore includes about 24 minutes of sleep.
- **The 16:12 and 16:45 cases: the same mechanism, but not confirmed.**
  - The runner process (or host) did not run for about 10 and about 33 minutes. Nothing completed in that window, and the client timeouts fired only at the instant the stall ended. There was no logged sleep.
  - The runner was started by `scripts/continue_live.ps1` in the foreground of a PowerShell console, so a blocked console write (for example a QuickEdit selection) is a plausible cause. It is **not verified**.

## Consequence for reporting

- `wall_ms` is elapsed wall-clock time. Maximum and p95 values for that run include host suspension and do not measure model or pipeline latency.
- All 6 affected cases are failures and stay in the denominators. Medians are barely affected (4B B3 median 73.4 s).
- New runs record CPU/GPU/RAM (`hardware_*.json`). A host-sleep guard (keep-awake, background service without a console) is in `PENDING_HUMAN.md`.
