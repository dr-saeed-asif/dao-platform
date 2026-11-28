# Case file: proposal 32, one phantom member assignment

**Proposal:** `d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21`, on-chain id 32, governance contract `0x51b43885…5d21`, chain 1212.

**Summary:**
- **What went wrong:** SQL held 10 active member assignments; the chain held 9.
- **Cause:** the extra row came from a transaction that **reverted** on chain but was stored as confirmed. This was a platform bug, fixed on 2026-11-10.
- **Correction:** the one row was switched off with a single approved `UPDATE`.
- **Result:** every later verification of the proposal is `verified`.

All paths are relative to `research_evaluation/`.

## 1. Detection

The live verifier compares SQL with the chain at a pinned block (finality depth 12). It reported proposal 32 as **mismatched** in every run before the correction. The only mismatched field was `public.proposal_assignments.count`: 10 in SQL, 9 on chain.

| Runs | Count | Result | Source |
|---|---:|---|---|
| Live runs 1–3 (2026-11-27, 07:43, 08:10, 12:47 UTC) | 3 | mismatched | `live_verifier_v1/run_20261127T074331Z_depth12`, `…T081005Z…`, `…T124757Z…`, each `verifier_results.csv` |
| Live runs 4–6 (2026-11-28, 08:21, 08:33, 08:45 UTC; full and incremental scans) | 3 | mismatched | `live_verifier_v1/run_20261128T082140Z_depth12`, `…T083329Z…`, `…T084506Z…` |
| T7 hourly runs, slots 0–22 (2026-11-27 13:01 to 2026-11-28 11:01 UTC) | 23 | mismatched | `live_verifier_repeated_t7/runs/run_*/verifier_results.csv` |
| T4 single-proposal check (before the repair) | 1 | mismatched | `proposal32_repair_t4/before/verifier_report.json` |

In total there were 29 run-level detections plus the T4 check, and no run in that period reported proposal 32 as anything else. It was the only mismatched proposal in every one of them (`paper_v2_results/tables/live_verifier_runs_comparison.csv`, column `mismatched_n` = 1).

## 2. Diagnosis

From `proposal32_repair_t4/README.md` and its `before/` files, re-checked in this session:

- **The extra row:** `proposal_assignments.id = 196`, member `0x43b30c38…a04b`, transaction `0xd5110675…9957`. It was written 2026-10-18 15:47 UTC and has `latest_evidence_id` NULL.
- **On-chain matches:** the other 9 rows match the 9 `MemberAssigned` events of transaction `0x8dabf7…`. Row 196 has no `MemberAssigned` event for its proposal and member (`proposal32_repair_t4/before/all_proposals_phantom_assignment_check.json`).
- **On chain, the transaction reverted:** receipt `status = 0x0`, no logs, gas used 27,210 (`proposal32_repair_t4/before/chain_receipt_odd_assignment.json`).
- **In SQL it was recorded as confirmed:** `chain_transactions.id = 406` has `receipt_status = CONFIRMED` (`before/db_state.json` in this folder).
- **The bug (C1):** the chain wrapper's `callMutableMethod` resolves with the mined receipt even when the transaction reverted. Only `publishProposal` checked the status, so `assignMembers`, `unassignMember` and `cancelProposal` reported `CONFIRMED`, and the use cases wrote DB state for reverted transactions.
- **The fix:** commit `214a360` (2026-11-10), "fix(governance): reject reverted on-chain writes instead of storing them as CONFIRMED (C1)".
  - `assertMined()` was added to every write path in `packages/blockchain-cyberchain/src/cyberchain-governance.gateway.ts`.
  - `ChainTransactionRevertedError` is now mapped to `TRANSACTION_REVERTED` before any DB write, in `packages/application/src/membership/assign-members.use-case.ts` and the unassign and cancel use cases.
  - Tests are in `packages/application/test/chain-write-reverts.use-case.test.ts`.
  - The commit did not repair historical rows; row 196 predates it by 23 days.
- **Scope:** every `proposal_assignments` row (111 rows, 27 distinct transactions, all proposals) was checked against its on-chain receipt. 110 come from successful transactions and exactly 1 (row 196) from a reverted one; 0 receipts were missing (`before/reverted_tx_check.json`). The C1 damage to assignments is limited to this row.
- **Why a replay cannot fix it:** the governance replay only adds or updates rows from chain events, and a row with no event is never touched. Clearing and replaying would re-create proposals under new IDs (`proposal32_repair_t4/README.md`, "Repair: not applied").

## 3. Correction

- **Approval:** `PROPOSAL_32_TARGETED_CORRECTION (option a, row 196 only): yes`, session-3 brief.
- **Applied:** 2026-11-28 11:56:39 UTC, by `repair_p32/correction.cjs`, in one transaction.

