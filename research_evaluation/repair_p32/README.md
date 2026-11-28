# G1: proposal 32 single-row correction (approved, option a, row 196 only)

The full case (detection, diagnosis, correction, re-verification) is in `CASE.md`. This file lists what is here and how it was produced. Approval: `PROPOSAL_32_TARGETED_CORRECTION (option a, row 196 only): yes`, session-3 brief.

## Files

| File | What it is | Command |
|---|---|---|
| `before/db_state.json` | Every `proposal_assignments` and `chain_transactions` row of proposal `d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21` (on-chain 32), read-only session | `node capture_state.cjs before/db_state.json` |
| `before/verifier_report.json` | Unmodified compiled verifier, depth 12, read-only DB | `node ../proposal32_repair_t4/verify_one.cjs d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21 before/verifier_report.json` |
| `before/reverted_tx_check.json` | Every `proposal_assignments` row (all proposals), joined to its transaction's on-chain receipt | `node reverted_tx_check.cjs before/reverted_tx_check.json` |
| `correction_result.json` | The exact statement, its parameters, the changed row count and the outcome | `node correction.cjs correction_result.json` |
| `after/db_state.json`, `after/verifier_report.json`, `after/reverted_tx_check.json` | The same three captures after the correction | as above, with `after/` |

Scripts: `lib.cjs` (connection, scrubbing; the DSN and RPC URL are read from `.env` and never written), `capture_state.cjs`, `correction.cjs`, `reverted_tx_check.cjs`. Tests: `node --test test_repair.cjs` (6 tests, fake DB client and fake receipts).

## The statement

One transaction. It commits only if exactly one row changed; any other count, or an error, rolls back.

```
BEGIN;
UPDATE proposal_assignments SET assigned = false, updated_at = now()
 WHERE id = $1 AND proposal_id = $2 AND transaction_hash = $3 AND member_address = $4
   AND assigned = true AND latest_evidence_id IS NULL
 RETURNING id, proposal_id, member_address, assigned, transaction_hash, latest_evidence_id, updated_at;
-- $1 = '196', $2 = 'd79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21',
-- $3 = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957',
-- $4 = '0x43b30c380b465d4fe632cadb7bbf0be8ea53a04b'
COMMIT;   -- only when rowCount = 1, else ROLLBACK
```

## Not changed

- No other row of any table. In particular, `chain_transactions` row 406 (the reverted transaction) still says `receipt_status = CONFIRMED`. The approval covers row 196 only, and the verifier does not compare that column. It is listed as a follow-up in `../PENDING_HUMAN.md`.
- No row was deleted. Row 196 is kept with `assigned = false`, so its history stays visible.
- No DB permissions were changed. The update ran as the API's own database role from `.env`.
