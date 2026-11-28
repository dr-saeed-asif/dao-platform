# G2: governance replay that backfills winner/tie (approved, dev API)

Approval: `GOVERNANCE_REPLAY_BACKFILL (dev API, non-production, winner/tie): yes`, session-3 brief.

## What ran

`POST /v1/proposals/sync/governance {"full":true}` on the running dev API (`NODE_ENV=development`, `DEV_AUTH_BYPASS_ENABLED=true`), sent as the configured `DAO_ADMIN_ADDRESS`. `replay.cjs` refuses to send it otherwise. This is the existing `SyncGovernanceUseCase.execute(true)`; no code was changed for it.

| Attempt | Started (UTC) | Result | Record |
|---|---|---|---|
| 1 | 12:12:52 | Connection refused: the dev API's watch process had restarted the API at 12:12:50 (cause **not verified**). Nothing reached the API. | none (the script writes only after a response); noted here |
| 2 | 12:13:21 | HTTP 404: wrong path, without the API's global prefix `v1` | `replay_result.json` |
| 3 | 12:14:31 | **HTTP 201 after 931 s**: blocks 15,463,875–21,071,342, 5,608 batches; events applied: 110 assignments, 2 unassignments, 30 votes, 1 cancellation, 6 finalizations, 0 new proposals | `attempts/replay_result_attempt3.json` |

The replay finished at 12:30:02 UTC, between the T7 runs at 12:00 (ended 12:12:39) and 13:00, so no T7 run overlapped it. During a full replay the indexer checkpoint restarts from the deployment block, so any verification running at that time would pin to a lagging checkpoint.

## Snapshots and comparison

`snapshot.cjs` saves every proposal row plus the SQL side of each verifier comparison: votes count, active assignments, canonical events and option vote counts. `diff.cjs` compares two snapshots field by field.

| File | Taken (UTC) |
|---|---|
| `before_snapshot.json` | 11:58, after the G1 correction |
| `pre_replay_snapshot.json` | 12:12, just before the replay. `control_diff.json` (before vs pre-replay) shows **no** change. |
| `after_snapshot.json` | 12:30, after the replay |
| `diff.json` | pre-replay vs after |

**The six targets**, all filled. Every value equals the chain value in live run 4 (`../paper_v2_results/tables/live_finalized_proposals.csv`):

| On-chain id | winning_option before → after | tied before → after |
|---|---|---|
| 5 | NULL → 0 | NULL → true |
| 6 | NULL → 0 | NULL → true |
| 7 | NULL → 0 | NULL → false |
| 14 | NULL → 0 | NULL → true |
| 23 | NULL → 2 | NULL → false |
| 39 | NULL → 0 | NULL → false |

**Every other difference** (`diff.json`):
- **The six targets, `finalized_at`** (a compared column): it was the time the row was first indexed locally (2026-10-09 for 5, 6, 7, 14 and 23; 2026-11-08 08:46:14 for 39). It is now the finalization block's timestamp. The verifier compares only whether `finalized_at` is set (`blockchain-verification.service.ts`, `compare('finalized', …)`), so this cannot change an outcome. `updated_at` moved the same way.
- **Proposal 2** (cancelled): `cancelled_at` and `updated_at` changed from 2026-10-09 05:52 to the replay time, 2026-11-28 12:14:57. The replay applies `ProposalCancelled` with the current time (`sync-governance.use-case.ts`, `updateStatus(…, Cancelled, now)`). Neither column is compared, and `status` is unchanged. Still, the stored cancellation time is now the replay time, not the chain time. This is a side effect of the approved replay.
- **No other proposal** changed in any compared field: 0 entries in `unexpected_compared_changes` outside the six targets' `finalized_at`. This includes status, votes, assignments, event counts and option counts.
- **Assignment row 196** (G1) stayed `assigned = false`.

## Tests

`node --test test_g2.cjs` (6 tests): diff classification and the dev-only guard.
