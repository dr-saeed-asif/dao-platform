# Session report (T1–T11, FINAL), 2026-11-27

Scope: `E:\DAO\cyber-chain-work\dao-platform` and `E:\DAO\cyber-chain-work\api-ai-server1\api-ai-server`. Everything below was run and checked in this session unless it is marked **not verified**. Human actions are listed, by priority, in `PENDING_HUMAN.md`.

Rule compliance notes:
- **Frozen inputs** (3 PDFs, the 133 questions, gold, raw responses, existing run folders) were not modified. All new output is in new folders. The only edit to an existing run folder is the documented manifest correction of `live_verifier_v1/run_20261127T081005Z_depth12/RUN_MANIFEST.json`, made before this session's rules applied; the original values are kept under `manifest_correction`.
- **No human ratings, questions or labels** were written, and no governance content.
- **No patterns, scorers or prompts** were tuned.
- **Every failed or timed-out attempt** stays in the denominators.
- **No secret values** were printed or committed. Every commit passed a staged-diff check against the real `.env` values. Public on-chain addresses (contract, admin and sender wallets) are excluded from that check because anyone can read them on the chain; they already appeared in the committed D5 reports.
- **No files were deleted, no database permissions changed, nothing pushed.** `paper-v2` is untouched.

| Task | Status | Main output |
|---|---|---|
| T1 Credentials | done-pending-human | `credentials_audit_t1/CREDENTIALS_AUDIT.md` |
| T2 H1 sample + B2_SQL | done-pending-human | `human_adjudication_v2/answer_adjudication_h1/` |
| T3 B3 equal budget + 1,979 s cause | done | `CYBERDAO_FINAL_Q1_RESULTS/equal_budget_d6/b3/`, `paper_v2_results/notes/b3_original_1979s.md` |
| T4 Proposal 32 | done-pending-human (not repaired) | `proposal32_repair_t4/` |
| T5 Live unverified | done-pending-human | `live_unverified_t5/`, `live_verifier_v1/run_20261127T124757Z_depth12/` |
| T6 Bugs | done (a); done-pending-human (b) | `bugs_t6/`, `api-ai-server/tests/test_dao_proposal_limits.py` |
| T7 Repeated live verification | done (running) | `live_verifier_repeated_t7/` |
| T8 Corpus v2 pipeline | done-pending-human (no PDFs) | `corpus_v2/pipeline.py`, `freeze_corpus.py` |
| T9 Corpus v2 questions | done-pending-human (questions to write) | `corpus_v2/questions/` |
| T10 Corpus v2 runner | done (fixture only) | `corpus_v2/runner/run_corpus_v2.py` |
| T11 Results pack | done | `paper_v2_results/` |

## T1 Credentials: done-pending-human

**Files:** `research_evaluation/credentials_audit_t1/CREDENTIALS_AUDIT.md`.
**Commands:** a file scan of `api-ai-server/` and the zip; a name-only `.env` parse with SHA-256 comparison against both current `.env` files, URL parts compared separately.

**Findings (verified):**
- The obsolete `.env` and the zip's `.env` are identical.
- `RAG_DEV_TOKEN` equals the current `AI_SERVER_TOKEN` (dao) and `RAG_DEV_TOKEN`/`DAO_BACKEND_TOKEN` (AI).
- `POSTGRES_URL` uses the same host and database as today, but a different user and password.

**Pending:** rotate the token, disable or rotate the old role, then delete the obsolete copy (PENDING 1, 2, 6).

## T2 H1 sample: done-pending-human

**Files:** `build_sample.py`, `kappa.py`, `test_kappa.py`, `RATER_INSTRUCTIONS.md`, `README.md`, `templates/ANSWER_RATING_TEMPLATE.csv`; regenerated rater CSVs, evidence, manifest and the two zips (git-ignored).
**Commands:** `python build_sample.py`, `python make_handoff.py`, `python -m unittest test_kappa` (10/10 pass); a leak scan of both zips (0 hits).
**Numbers:** the same 56 questions (asserted against the previous manifest); 426 items (8 cells; 22 empty answers excluded); new column `reference_correct`; the required sentence added to the instructions.
**Pending:** send the zips (PENDING 5). The earlier 317-item version was committed in `dff5aaf`; whether it was handed out is unknown to the agent.

## T3 B3 equal budget: done

