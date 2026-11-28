# Session report 2 (2026-11-28): F1–F11 and FINAL

Everything here was run and checked in this session unless it is marked **not verified**. Human actions are in `PENDING_HUMAN.md`, ordered by priority.

## Approvals

All eight approvals in the brief still read `yes/no`, the template text. Under the brief's rule ("treat anything not 'yes' as NO"), every approval was treated as **no**.

**Skipped:** F2, F3, F6 and F7 (both parts), F8 (both parts) and the push.

PENDING_HUMAN item 0 asks for the approvals to be filled in.

## Summary

| Task | Status | Result |
|---|---|---|
| F1 (D28) incremental verification | **done** | `VERIFIER_SCAN_MODE=incremental` resumes after a re-anchored stored anchor; the full scan remains the default. 10 new verifier tests and 3 env tests. |
| F2 (D19) proposal 32 correction | **skipped, not approved** | No data was changed. The SQL is ready in `PENDING_HUMAN.md` item 7. |
| F3 governance replay backfill | **skipped, not approved** | Winner/tie are still NULL for on-chain 5, 6, 7, 14, 23 and 39. |
| F4 new live run plus comparison | **done** | Run 4 (full scan): 23 / 16 / 1. Run 6 (incremental): 32 / 7 / 1. The comparison and cause tables are in the pack. |
| F5 T7 summary so far | **done** | 20 runs, 0 missed, 0 failed. Each run gave 23 / 16 / 1; verified rate 0.575. The scheduler was not stopped. |
| F6 (D22) B3 fingerprints with `answers` | **skipped, not approved** | |
| F7 (D25–D27) corpus v2 | **skipped, not approved** | `incoming/` is empty and no questions are frozen. |
| F8 (H1) kappa and human accuracy | **skipped, not approved** | No ratings have been returned. `kappa.py` has no resolutions input or accuracy output yet (`PENDING_HUMAN.md` item 13). |
| F9 (D14) `REPRODUCE.md` | **done** | Reproduced twice from clean clones. Doing so found and fixed a lockfile bug that broke `npm ci` on Windows and Linux. |
| F10 zero-vote note | **done** | `research_evaluation/notes/zero_vote_tie.md`. The contract was not changed. |
| F11 writer pack | **done** | Pack rebuilt; `WRITER_NUMBERS.md` is generated from the tables. |
| FINAL | **done**, except the push | Tests below; 9 commits plus the final commit; tag `paper-v4` on both repos; push commands in `PENDING_HUMAN.md` item 3. |

## F1 (D28): incremental verification

**Files:**
- `apps/api/src/ai/blockchain-verification.service.ts`
- `apps/api/src/ai/__tests__/blockchain-verification.spec.ts`
- `apps/api/src/config/env.validation.ts` and its spec
- `research_evaluation/live_verifier_v1/run_live_verifier.cjs`, which passes the mode through and appends the columns `scan_mode`, `scan_from_block`, `scan_start_block`, `scanned_through`, `anchor_status`, `anchor_block` and `anchor_written_block`
- `research_evaluation/live_verifier_repeated_t7/test_t7.py`

Commit `574e8d0`.

**Design:**
- **Anchor contents:** an anchor holds the chain-side event logs of one proposal, validated from its creation block through block N, plus block N's hash. SQL plays no part in an anchor; every run compares SQL against the full event set.
- **Choosing an anchor:** in incremental mode the verifier takes the newest anchor at or below the pin.
- **Checks before use:**
  - the file is intact: its `logs_sha256` matches;
  - its scope matches: chain, contract, on-chain id and creation block;
  - every log passes the same validation as a freshly fetched log;
  - block N's hash is still canonical.
- **Using it:** the scan then starts at N+1, and the page budget applies only to the new range.
- **Fallback:** any failed check gives `anchor.status = rejected` with a reason, and a full scan from the creation block.
- **Writing anchors:** an anchor is written only after the run's final pinned-block hash check passes, and only if no log page failed. Files are append-only (`wx`), one per block, and never overwritten.
- **Report fields:** `event_scan.scan_mode`, `scan_start_block`, `anchor`, `anchor_written`.
- **Default:** `full`, so existing behaviour, the API and T7 are unchanged unless the variables are set.