```
UPDATE proposal_assignments SET assigned = false, updated_at = now()
 WHERE id = '196' AND proposal_id = 'd79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21'
   AND transaction_hash = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957'
   AND member_address = '0x43b30c380b465d4fe632cadb7bbf0be8ea53a04b'
   AND assigned = true AND latest_evidence_id IS NULL
```

- **Result:** `rowCount = 1`, committed. The script commits only on exactly 1 and otherwise rolls back. The returned row shows `assigned = false` (`correction_result.json`).
- **Before:** 10 rows, 10 active (`before/db_state.json`). **After:** 10 rows, 9 active (`after/db_state.json`). The row is kept, not deleted.
- **Not changed:** `chain_transactions` row 406 still says `CONFIRMED`. It is outside the approved scope and not compared by the verifier; it is a follow-up in `PENDING_HUMAN.md`.
- **Re-check after the correction:** still 111 rows; the only row from a reverted transaction is 196, now inactive; 0 active rows come from reverted transactions (`after/reverted_tx_check.json`).
- **After the G2 governance replay at 12:30 UTC:** the same result (`after_replay/reverted_tx_check.json`, `after_replay/db_state.json`). The replay did not re-activate row 196 (`replay_backfill_g2/after_snapshot.json`, `assignment_196`).

## 4. Re-verification

| Check | Time (UTC) | Proposal 32 | Source |
|---|---|---|---|
| Single proposal, before | 11:56 | **mismatched** (SQL 10, chain 9; pin 21,070,852) | `before/verifier_report.json` |
| Single proposal, after | 11:57 | **verified** (SQL 9, chain 9; pin 21,070,864) | `after/verifier_report.json` |
| T7 hourly run, slot 23 | 12:01 | verified | `live_verifier_repeated_t7/runs/run_20261128T120102Z_depth12/` |
| G3 (a) full scan, all 40 | 12:30–12:41 | verified | `live_verifier_v1/run_20261128T123033Z_depth12/` |
| G3 (b1) incremental seed, all 40 | 12:42–12:53 | verified | `live_verifier_v1/run_20261128T124217Z_depth12/` |
| G3 (b2) incremental resume, all 40 | 12:53–12:54 | verified | `live_verifier_v1/run_20261128T125350Z_depth12/` |

- **Verifier build:** both single-proposal reports used the same compiled verifier (SHA-256 `3bbe98b5…`, recorded in each report).
- **G3 runs:** these ran after both G1 and the G2 replay, and **none** had a mismatched proposal. The full scan gave 27 verified and 13 unverified: 12 partial scans and the draft. The incremental resume gave 39 of 39 published proposals verified, with only the draft unverified (`paper_v2_results/tables/live_verifier_runs_comparison.csv`).

**Not verified:** reading with a second, independent RPC provider. Every check here used the single configured endpoint.

## 5. Transaction record 406 (session 4, H2): approved, **not applied**

- **Approval:** `TX_406_CORRECTION (mark transaction record 406 as failed, matching its receipt): yes`, session-4 brief.
- **Script:** `tx406.cjs`. Tests in `test_repair.cjs`: 11/11, 5 of them for this step.
- **Before:** row 406 has `receipt_status = CONFIRMED`; the on-chain receipt has status `0x0`, 0 logs. The schema allows `PENDING`, `CONFIRMED`, `REVERTED` and `UNKNOWN` (`chain_transactions_receipt_status_ck`), so "failed" is `REVERTED` (`tx406/before_state.json`). The verifier reports proposal 32 as **verified** at pin 21,074,742 (`tx406/before_verifier_report.json`).
- **Statement**, one transaction, which commits only if exactly 1 row changes (`tx406/correction_result.json`):

  ```
  UPDATE chain_transactions SET receipt_status = 'REVERTED', updated_at = now()
   WHERE id = '406' AND transaction_hash = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957'
     AND proposal_id = 'd79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21' AND receipt_status = 'CONFIRMED'
     AND operation = 'ASSIGN_MEMBERS' AND block_number = '19347983' AND gas_used = '27210'
  ```

- **Result:** **rolled back**, 2026-11-28 14:22:31 UTC: `permission denied for table chain_transactions`. The API's database role has `SELECT`, `INSERT` and `DELETE` on the table but no `UPDATE`, not even on `receipt_status` (`tx406/privileges.json`, read-only check). The agent may not change DB permissions, so this step needs a DBA (`../PENDING_HUMAN.md` item 7).
- **After:** row 406 is unchanged (`tx406/after_state.json`). The unmodified verifier still reports proposal 32 as **verified**, at pin 21,074,755 (`tx406/after_verifier_report.json`). This column is not compared by the verifier, so applying the update later cannot change that result.
