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

## Files

| File | Contents |
|---|---|
| `run_live_verifier.cjs` | Runner (`node research_evaluation/live_verifier_v1/run_live_verifier.cjs [depth]`, from `dao-platform/`, after `nest build`) |
| `run_*/verifier_results.csv` | One row per proposal: status, pin source, head, pinned block, block hash, staleness, checkpoint status and lag, scan status, mismatched fields, errors |
| `run_*/verifier_reports.json` | Full verifier reports (URLs stripped) |
| `run_*/summary.json` | Outcome, pin-source, checkpoint and scan counts |
| `run_*/RUN_MANIFEST.json` | Commit and file hashes, invocation, SHA-256 of the RPC URL (the URL itself is not recorded), output hashes |
