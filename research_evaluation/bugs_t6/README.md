# T6: two reported bugs

## (a) `list_dao_proposals` rejected `limit=50` with "limit must be between 1 and 50"

- **Where the failure is recorded:** `CYBERDAO_FINAL_Q1_RESULTS/evidence/source_records.json`, the frozen preflight written 2026-11-11 01:03 by `run.py`. It is left unchanged (frozen input).
- **Current code is correct (verified):**
  - `_validate()` in `app/business/governance/dao_proposals.py` checks `1 <= limit <= 50`, inclusive.
  - Called through the full agent-tool path, `limit=50` succeeds and reaches SQL as 50, while `51` and `0` are rejected before SQL.
  - New tests in `api-ai-server/tests/test_dao_proposal_limits.py` (4 tests, all pass) pin the boundary for `list_dao_proposals` and `search_dao_proposals`.
- **Why the frozen run failed: not determinable (not verified).**
  - The committed versions before and after (`9c27c8a`, `512f461`) have the same check; they differ only in line endings.
  - The live campaign recorded today's exact file hash (`3ec7fbde…`).
  - The 01:03 preflight ran on an uncommitted AI working tree (`REPRODUCIBILITY_MANIFEST.json`: "current_sources_are_uncommitted": true) whose version of this path was not hashed.
- **Consequence:** every baseline that uses the frozen records, including B2_SQL, sees `list_dao_proposals` as a failed tool. That is consistent across conditions and is reported as such.

## (b) The AI database role cannot read `public.answers`

- **Verified with a read-only connection as the AI service's role `cyberdao_ai_runtime`:**
  - **Table level:** it has table-level `SELECT` on **none** of the 21 `public` tables.
  - **Column level:** column-level `SELECT` exists on exactly 5 tables (`artefacts`, `proposal_artefacts`, `proposal_assignments`, `proposals`, `votes`). This is the C5 least-privilege design; the AI service reads only those columns plus its own `ai.*` schema.
  - **`public.answers`:** owned by the application role. It has no grant to the AI role and no AI-service code reads it.
- **Not a functional bug.** The only consumer was the research runner's snapshot fingerprint, which hashes every row of every table (`to_jsonb(t)`) and so needs table-level `SELECT`.
- **Research impact:**
  - The 4B B3 equal-budget rerun (`CYBERDAO_FINAL_Q1_RESULTS/equal_budget_d6/b3/configuration.json`) recorded **no** table fingerprints: 0 tables readable, all 21 listed under `_not_readable_by_runtime_role`. Its SQL snapshot is therefore documented by snapshot ID and time only, not by content hashes. The original live campaign ran before the C5 role split.
  - The corpus-v2 runner (T10) hashes the columns the role can read instead (see its README).
- **Recommendation:** do not widen the runtime role. The exact statement for `answers`, as requested, and the alternative of a separate research reader role are in `../PENDING_HUMAN.md` (T6). Neither was applied.