**Files:** `CYBERDAO_FINAL_Q1_RESULTS/equal_budget_d6/b3/` (raw, scored), `scripts/rerun_equal_budget.py` (raw folder and readable-column fingerprints), `paper_v2_results/notes/b3_original_1979s.md`.
**Numbers:** 4B B3 equal budget: 133 records, 19 failed (all TimeoutError at the 200 s case deadline), strict 14/133, proxy 20/133, median 74.6 s, max 200.4 s. The original 4B B3 had 26 failed (17 ReadTimeout at the 100 s per-call cap, 9 deadline), strict 13, proxy 18, max 1,979 s. Of the 26 originally failed questions, 8 now complete, and 1 more question gets a strict match (no losses). Source: `CYBERDAO_FINAL_Q1_RESULTS/equal_budget_d6/b3/scored/` and `paper_v2_results/tables/equal_budget_baselines.csv`. Scored with proxy and strict; added to `equal_budget_baselines.csv`.

**Cause of the 1,979 s case (written to the results README):**
- Single chat calls blocked while the runner process or host was suspended.
- **Confirmed:** a system sleep from 15:37 to 16:01 UTC (Windows Kernel-Power 42; time correction at 16:01:40). It explains the 16:02 pair.
- **Same mechanism, not verified:** for the 16:12 and 16:45 pairs there was no power event and no progress in any condition. A console stall is plausible because the runner was in a foreground console.
- **Corroborating:** Ollama logged the aborted requests (500 after 10m19s, 25m47s and 32m54s) at the exact second of each client timeout.

**Not verified:** the cause of the 16:12–16:45 stall. The B3 rerun recorded no SQL table fingerprints, because the C5 runtime role has column-level access only (T6b).

## T4 Proposal 32: done-pending-human (not repaired)

**Files:** `proposal32_repair_t4/` (README, `verify_one.cjs`, `before/` snapshot, receipt, verifier report, all-proposal check).

**Findings (verified):**
- Row 196 (member `0x43b30c…`, transaction `0xd5110675…`) is active in SQL with `chain_transactions.receipt_status = CONFIRMED`.
- On chain the transaction reverted: status `0x0`, 0 logs.
- It is the only active assignment of 109 without a chain event.
- The verifier reports **mismatched** (`proposal_assignments.count` 10 vs 9).

**Not repaired:** replay cannot remove the row, and clear+replay would re-create all proposals under new IDs, breaking frozen references. Options and the exact next step are in PENDING 7. There is no "after" report.

## T5 Live unverified: done-pending-human

**Files:** `live_unverified_t5/README.md`; regression test in `packages/application/test/sync-governance.use-case.test.ts`; new run `live_verifier_v1/run_20261127T124757Z_depth12/` (23 / 16 / 1, the same as run 2).

**Findings (verified):**
- **12 partial scans:** the creation events are indexed. The creation-to-pin span of 5.29–5.57M blocks exceeds the verifier's 5M-block budget. This is a fail-safe bound, not a bug. The next proposal crosses it in about 70 days.
- **"4" with current checkpoint and complete scan** is really 3 plus the draft. All 6 finalized proposals have NULL `winning_option`/`tied` because they predate commit `e0a35f6`. The code is fixed; a full replay would backfill them, but needs an admin-authorised endpoint (PENDING 8).

**Tests:** application 28/28.

## T6 Bugs: done (a), done-pending-human (b)

- **(a)** `limit=50` is accepted by current code through the full tool path. The frozen 01:03 failure is not reproducible: an uncommitted working tree, with no hash of that file. Fixed by tests: `tests/test_dao_proposal_limits.py`, 4/4.
- **(b)** The AI runtime role `cyberdao_ai_runtime` has no table-level `SELECT` on any of the 21 `public` tables. It has column-level grants on 5 tables, and nothing on `answers`. This is not a functional bug; it only affects research fingerprints. The exact GRANT, and a safer separate-role alternative, are in PENDING 15. Neither was applied.

## T7 Repeated live verification: done (running)

**Files:** `live_verifier_repeated_t7/` (`scheduler.cjs`, `summarize.py`, `test_t7.py`, README, `.gitignore`); `live_verifier_v1/run_live_verifier.cjs` (`LIVE_VERIFIER_OUT_DIR`, hashes at start).
**Tests:** 7/7.
**Started:** 2026-11-27 13:00:59 UTC, PID recorded in `state.json`; it ends 2026-12-04 13:00:59 UTC. Stop: create `STOP`.
**Not verified:** the full 7-day run, which only finishes after this session.

## T8 Corpus v2 pipeline: done-pending-human

**Files:** `corpus_v2/pipeline.py`, `freeze_corpus.py`, `incoming/README.md`, `tests/test_corpus_pipeline.py` (6/6).
`incoming/` is empty, so the pipeline was tested only on synthetic fixtures with a fake API.
**Not verified:** the real API path, including the on-chain publish. PENDING 10.

