# T5: why proposals stay unverified in run_20261127T081005Z_depth12

Source run: `research_evaluation/live_verifier_v1/run_20261127T081005Z_depth12/` (23 verified, 16 unverified, 1 mismatched). The run folder is unchanged.

## 12 partial event scans: the page budget, not a missing creation event (verified)

- **The premise does not hold.** All 12 proposals (on-chain IDs 1–12) have their `ProposalCreated` event indexed, canonical, at blocks 15,465,218–15,747,255. There are 39 `ProposalCreated` rows in total, all canonical, all from one contract.
- **Why the scans are partial:**
  - The verifier scans `eth_getLogs` from the creation block to the pin, in pages of 1,000 blocks, with at most 5,000 pages per proposal (`maxPages`). That is a 5,000,000-block window.
  - With the pin at about 21.03 million, these 12 proposals need 5.28–5.57 million blocks, so every scan stops with "Event scan page budget exhausted."
  - The verifier then reports `unverified`, which is the intended fail-safe.
- **Classification:** a deliberate bound in the verifier, not a correctness bug. The chain adds about 38,000 blocks per day (2.26 s per block), so more proposals will cross the bound over time. The next one, proposal 13 (created at block 18,707,272), crosses it in about 70 days at the current block rate; computed against the current checkpoint.
- **Not changed.** Raising the page size or page budget changes verifier outcomes and RPC load, so it is a design decision (see `../PENDING_HUMAN.md`, T5).

## 3 proposals with current checkpoint and complete scan: winner/tie never stored (verified)

- **Correction to the task's count:** there are 3 such proposals, not 4. The fourth unverified proposal outside the partial group is the draft, which has no on-chain ID and no checkpoint.
- **What the verifier sees:** on-chain IDs 14, 23 and 39 are `FINALIZED`. Their `winning_option` and `tied` comparisons are unverified because the database value is NULL.
- **Wider than these three:** all 6 finalized proposals (IDs 5, 6, 7, 14, 23, 39) have NULL `winning_option`/`tied` in SQL. Their `ProposalFinalized` events carry the values, and `finalized_at` is set. The other three (5, 6, 7) are also in the partial-scan group.
- **Cause:** before commit `e0a35f6` (2026-11-12), sync handled `ProposalFinalized` with `updateStatus` only. All six finalizations predate that commit, and incremental sync never replays old events.
- **Code status:** already fixed; current code calls `recordFinalization`. A regression test was added: "full replay backfills winner and tie for a proposal finalized before recordFinalization was used" (`packages/application/test/sync-governance.use-case.test.ts`). The application suite passes 28/28.
- **Data status: not repaired.** One full replay through the existing sync use case would fill the values, but the only trigger is an admin-authorised endpoint, and the replay rewrites the live read model. See `../PENDING_HUMAN.md` (T5).

## New live run

The unmodified verifier was run again, at depth 12, into a new folder under `live_verifier_v1/`. See `pack` table `live_verifier_runs.csv`. No data was repaired before it, so these causes still apply.
