# H4: does incremental verification still work with older anchors?

`run_h4.cjs` copies a source anchor folder into a **new** folder, `<label>/anchors_copy/`, and runs the **unmodified** live verifier against that copy: incremental mode, finality depth 12, all 40 proposals. The source folder is never read by the verifier, and never written.
- **Checks:** the verifier itself checks each anchor's integrity (`logs_sha256`) and whether its block hash is still canonical. It reports any anchor that fails as `rejected`, with a reason.
- **Outputs:** `anchor_ages.csv` in the run folder (from `../live_verifier_incremental_t8/anchor_ages.cjs`) records every reused anchor's age in seconds and blocks, and every rejected anchor. `h4_result.json` holds the copy time, the newest anchor's age per proposal, the outcome counts and the anchor digest.
- **No overlap:** before starting, it waits while a T7 or T8 run is in progress.

**Source for (a)–(c):** `../live_verifier_v1/scan_anchors_g3`, written by G3 runs 8 and 9 on 2026-11-28 between 12:42 and 12:54 UTC. Each proposal's newest anchor dates from run 9, 12:53–12:54 UTC, so the age of the reused anchors grows with wall time.

| Label | When | Age of the reused anchors | Outcome | Rejected anchors | Status |
|---|---|---|---|---:|---|
| `a_about_1h` | 2026-11-28 14:45 UTC | 6,636 s median (1.84 h; min 6,636 s, max 6,669 s) | 39 verified, 1 unverified (the draft) | 0 | **done** |
| `b_about_1day` | 2026-11-29 12:45 UTC (about 23.9 h) | — | — | — | **PENDING**: a one-shot process is waiting (`--at`) |
| `c_about_3days` | 2026-12-01 12:45–12:55 UTC (about 72 h) | — | — | — | **PENDING**: a human starts it (`../PENDING_HUMAN.md` item 19) |

- **About the "about 1 h" label:** (a) is labelled `a_about_1h` but its anchors were 1.84 h old. No anchors close to 1 h existed when it ran. T8 reuses about 1-hour-old anchors every hour, so that age is covered there.
- **Run time:** (a) took 16 s, 14:45:00–14:45:16 UTC (`a_about_1h/h4_result.json`). The source folder's newest anchors were unchanged afterwards (`source_unchanged_check`).

## Commands (from `dao-platform/`)

```
node research_evaluation/anchor_age_h4/run_h4.cjs a_about_1h    research_evaluation/live_verifier_v1/scan_anchors_g3
node research_evaluation/anchor_age_h4/run_h4.cjs b_about_1day  research_evaluation/live_verifier_v1/scan_anchors_g3 --at 2026-11-29T12:45:00Z
node research_evaluation/anchor_age_h4/run_h4.cjs c_about_3days research_evaluation/live_verifier_v1/scan_anchors_g3
```

- **Labels:** each label must be new. The script refuses an existing folder.
- **Abort:** a `STOP` file in this folder aborts a waiting `--at` run.
- **Tests:** `node --test test_h4.cjs` (3 tests, fake runner, temporary folders only).
