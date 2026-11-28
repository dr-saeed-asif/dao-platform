# Session report 3 (2026-11-28): G1–G7 and FINAL

Everything here was run and checked in this session unless it is marked **not verified**. Human actions are in `PENDING_HUMAN.md`, ordered by priority.

## Approvals as given

| Approval | Value | Effect |
|---|---|---|
| `PROPOSAL_32_TARGETED_CORRECTION` (option a, row 196 only) | yes | G1 run |
| `GOVERNANCE_REPLAY_BACKFILL` (dev API, non-production, winner/tie) | yes | G2 run |
| `ANSWERS_TABLE_GRANT_APPLIED_BY_DBA` | no | B3 fingerprints not attempted |
| `PUSH_ALLOWED` | no | nothing pushed |
| `CORPUS_V2_PDFS_IN_INCOMING`, `CORPUS_V2_QUESTIONS_FROZEN_BY_HUMANS` | no | corpus v2 not run |
| `H1_RATINGS_RETURNED`, `H1_THIRD_REVIEWER_RESOLUTIONS_PRESENT` | no | G5 is code and dummy-label tests only |

## Summary

| Task | Status | Result |
|---|---|---|
| G1 proposal 32 correction | **done** | One `UPDATE` changed 1 row and was committed. Proposal 32 went from mismatched (SQL 10, chain 9) to verified (9 = 9). Of 111 assignment rows, the only one from a reverted transaction is row 196, now inactive. |
| G2 winner/tie backfill | **done** | Replay HTTP 201 in 931 s. All 6 targets filled and equal to the chain. 0 compared-field changes on the other 34 proposals. Side effects are listed below. |
| G3 new live runs | **done** | Full scan: 27 / 13 / 0. Incremental resume from fresh anchors: **39 / 1 / 0**, meaning 39 of 39 published proposals verified and the draft unverified, as the brief expected. |
| G4 case file | **done** | `repair_p32/CASE.md` |
| G5 H1 accuracy code | **done** (code only) | `accuracy.py`, 7 tests on dummy labels. No rating file was created or changed. |
| G6 writer pack | **done** | 3 new tables; `WRITER_NUMBERS.md` has 0 unresolved lookups |
| G7 T7 snapshot | **done** | 25 runs, 0 missed, 0 failed. The scheduler is still running. |
| FINAL | **done**, except the push | All suites pass. One flaky contract test was found and fixed. 10 commits, tag `paper-v5` on both repos. |

## G1: proposal 32 correction

**Files (new folder `research_evaluation/repair_p32/`):**
- scripts: `lib.cjs`, `capture_state.cjs`, `correction.cjs`, `reverted_tx_check.cjs`;
- tests: `test_repair.cjs`;
- records: `before/`, `after/`, `after_replay/` (each with `db_state.json`, `verifier_report.json` and `reverted_tx_check.json`; `after_replay/` has no verifier report), plus `correction_result.json`;
- docs: `README.md`, `CASE.md`.

Commit `ce5cd71`.

**Commands, in order** (from `research_evaluation/repair_p32/` unless noted):
1. `node capture_state.cjs before/db_state.json`
2. `node ../proposal32_repair_t4/verify_one.cjs d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21 before/verifier_report.json`
3. `node reverted_tx_check.cjs before/reverted_tx_check.json`
4. `node correction.cjs correction_result.json`
5. The same three captures into `after/`, and after G2, the DB state and receipt check into `after_replay/`.

**Statement** (one transaction; it commits only if `rowCount = 1`):

```
UPDATE proposal_assignments SET assigned = false, updated_at = now()
WHERE id = '196' AND proposal_id = 'd79ac7ba-…' AND transaction_hash = '0xd5110675…9957'
AND member_address = '0x43b30c38…a04b' AND assigned = true AND latest_evidence_id IS NULL
```

The full values are in `correction_result.json`.

| Measure | Before | After | Source |
|---|---:|---:|---|
| Active assignments, proposal 32 (SQL) | 10 | 9 | `before/`, `after/db_state.json` |
| Assigned members on chain | 9 | 9 | `verifier_report.json`, `proposal.assignedMemberCount` |
| Verifier status | mismatched | **verified** | `before/`, `after/verifier_report.json` |
| Rows changed by the statement | — | **1** (committed, 11:56:39 UTC) | `correction_result.json` |
| Assignment rows checked against on-chain receipts (all proposals) | 111 | 111 | `reverted_tx_check.json` |
| Rows from a reverted transaction | 1 (row 196, active) | 1 (row 196, **inactive**) | same |
| Active rows from a reverted transaction | 1 | **0** | same |
| Receipts not found | 0 | 0 | same |

