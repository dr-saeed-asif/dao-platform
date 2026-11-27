# T4: proposal 32 (`d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21`): 10 active assignments in SQL, 9 on chain

## Before (saved)

- `before/db_rows.json`: all rows referencing the proposal, read-only (proposals, proposal_assignments, governance_events, chain_transactions, votes, proposal_options, proposal_artefacts).
- `before/chain_receipt_odd_assignment.json`: on-chain receipt of the extra assignment's transaction.
- `before/verifier_report.json`: unmodified compiled verifier, depth 12. The result is **mismatched**: `public.proposal_assignments.count` is 10 in the database and 9 on chain, pinned at the indexer checkpoint.
  - The compiled verifier SHA-256 is `10f9cd05d26b15978767151c92607707118d57d410e350245dc07c0659d07f09`. It is built from the working tree, which also contains the D8 freshness check. With no reference provider configured, that check does not change outcomes.

## Cause (verified)

- **Exactly one assignment row has no chain event:**
  - row `id=196`, member `0x43b30c…`, transaction `0xd5110675…`, written 2026-10-18 15:47 UTC;
  - `latest_evidence_id` is null;
  - the matching `chain_transactions` row says `receipt_status = CONFIRMED`.
- **On chain, that transaction reverted:** receipt `status = 0x0`, no logs, gas used 27,210 of 6,000,000, sent to the governance contract with selector `0xbbba6496`.
- **All other 9 rows** match the 9 `MemberAssigned` events of transaction `0x8dabf7…`.
- **This is the pre-fix C1 bug:** reverted writes were stored as confirmed. It was fixed in commit `214a360` ("reject reverted on-chain writes instead of storing them as CONFIRMED"). The row predates the fix.

## Repair: not applied

The task allows repair only by rebuilding from chain events with the existing sync use case. Neither available variant is acceptable:

1. **Incremental or full replay** (`SyncGovernanceUseCase.execute(true)`) only adds or updates rows from events. A row with no event is never removed, so the mismatch would remain.
2. **Clear and replay** (`ClearGovernanceDataUseCase` + full sync) deletes every proposal, assignment, vote, option, chain transaction and checkpoint (`postgres-operational-database.ts` `clearGovernanceData`). The replay then re-creates on-chain proposals as `onchain-<id>`, not their original UUIDs. That breaks the proposal IDs used by the frozen 133-question benchmark and the artefact links, and loses off-chain drafts. This conflicts with the rule not to modify frozen inputs.

So no repair was run, and there is no "after" report. The decision and the exact options are in `../PENDING_HUMAN.md` (T4).

## Scope check (verified)

Across all proposals, 109 assignments are active. Exactly one, row 196 above, has no active `MemberAssigned` chain event for its proposal and member (`before/all_proposals_phantom_assignment_check.json`). The C1 damage is limited to this row.