## T9 Corpus v2 questions: done-pending-human

**Files:** `corpus_v2/questions/templates/*.csv`, `freeze_questions.py`, `tests/test_freeze_questions.py` (5/5). PENDING 11.

## T10 Corpus v2 runner: done (fixture only)

**Files:** `corpus_v2/runner/run_corpus_v2.py`, `tests/test_corpus_v2_runner.py` (4/4: refusal without or after a changed freeze, gold never passed, timeouts and failures kept, resume, separate folder).
**Not verified:** the live engine (Ollama plus platform tools). PENDING 13.

## T11 Results pack: done

**Files:** `paper_v2_results/build_pack.py`, `README.md`, `tables/*.csv`, `SOURCES.csv`, `pack_manifest.json`. New tables: `proposal32_assignment_divergence.csv` and, once summarised, the T7 tables. The B3 rows and the third live run are included.

## FINAL

### 1. Test suites (all run in this session with POSTGRES_URL/DATABASE_URL unset, so the Postgres-gated tests that write to a database are skipped, not run against the live database)

| Suite | Result |
|---|---|
| api-ai-server, `python -m unittest discover -s tests` | **308/308 OK** |
| packages/domain | 5/5 |
| packages/application | 28/28 |
| packages/blockchain-cyberchain | 19/19 |
| packages/database | 4 pass, 8 skipped (Postgres-gated; updated, **not run**) |
| packages/contracts | 10/10 |
| apps/api jest, first full run | 180 passed, **1 failed** (`src/rpc/rpc.controller.spec.ts`, 77 s under heavy load from B3 inference, the T7 verifier and package builds), 3 skipped |
| apps/api jest, that spec alone | 42/42 |
| apps/api jest, full rerun | **181 passed, 3 skipped, 0 failed** |
| CYBERDAO_FINAL_Q1_RESULTS/scripts/test_analysis.py | 15/15 |
| H1 test_kappa.py | 10/10 |
| live_verifier_repeated_t7/test_t7.py | 7/7 |
| corpus_v2 tests (pipeline / freeze_questions / runner) | 6/6, 5/5, 4/4 |
| public_minimal_example | verifier table and scores REPRODUCED (working tree); scores also REPRODUCED from a fresh clone of the committed state with no AI repo. The verifier half on a fresh clone needs `npm ci` + build and was **not verified**. |

Not run: the 3 skipped API specs and the 8 skipped database tests (they need a disposable PostgreSQL), and the web app's Playwright tests.

### 2. Commits and tags (local only, not pushed)

api-ai-server (`feature/ai-backend-development`):
- `094ab25` Screen retrieved document text for injected instructions (D10)
- `1c26e54` Pin the inclusive DAO discovery limit with tests (T6a) **← tag `paper-v3`**

dao-platform (`fix/c2-production-auth-guards`):
- `4d617ab` Anchor indexer checkpoints with block hashes and finality confirmations (D9)
- `e12644a` Flag a stale or diverging RPC provider against an optional reference node (D8)
- `50851f0` Add contract edge-case tests and a Slither report (D13)
- `7323db9` Equal time budgets, B2+SQL baseline, hardware capture and portable scoring (D6, D7, D12, D15)
- `593fad1` Add B2_SQL to the H1 blinded rating sample and a reference_correct column (T2)
- `36bcf8d` Live verifier runs after D9, unverified-proposal analysis and hourly scheduler (T5, T7)
- `ee37db2` Corpus v2 tooling: ingestion pipeline, freezes and an equal-budget runner (T8-T10)
- `3d3eb84` Document credential exposure, proposal 32's phantom assignment and two reported bugs (T1, T4, T6)
- `346f346` Public guardrail evaluation on AgentDojo and a minimal reproduction example (D11, D14)
- `f7777b1` Equal-budget reruns of 4B B2 and B3 (D6, T3)
- `cba8592` Paper v2 results pack, regenerated roadmap figure and pending human actions (D16, D17, T11) = **content commit** recorded in the manifest
- the next commit adds `release_commits_v3` to `CYBERDAO_FINAL_Q1_RESULTS/FINAL_REPRODUCIBILITY_MANIFEST.json` and this report **← tag `paper-v3`**

`paper-v2` was not moved: dao `6e2fc12`, AI `3f037e6`. Pushing is item 3 in `PENDING_HUMAN.md`.

### 3. This report

Each task's files, commands, test results, numbers with their source files, unverified points and status are above.

### 4. PENDING_HUMAN.md

18 items in three priority groups. P1: rotate the shared token, disable the old database role, push, keep the host awake for T7, send the H1 packages.