**Not changed:** `chain_transactions` row 406 still says `CONFIRMED`. It is outside the approval and not compared by the verifier (`PENDING_HUMAN.md` item 7).

**Tests:** `node --test research_evaluation/repair_p32/test_repair.cjs`, **6/6**. They cover the statement conditions, commit on exactly 1 row, rollback on 0 or 2 rows or an error, and receipt classification.

## G2: winner/tie backfill

**Files (new folder `research_evaluation/replay_backfill_g2/`):**
- scripts: `snapshot.cjs`, `diff.cjs`, `replay.cjs` (refuses unless `NODE_ENV` is not production and `DEV_AUTH_BYPASS_ENABLED=true`), `checkpoint.cjs`;
- tests: `test_g2.cjs`;
- snapshots: `before_snapshot.json`, `pre_replay_snapshot.json`, `control_diff.json`, `after_snapshot.json`, `diff.json`;
- replay records: `replay_result.json` (attempt 2), `attempts/replay_result_attempt3.json`;
- docs: `README.md`.

Commit `b3690c5`.

**Replay:** `POST /v1/proposals/sync/governance {"full":true}` on the running dev API.

| Attempt | Result |
|---|---|
| 1 | Connection refused. The dev API's watch process had restarted the API 2 s earlier (12:12:50 UTC; cause **not verified**). |
| 2 | HTTP 404: the path lacked the global prefix `v1`. |
| 3 | **HTTP 201 after 931.062 s**: 5,608 batches, blocks 15,463,875–21,071,342; 6 finalizations, 110 assignments, 2 unassignments, 30 votes and 1 cancellation applied; 0 new proposals. |

Both failed attempts are kept: attempt 2's record and the note on attempt 1 in the README. The replay ran 12:14:31–12:30:02 UTC, between two T7 runs, so it overlapped none of them.

**Results** (`tables/winner_tie_backfill.csv`, from `diff.json`):

| On-chain id | winning_option / tied, before | after | chain (run 7) |
|---|---|---|---|
| 5 | NULL / NULL | 0 / true | 0 / true |
| 6 | NULL / NULL | 0 / true | 0 / true |
| 7 | NULL / NULL | 0 / false | 0 / false |
| 14 | NULL / NULL | 0 / true | 0 / true |
| 23 | NULL / NULL | 2 / false | 2 / false |
| 39 | NULL / NULL | 0 / false | 0 / false |

**Comparison of all 40 proposals** (pre-replay vs after):
- **Control:** `control_diff.json`, 11:58 vs 12:12 before the replay, shows 0 changes.
- **The 34 other proposals:** **0** changes in compared fields.
- **The six targets:** `finalized_at` moved from the time of first local indexing to the block time. The verifier compares only whether it is set. `updated_at` moved the same way.
- **Proposal 2:** `cancelled_at` and `updated_at` were reset to the replay time, because the replay applies cancellations with `now`. Neither column is compared (`PENDING_HUMAN.md` item 8).
- **Row 196** stayed inactive.

**Tests:** `node --test research_evaluation/replay_backfill_g2/test_g2.cjs`, **6/6**: diff classification and the dev-only guard.

## G3: new live runs

**Files:**
- `research_evaluation/live_verifier_v1/run_20261128T123033Z_depth12/`, `run_20261128T124217Z_depth12/`, `run_20261128T125350Z_depth12/`;
- `scan_anchors_g3/` (39 anchors);
- `README.md` section "Session 3 runs".

Commit `0a623af`.

