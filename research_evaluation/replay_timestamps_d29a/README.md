# D29a: event-derived timestamps in the governance replay (H1)

## The bug

`SyncGovernanceUseCase` stamped some event-derived times with the indexing clock (`new Date()`) instead of the event's block time:

| Event | SQL columns | Before | After the fix |
|---|---|---|---|
| `MemberAssigned` | `proposal_assignments.effective_from`, `updated_at` | replay time | block time |
| `MemberUnassigned` | `proposal_assignments.effective_from`, `updated_at` (`remove()` used `new Date()` internally) | replay time | block time (`remove(…, removedAt)`) |
| `VoteCast` | `votes.created_at` (new votes only; existing votes are `ON CONFLICT DO NOTHING`) | replay time | block time |
| `ProposalCancelled` | `proposals.cancelled_at`, `updated_at` | replay time | block time |
| `ProposalFinalized`, `ProposalCreated` | `finalized_at` / `created_at` | block time already | unchanged |

`chain_transactions.created_at` (`recordedAt`) is still the recording time. It records when this database learned of the transaction, not an event time, and existing rows are not changed by a replay.

An event whose `blockTimestamp` is not a decimal integer is now rejected, and the checkpoint is not advanced. This matches how finalization already handled a bad time.

**Code:**
- `packages/application/src/synchronization/sync-governance.use-case.ts`: `blockTime()`;
- `packages/application/src/ports/assignment-repository.ts`: optional `removedAt`;
- `packages/database/src/postgres-assignment.repository.ts`.

**Tests:**
- `packages/application/test/sync-governance.use-case.test.ts`, 3 new: block times for assign, unassign, vote and cancel; a second replay reproduces the same cancellation time; invalid timestamps are rejected. All 3 fail on the previous code and pass on the new.
- `packages/database/test/postgres-assignment-remove.test.ts`, 2 new: no database needed, Kysely `DummyDriver`.

**Not applied to the live database.** The replay was not rerun (brief H1). The running dev API keeps the old code until it is restarted.

## What the 2026-11-28 G2 replay actually rewrote (measured, read-only)

`node inspect.cjs inspection.json` (replay window 12:14:31–12:30:03 UTC):
- **Proposal 2:** `cancelled_at` = `updated_at` = 2026-11-28 12:14:57.279 UTC. Its `ProposalCancelled` event is at block 15,588,261, block time **2026-07-17 10:03:19 UTC**. The pre-replay value, 2026-10-09 05:52:34.413 UTC (`../replay_backfill_g2/pre_replay_snapshot.json`), was itself an earlier indexing time, not the chain time.
- **`proposal_assignments`:** **110 of 111 rows**, across 26 proposals, now have `effective_from` and `updated_at` inside the replay window. The exception is row 196, which has no chain event. **Session 3 did not report this:** the G2 snapshot compared assignment counts, not assignment timestamps, so `replay_backfill_g2/README.md` understates the side effects. The verifier compares only the count of active assignments, so no verification outcome changed.
- **Votes and `chain_transactions`:** 0 rows created or updated in the window.

## Restoring (needs a human decision; not executed)

- **Proposal 2:** exact statements in `../PENDING_HUMAN.md` item 8.
- **Assignments:** `node restore_plan.cjs <new folder>` writes the 110 conditioned `UPDATE`s that would restore the pre-replay times, and `restore_plan.json`.
  - **Source:** the pre-replay local capture `experiment_1_m4/run-01/sql_evidence.local.json` (SHA-256 in `restore_plan.json`). It holds all 111 rows and agrees exactly with the session-3 pre-replay capture of proposal 32's rows.
  - **Not committed:** the generated `restore_assignments.sql`, because it is derived from a git-ignored local file.
  - **Tests:** `node --test test_d29a.cjs`, 3 tests.
