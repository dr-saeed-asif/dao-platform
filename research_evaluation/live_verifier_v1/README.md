# D5: live verifier run with finality depth

The compiled, unmodified `BlockchainVerificationService` checked every proposal in the database (40) against the live CyberChain (chain ID 1212, Besu, about 2.26 s per block).
- **Chain access:** no RPC override and no injected SQL snapshot.
- **Database:** read-only; the verifier opened its own REPEATABLE READ transaction for each proposal.
- **Finality depth:** 12 blocks, about 27 s. The chain does not support the `finalized` block tag, and no depth was configured, so 12 was chosen for this run.

Run: `run_20261127T074331Z_depth12/` (2026-11-27 07:43–07:55 UTC).

## Verifier version

| | |
|---|---|
| Last commit touching the verifier | `052aca40d3b4465cb16a73539f3761d2fb699eaa` |
| Repository HEAD (= tag `paper-v2`) | `6e2fc12304df530225bbd67a5f0ccf79db24a56c` |
| Source SHA-256 (identical to the commit's copy; no uncommitted changes) | `954aa5f1…6de` |
| Compiled `dist/…/blockchain-verification.service.js` SHA-256 | `345d4b6f…ccc` |

All full hashes are in `RUN_MANIFEST.json`.

## Outcomes (40 proposals)

| Outcome | n |
|---|---:|
| verified | 3 |
| unverified | 36 |
| mismatched | 1 |

- **Pinned block:** `head − 12` for all 39 published proposals (`pin_source = finalized_head`), so `staleness_blocks = 12` everywhere. 39 distinct pins, each with its block hash, are in `verifier_results.csv`.
- **The draft** has no on-chain ID. It is reported as unverified with no pin and no chain call.
- **Why 36 are unverified:**
  - The indexer checkpoint was 0–11 blocks ahead of the pinned block, `ahead` in 35 cases and `lagging` in 1. The indexer follows the head while the verifier stays 12 blocks behind, so SQL describes a newer state than the checked block. The verifier fails safe and reports `unverified`.
  - The indexer writes `processed_block_hash = NULL`. A checkpoint without a hash is never trusted to choose the pin, so the `min(head − depth, checkpoint)` path was not used live.
  - The 3 verified proposals happened to have the indexer exactly at the pinned block.
- **Mismatched:** proposal `d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21` (on-chain ID 32).
  - `public.proposal_assignments.count` is 10 in SQL but `assignedMemberCount` is 9 on chain.
  - The complete event scan finds exactly 9 `MemberAssigned` events for 9 distinct members, about 1.7 million blocks before the pin. This is a real SQL/chain divergence, not timing.
- **Event scans:** 12 were partial because the page budget ran out. Those proposals have no indexed creation event, so the scan starts at the deployment block.

## Run 2 (after D9: checkpoint hashes and indexer confirmations)

Run: `run_20261127T081005Z_depth12/` (2026-11-27 08:10–08:22 UTC). Same unmodified verifier (`052aca4`) and depth 12. The indexer now writes `processed_block_hash` and stops at head − 12 (`INDEXER_CONFIRMATIONS` defaults to `VERIFIER_FINALITY_DEPTH`).

| Outcome | Run 1 | Run 2 |
|---|---:|---:|
| verified | 3 | 23 |
| unverified | 36 | 16 |
| mismatched | 1 | 1 |
| `pin_source = indexer_checkpoint` | 0 | 38 |
| checkpoint `current` | 3 | 39 |

- **Still unverified (16):**
  - 12 have partial event scans (page budget; no indexed creation event).
  - 3 have a finalized proposal whose `winning_option`/`tied` are unverified.
  - 1 is the draft.
- **Mismatch:** the same SQL/chain assignment divergence on proposal `d79ac7ba…`.
- **Staleness:** 12–27 blocks, now set by the checkpoint.
- **Manifest correction:** this run's manifest was first written at the end, after later verifier edits (D8). It has been corrected to the start-of-run state, with the end-of-run values kept under `manifest_correction`. The runner now captures hashes at start.

## Files

| File | Contents |
|---|---|
| `run_live_verifier.cjs` | Runner (`node research_evaluation/live_verifier_v1/run_live_verifier.cjs [depth]`, from `dao-platform/`, after `nest build`) |
| `run_*/verifier_results.csv` | One row per proposal: status, pin source, head, pinned block, block hash, staleness, checkpoint status and lag, scan status, mismatched fields, errors |
| `run_*/verifier_reports.json` | Full verifier reports (URLs stripped) |
| `run_*/summary.json` | Outcome, pin-source, checkpoint and scan counts |
| `run_*/RUN_MANIFEST.json` | Commit and file hashes, invocation, SHA-256 of the RPC URL (the URL itself is not recorded), output hashes |
| `scan_anchors_d28/<chain>_<contract>_<on-chain id>/<block>.json` | D28 scan anchors written by runs 5 and 6: the chain-side logs of one proposal, validated through `<block>`, with that block's hash. The files are append-only and never overwritten. |

## Session 2 runs (F4, D28), 2026-11-28, finality depth 12

| Run | Scan mode | Verified | Unverified | Mismatched | Partial scans | Wall time |
|---|---|---:|---:|---:|---:|---:|
| `run_20261128T082140Z_depth12` (run 4) | full (default) | 23 | 16 | 1 | 12 | 706 s |
| `run_20261128T083329Z_depth12` (run 5) | incremental, no anchors yet | 23 | 16 | 1 | 12 | 695 s |
| `run_20261128T084506Z_depth12` (run 6) | incremental, 39 anchors used | 32 | 7 | 1 | 0 | 50 s |

- **Invocation:**
  - Run 4: `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.
  - Runs 5 and 6: the same command with `VERIFIER_SCAN_MODE=incremental VERIFIER_SCAN_ANCHOR_DIR=research_evaluation/live_verifier_v1/scan_anchors_d28`.
- **Verifier:** the source hash in all three manifests equals the committed D28 file. Run 4 started before the commit, so its manifest lists the file as uncommitted.
- **Runner:** run 4's runner hash is the same file with LF line endings; the committed copy uses CRLF.
- **Still not verified in run 6:**
  - 6 finalized proposals with NULL `winning_option`/`tied` in SQL (on-chain 5, 6, 7, 14, 23, 39).
  - The draft.
  - The proposal 32 mismatch.
  - Causes per proposal: `../paper_v2_results/tables/live_verifier_not_verified_causes.csv`.
- **Trust caveat:** in incremental mode, events up to an anchor come from an earlier run against the same single RPC provider. The anchor's block hash is re-read and must still be canonical, and the file's integrity is checked. It is not an independent second read.

## Session 3 runs (G3), 2026-11-28, finality depth 12, after the data corrections

These runs started after the G1 correction of proposal 32 (11:56 UTC, `../repair_p32/`) and the G2 governance replay that backfilled winner/tie (finished 12:30 UTC, `../replay_backfill_g2/`).

| Run | Scan mode | Verified | Unverified | Mismatched | Partial scans | Wall time |
|---|---|---:|---:|---:|---:|---:|
| `run_20261128T123033Z_depth12` (run 7, G3 a) | full (default) | 27 | 13 | 0 | 12 | 680 s |
| `run_20261128T124217Z_depth12` (run 8, G3 b, seed) | incremental, new anchor folder, no anchors yet | 27 | 13 | 0 | 12 | 679 s |
| `run_20261128T125350Z_depth12` (run 9, G3 b, resume) | incremental, 39 anchors used | **39** | **1** | 0 | 0 | 50 s |

- **Invocation:**
  - Run 7: `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.
  - Runs 8 and 9: the same with `VERIFIER_SCAN_MODE=incremental VERIFIER_SCAN_ANCHOR_DIR=research_evaluation/live_verifier_v1/scan_anchors_g3`.
  - Logs: `f4_logs/g3_incremental_seed.log` and `f4_logs/g3_incremental_resume.log`.
- **Fresh anchors:** `scan_anchors_g3/` was empty before run 8. Run 8 wrote 39 anchors and run 9 used all 39. Incremental mode writes anchors; full mode does not.
- **Verifier:** all three manifests give source SHA-256 `faea7227…`, equal to the committed file at `574e8d0`, with no uncommitted changes. The compiled SHA-256 is `3bbe98b5…`.
- **Not verified:**
  - Run 7 (full): 12 partial event scans (on-chain 1–12, each reaching the 5,000,000-block page budget) and the draft.
  - Run 9 (incremental): only the draft. All 39 published proposals are verified.
  - Causes per proposal: `../paper_v2_results/tables/live_verifier_not_verified_causes.csv`.
- **Pin source:** in run 7, two proposals (on-chain 12 and 13) report `finalized_head` instead of `indexer_checkpoint`. In both, the checkpoint was `current` with lag 0, at the same height as the finalized head.
- **T7 overlap:** none. The T7 slots at 12:00 and 13:00 ran 12:01–12:12 and from 13:00; runs 7–9 ran 12:30–12:54.
- **Trust caveat:** as in session 2. Incremental history up to an anchor comes from run 8, 11 minutes earlier, against the same single RPC provider.