**Tests:** 10 new verifier tests, all passing:
- full mode is the default;
- the first incremental run writes an anchor;
- a resume scans only newer blocks and gives the same comparisons as a full scan;
- a history longer than 5,000,000 blocks completes over two runs;
- a tampered anchor is rejected;
- a non-canonical anchor is rejected;
- no anchor is written after a reorg;
- no anchor is written after a failed page;
- anchors are never overwritten;
- bad configuration is rejected.

The 3 new env-validation tests also pass.

**Verifier spec:** 82/82.

## F4: new live runs

All three runs used finality depth 12, all 40 proposals, and the committed D28 verifier.

**Commands:**
- Run 4: `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.
- Runs 5 and 6: the same with `VERIFIER_SCAN_MODE=incremental VERIFIER_SCAN_ANCHOR_DIR=research_evaluation/live_verifier_v1/scan_anchors_d28`.

The folders are in `research_evaluation/live_verifier_v1/`; commit `eca39ca`.

| Run | Mode | Verified / unverified / mismatched | Pin source: checkpoint | Partial scans | Staleness min / median / max | Wall time |
|---|---|---|---:|---:|---|---:|
| `run_20261128T082140Z_depth12` (4) | full | 23 / 16 / 1 | 39 | 12 | 13 / 20 / 26 | 706 s |
| `run_20261128T083329Z_depth12` (5) | incremental, seeding | 23 / 16 / 1 | 38 | 12 | 12 / 16 / 25 | 695 s |
| `run_20261128T084506Z_depth12` (6) | incremental, 39 anchors used | **32 / 7 / 1** | 37 | 0 | 12 / 23 / 26 | 50 s |

**Sources:**
- `paper_v2_results/tables/live_verifier_runs_comparison.csv`, which also includes runs 1–3 and is built from each run's `summary.json` and `verifier_results.csv`;
- causes: `paper_v2_results/tables/live_verifier_not_verified_causes.csv`, from `verifier_reports.json`.

**Causes for every proposal still not verified:**
- **Run 4 (full), 17 proposals:**
  - **Partial scans (12):** on-chain 1–12 have partial scans. Each scan covers exactly 5,000,000 blocks from creation, against creation-to-pin spans of 5.3–5.6M blocks. On-chain 5, 6 and 7 also have NULL winner/tie.
  - **NULL winner/tie only (3):** on-chain 14, 23 and 39.
  - **Draft (1):** never published, so it has no on-chain id.
  - **Mismatch (1):** on-chain 32, the phantom assignment row 196 from a reverted transaction (T4, repair not approved).
- **Run 6 (incremental), 8 proposals:**
  - **NULL winner/tie (6):** on-chain 5, 6, 7, 14, 23 and 39 (finalized before commit `e0a35f6`; backfill not approved).
  - **Draft (1).**
  - **Mismatch (1):** on-chain 32.
  - All 12 long-history scans now complete, and on-chain 1–4 and 8–12 verify.

**Provenance:**
- **Verifier source:** the SHA-256 in all three manifests (`faea7227…`) equals the committed file at `574e8d0`. Run 4 started at 08:21 UTC, before that commit, so its manifest lists the file as uncommitted.
- **Runner:** run 4's runner hash (`ca3e29b2…`) is the committed runner with LF line endings. I restored the file's original CRLF endings in the commit, which explains the different hash.

**Not verified:**
- **Trust model:** in incremental mode, history up to an anchor comes from the previous run against the same single RPC provider, 12 minutes earlier. The anchor's block hash is re-checked, but this is not an independent read.
- **Other runs:** no incremental run with older anchors, and no second provider.

## F5: T7 summary so far

**Change:** `summarize.py` has a new `--out <new folder>` option, which refuses an existing folder (one new test; `test_t7.py` 9/9).

**Snapshot:** taken with `python research_evaluation/live_verifier_repeated_t7/summarize.py --out research_evaluation/live_verifier_repeated_t7/snapshots/summary_20261128T084626Z`.

**Gitignore:** the T7 patterns are now anchored to the folder root, so the snapshot is tracked; the live files stay ignored. Commit `083b7ab`.

| Measure | Value |
|---|---|
| Runs completed | 20 (2026-11-27 13:01 to 2026-11-28 08:01 UTC) |
| Slots missed / failed | 0 / 0 |
| Outcome counts per run | 23 verified / 16 unverified / 1 mismatched in **every** run |
| Verified rate, all 800 proposal-verifications | 0.575 |
| Median staleness | 18 blocks |
| Median / p95 duration per proposal | 13.658 s / 33.17 s |

**Source:** `snapshots/summary_20261128T084626Z/summary.json` and `summary_runs.csv`, the per-run rows.

**Scheduler:** still running (PID 29832) and not stopped. From the 09:00 UTC slot onwards, each run loads the D28 verifier (in full mode, so its outcomes are unchanged) and the runner with the extra CSV columns. Each run's manifest records the hashes it loaded.

## F9 (D14): reproduction guide

**Files:**
- `research_evaluation/public_minimal_example/REPRODUCE.md` (new);
- `README.md`: the build step was incomplete. It needs `npm run build:packages` before the API build, or the API build fails with `Cannot find module '@dao-platform/blockchain-cyberchain'`;
- `package-lock.json`.

Commits `5dd37f7`, `444cd8a`, and the disk figure in `cb53fe0`.

**Bug found:** `npm ci` from a clean clone fails on Windows and Linux with `EBADPLATFORM fsevents`. The cause was the lockfile entry `node_modules/ganache/node_modules/fsevents`: extraneous, not optional, and darwin-only. It has been in the lockfile since `d38d20d`, so it affects `paper-v2` and `paper-v3`. Removing only that entry fixes it.

**Verified twice from clean `git clone`s:**
- **Clone 1 (at `574e8d0`):** I found the bug here, applied the lockfile fix and ran every step.
- **Clone 2 (at `444cd8a`):** steps 1–6 run exactly as written in `REPRODUCE.md`.

| Step | Exit | Time (clone 2) |
|---|---|---:|
| `npm ci --no-audit --no-fund` | 0 | 74 s |
| `npm run build:packages` | 0 | 18 s |
| `npm run build --workspace=api` | 0 | 12 s |
| `run_verifier_fixtures.cjs` | 0, `REPRODUCED` (15/16 single provider, 16/16 with reference) | 2 s |
| `analyze.py strict` | 0 | 3 s |
| `check_scores.py` | 0, `REPRODUCED` (1,862 rows, 0 differ) | under 1 s |

`git status` was clean after step 5, and the clone takes 1.3 GB on disk.

**Host:** Windows 11, Node 22.14.0, npm 11.3.0, Python 3.13.2.

**Not verified:** Linux and macOS hosts, a network clone, and a third person (`PENDING_HUMAN.md` item 16).

## F10: zero-vote finalization note

**File:** `research_evaluation/notes/zero_vote_tie.md`, commit `7c53090`.

**Code:** `CyberDAOGovernance.sol` lines 212–243 at `d38d20d`. With every count at 0, option 1 meets `count == highestVoteCount && optionIndex > 0` (line 229), so a zero-vote proposal finalizes as `tied = true` with winner 0.

**Slither:** three Medium `uninitialized-local` findings (lines 220–222) and one Low `timestamp` finding.

**Live chain:** on-chain 5, 6 and 14 are zero-vote and finalized as tied (`tables/live_finalized_proposals.csv`).

The contract was not changed.

## F11: writer pack

**Files:**
- `paper_v2_results/build_pack.py`, which gains the comparison table, the cause classifier, the finalized-proposals table, the T7 snapshot source and the `WRITER_NUMBERS.md` generator;
- `test_build_pack.py` (new, 7/7);
- `tables/*.csv`, `SOURCES.csv`, `pack_manifest.json`, `README.md`, `WRITER_NUMBERS.md`.

Commit `cb53fe0`.

**Command:** `python research_evaluation/paper_v2_results/build_pack.py`.

**`WRITER_NUMBERS.md`** has 22 headline lookups and 6 T7 headline lookups, none unresolved. It also lists every numeric cell of the 14 summary tables, with table, row and column.

## FINAL

### 1. Test suites

All suites ran in this session with `POSTGRES_URL` and `DATABASE_URL` unset.

| Suite | Result |
|---|---|
| api-ai-server, `.venv` `python -m unittest discover -s tests` | **308/308 OK** (no changes in this repo this session) |
| apps/api jest, full run after F1 | **194 passed, 3 skipped, 0 failed** (paper-v3: 181; +10 verifier, +3 env) |
| apps/api verifier spec alone | 82/82 |
| packages/domain / application / blockchain-cyberchain / contracts | 5/5, 28/28, 19/19, 10/10 |
| packages/database | 4 pass, 8 skipped (Postgres-gated; **not run**) |
| `CYBERDAO_FINAL_Q1_RESULTS/scripts/test_analysis` | 15/15 |
| H1 `test_kappa` | 10/10 |
| `live_verifier_repeated_t7/test_t7.py` | 9/9 |
| `paper_v2_results/test_build_pack.py` | 7/7 |
| corpus_v2 pipeline / freeze_questions / runner | 6/6, 5/5, 4/4 |
| Public minimal example from a clean clone | `REPRODUCED` (both halves) |

**Run location:** `test_analysis` and `test_kappa` must run from their own folders. Run from the repo root, they fail to import (1 error each); run from their folders, they pass.

**Not run:**
- the 3 skipped API specs and the 8 skipped database tests, which need a disposable PostgreSQL;
- the web app's Playwright tests.

### 2. Commits and tags (local only)

**dao-platform**, branch `fix/c2-production-auth-guards`, after `paper-v3` (`8f02b53`):

| Commit | Content |
|---|---|
| `574e8d0` | F1 incremental scan (D28): verifier, tests, env validation, runner columns, T7 `--out` |
| `5dd37f7` | Lockfile: drop the extraneous darwin-only `fsevents` entry |
| `444cd8a` | F9 `REPRODUCE.md`, README build step |
| `eca39ca` | F4 live runs 4–6 and scan anchors |
| `083b7ab` | F5 T7 snapshot, anchored `.gitignore` |
| `7c53090` | F10 zero-vote note |
| `cb53fe0` | F11 pack, `WRITER_NUMBERS.md` |
| `52a21a6` | `PENDING_HUMAN.md` (content commit for paper-v4) |
| final commit | `release_commits_v4` in `CYBERDAO_FINAL_Q1_RESULTS/FINAL_REPRODUCIBILITY_MANIFEST.json`, plus this report. Tagged **`paper-v4`**. |

**api-ai-server**, branch `feature/ai-backend-development`: no changes this session. **`paper-v4`** points to `1c26e54`, the same commit as `paper-v3`.

**Old tags:** `paper-v2` (dao `6e2fc12`, AI `3f037e6`) and `paper-v3` (dao `8f02b53`, AI `1c26e54`) were not moved.

**Secret scan:** every commit passed the staged-diff secret scan (names only, no values printed).

### 3. Push

`PUSH_ALLOWED` was not `yes`, so nothing was pushed. The commands are in `PENDING_HUMAN.md` item 3.

**Repository visibility:** the brief says dao-platform is private. The paper-v3 session recorded it as public. This session could not check (`gh` is not installed), so it is **not verified**.

## What is not verified

- **Incremental mode:** only against a single RPC provider, with anchors 12 minutes old.
- **Reproduction:** Linux, macOS, a network clone and a third person.
- **Database:** the Postgres-gated tests, and every action that changes the database (F2, F3, F6).
- **Corpus v2 (F7) and H1 agreement and accuracy (F8):** no inputs exist yet.
- **Repository visibility on GitHub.**