**Commands:**
- **(a):** `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.
- **(b):** the same with `VERIFIER_SCAN_MODE=incremental VERIFIER_SCAN_ANCHOR_DIR=research_evaluation/live_verifier_v1/scan_anchors_g3`, run twice. The first run seeds the empty folder, because only incremental mode writes anchors; the second resumes from them.

| Run | Mode | Verified | Unverified | Mismatched | Partial scans | Anchors used | Wall time |
|---|---|---:|---:|---:|---:|---:|---:|
| 7 (a) `…T123033Z` | full | 27 | 13 | 0 | 12 | 0 | 679.8 s |
| 8 (b) seed `…T124217Z` | incremental | 27 | 13 | 0 | 12 | 0 | 678.7 s |
| 9 (b) resume `…T125350Z` | incremental | **39** | **1** | 0 | 0 | 39 | 49.8 s |

**Source:** `paper_v2_results/tables/live_verifier_runs_comparison.csv`.

**Verifier:** unmodified. Source SHA-256 `faea7227…` equals the committed file at `574e8d0`, with no uncommitted changes; compiled `3bbe98b5…` (`RUN_MANIFEST.json`).

**Cause of every proposal not verified** (`tables/live_verifier_not_verified_causes.csv`):
- **Run 7:** on-chain 1–12 have partial event scans. Each stops at the 5,000,000-block page budget, for example on-chain 1 at 20,465,217 of 21,071,766. The 13th is the draft (no on-chain id).
- **Run 9:** only the draft.

**Expected result:** if G1 and G2 succeeded, the brief expected 39 of 39 published proposals verified and the draft unverified. **Met** in incremental mode. In full mode the 12 long-history proposals stay unverified, because of the scan budget, not because of the data.

## G4: case file

`research_evaluation/repair_p32/CASE.md`, commit `8ffd6ad`. Its four parts:
- **Detection:** 6 live runs, 23 T7 runs and the T4 check all reported mismatched.
- **Diagnosis:** the reverted transaction stored as `CONFIRMED`, the C1 bug and its fix in commit `214a360`, and the 111-row scope check.
- **Correction:** the G1 statement and row count.
- **Re-verification:** the single-proposal report, T7 slot 23 and G3 runs 7–9 are all verified.

Each part cites its files.

## G5: H1 human-accuracy code

**Files:**
- `human_adjudication_v2/answer_adjudication_h1/accuracy.py` (new);
- `test_accuracy.py` (new, **7 tests**);
- the README section "Human accuracy, after the third reviewer".

Commit `b5004ec`.

**What it computes:**
- **Final labels:** the agreed label, else the third reviewer's resolution. A label from only one rater also needs a resolution.
- **Rejected:** unresolved disagreements and bad resolutions (exit 2, nothing written).
- **Counting:** only `yes` counts as correct.
- **`whole_answer_correct` per model and condition, with Wilson 95% intervals:** (a) over rated items; (b) over the planned denominator of 56 per cell, where the 22 excluded empty answers and missing labels count as not correct.
- **`reference_correct`:** its rate over rated items.

**Tests:** dummy labels only. A 6-item fixture checks exact counts for both denominators, and the real 426-item blank file is filled with random dummy labels. No file in `rater_1/`, `rater_2/` or `submissions/` was created or changed.

**Not verified:** any result on real ratings, because none exist.

## G6: writer pack

**Files:**
- `paper_v2_results/build_pack.py`:
  - new tables `proposal32_repair.csv`, `winner_tie_backfill.csv` and `winner_tie_backfill_summary.csv`;
  - run notes now mark runs that started after G1 and G2;
  - cause texts no longer say "not approved";
  - 10 new headline lookups.
- `test_build_pack.py`: +2 tests, **9/9**.
- `tables/*.csv`, `SOURCES.csv`, `pack_manifest.json`, `README.md`, `WRITER_NUMBERS.md`.

Commit `e8fa756`.

**Command:** `python research_evaluation/paper_v2_results/build_pack.py`. `WRITER_NUMBERS.md` has 0 lookups that are "not found".

## G7: T7 snapshot

**Command:** `python research_evaluation/live_verifier_repeated_t7/summarize.py --out research_evaluation/live_verifier_repeated_t7/snapshots/summary_20261128T131231Z`. Commit `c174b8e`. The scheduler was not stopped and has missed no slot.

| Measure | Value |
|---|---|
| Runs completed | 25 (2026-11-27 13:01 to 2026-11-28 13:01 UTC) |
| Missed / failed | 0 / 0 |
| Slots 0–22 (before G1) | 23 / 16 / 1 in every run |
| Slot 23, 12:01 (after G1, before G2) | 24 / 16 / 0 |
| Slot 24, 13:01 (after G1 and G2) | 27 / 13 / 0, the same as G3 run 7 |
| Verified rate, all 1,000 proposal-verifications | 0.58 |
| Median staleness / median / p95 duration per proposal | 18 blocks / 13.651 s / 32.635 s |

**Source:** `snapshots/summary_20261128T131231Z/summary.json` and `summary_runs.csv`.

**Caveat:** the series now spans a data correction. It must be reported as before and after 2026-11-28 11:56 UTC (G1) and 12:30 UTC (G2), not pooled as one condition.

## FINAL

### Test suites

All ran in this session with `POSTGRES_URL` and `DATABASE_URL` unset.

| Suite | Result |
|---|---|
| api-ai-server `.venv` `python -m unittest discover -s tests` | **308/308 OK** (no changes in this repo) |
| apps/api jest | **194 passed, 3 skipped**, 0 failed |
| packages/domain / application / blockchain-cyberchain | 5/5, 28/28, 19/19 |
| packages/contracts | **10/10 after the fix** (first run: 9/10; see below) |
| packages/database | 4 pass, 8 skipped (Postgres-gated; **not run**) |
| `CYBERDAO_FINAL_Q1_RESULTS/scripts/test_analysis` | 15/15 |
| H1 `test_kappa` + `test_accuracy` | 10 + 7 = 17/17 |
| `live_verifier_repeated_t7/test_t7.py` | 9/9 |
| `paper_v2_results/test_build_pack.py` | 9/9 |
| `repair_p32/test_repair.cjs` + `replay_backfill_g2/test_g2.cjs` | 6 + 6 = 12/12 |
| corpus_v2 pipeline / runner / freeze_questions | 6/6, 4/4, 5/5 |

**Contract test fix** (commit `adf9101`):
- **Symptom:** the edge-case suite failed 1–3 tests on every run before the fix (9 runs this session). Session 2 had 10/10.
- **Cause, found by logging gas and timestamps in a scratch copy:** `now()` used `provider.getBlock("latest")`. Ethers v6 briefly caches the latest block number, so right after another test's blocks it can return a stale block. `startsAt = now + 20` was then already in the past, and `createProposal` correctly reverted (`InvalidVotingPeriod`).
- **Fix:** `now()` now asks ganache directly. Only the test changed; the contract did not. The result was 10/10 in 10 consecutive runs.

### Commits and tags (local only)

**dao-platform**, branch `fix/c2-production-auth-guards`, after `paper-v4` (`fae088b`):

| Commit | Content |
|---|---|
| `adf9101` | Contract test: stale latest-block read |
| `ce5cd71` | G1 correction and records |
| `b3690c5` | G2 replay and snapshots |
| `0a623af` | G3 live runs 7–9 and anchors |
| `8ffd6ad` | G4 case file |
| `b5004ec` | G5 `accuracy.py` |
| `c174b8e` | G7 T7 snapshot |
| `e8fa756` | G6 writer pack |
| `41d0d18` | `PENDING_HUMAN.md` (content commit for paper-v5) |
| final commit | `release_commits_v5` in `CYBERDAO_FINAL_Q1_RESULTS/FINAL_REPRODUCIBILITY_MANIFEST.json`, plus this report. Tagged **`paper-v5`**. |

**api-ai-server:** no changes. **`paper-v5`** points to `1c26e54`, the same commit as `paper-v3` and `paper-v4`.

**Old tags:** `paper-v2`, `paper-v3` and `paper-v4` were not moved.

**Secret scan:** every commit passed the staged-diff secret scan (19 values, names only). Run logs `f4_logs/g3_*.log` are git-ignored (`*.log`), as in session 2.

### Push

`PUSH_ALLOWED: no`. Nothing was pushed. The commands are in `PENDING_HUMAN.md` item 3.

## What is not verified

- **Single RPC provider:** every live result used one provider; there is no independent second read.
- **Incremental runs:** tested only with anchors 11 minutes old.
- **Attempt 1's failure:** why the dev API restarted at 12:12:50 UTC.
- **H1:** accuracy on real ratings; none exist.
- **Database tests:** the Postgres-gated tests (8 database, 3 API).
- **Repository visibility on GitHub:** `gh` is not installed.
- **Reproduction:** Linux, macOS, a network clone and a third person (unchanged from session 2).
