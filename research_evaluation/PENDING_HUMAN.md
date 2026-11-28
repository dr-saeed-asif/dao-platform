# Actions that need a human

This list replaces the paper-v3 version. It is ordered by priority, P1 first. Each item gives the task ID, what is needed and why, and the exact next step.

**Nothing listed here was done by the agent.** Session 2 (2026-11-28) is described in `SESSION_REPORT_2.md`.

## P0: fill in the approvals

### 0. Approvals were left blank

**Why:** In the session-2 brief, every approval still read `yes/no`, the template text:
- `PROPOSAL_32_TARGETED_CORRECTION`
- `GOVERNANCE_REPLAY_BACKFILL`
- `ANSWERS_TABLE_GRANT_APPLIED_BY_DBA`
- `PUSH_ALLOWED`
- `CORPUS_V2_PDFS_IN_INCOMING`
- `CORPUS_V2_QUESTIONS_FROZEN_BY_HUMANS`
- `H1_RATINGS_RETURNED`
- `H1_THIRD_REVIEWER_RESOLUTIONS_PRESENT`

Under the brief's rule that anything not "yes" means no, the agent skipped F2, F3, F6, F7 and F8 and did not push.

**Next step:** Set each approval to exactly `yes` or `no` and rerun the agent for the approved tasks. Each task is ready to run once approved; items 7–14 give the exact steps.

## P1: do first (security, time-sensitive, or blocks publication)

### 1. [T1] Rotate the shared server token

**Why:** The obsolete `api-ai-server/.env` and `api-ai-server.zip` contain the token in current use:
- `AI_SERVER_TOKEN` in `dao-platform/.env`
- `RAG_DEV_TOKEN` and `DAO_BACKEND_TOKEN` in the AI `.env`

**Next step:**
1. Generate a new token, for example with `python -c "import secrets;print(secrets.token_urlsafe(48))"`.
2. Set it in all three variables.
3. Restart both services.

See `research_evaluation/credentials_audit_t1/CREDENTIALS_AUDIT.md`.

### 2. [T1] Disable or rotate the old PostgreSQL role

**Why:** The obsolete `.env` holds a `POSTGRES_URL` for the same host and database, with a different user and password from today's runtime role. It may still be able to log in.

**Next step:** As DB admin:
1. Run `\du` to find the role named in `api-ai-server/.env`.
2. Run `ALTER ROLE <role> NOLOGIN;` or `ALTER ROLE <role> PASSWORD '<new>';`.

### 3. [FINAL] Push both repositories and the paper-v3 and paper-v4 tags

**Why:** `PUSH_ALLOWED` was not `yes`. Everything is committed and tagged locally; `paper-v2` and `paper-v3` were not moved.

**Visibility check:** the brief says dao-platform is private until the ratings return. The paper-v3 session recorded it as public. The agent could not check this in session 2 because `gh` is not installed: **not verified**. Confirm the visibility on GitHub before pushing. The H1 unblinding key can be regenerated from this repository, so raters must not see it (item 5).

**Next step:**

```
cd E:\DAO\cyber-chain-work\dao-platform
git push origin fix/c2-production-auth-guards
git push origin paper-v3 paper-v4

cd E:\DAO\cyber-chain-work\api-ai-server1\api-ai-server
git push origin feature/ai-backend-development
git push origin paper-v3 paper-v4
```

### 4. [T7] Keep the host awake for the 7-day hourly verifier, then summarise it

**Why:** The scheduler runs from 2026-11-27 13:01 to 2026-12-04 13:01 UTC; its PID is in `research_evaluation/live_verifier_repeated_t7/state.json`. Sleep or a reboot causes missed hours. They are recorded as missed, but they still reduce coverage.

**Next step:**
1. Keep the laptop on AC power with sleep disabled (`powercfg /change standby-timeout-ac 0`).
2. Let it end by itself. To stop it early, run `New-Item research_evaluation/live_verifier_repeated_t7/STOP`. After a reboot, restart it with the Start command in that README.
3. When it ends, take a new snapshot: `python research_evaluation/live_verifier_repeated_t7/summarize.py --out research_evaluation/live_verifier_repeated_t7/snapshots/summary_<UTC stamp>`.
4. Rebuild the pack: `python research_evaluation/paper_v2_results/build_pack.py`.

The session-2 snapshot covers runs up to 2026-11-28 (see `SESSION_REPORT_2.md`, F5).

### 5. [T2/H1] Send the H1 rating packages to two independent raters

**Why:** Only human ratings can establish answer correctness, which the B2_SQL vs B4 claim needs. The agent may not contact raters or write ratings.

**Next step:**
1. Send `research_evaluation/human_adjudication_v2/answer_adjudication_h1/handoff/H1_rater_1.zip` to rater 1 and `H1_rater_2.zip` to rater 2, separately. Each has 426 items.
2. Make sure the raters have no access to this repository; see item 3.
3. When both return their files, save them as `submissions/rater_1.csv` and `submissions/rater_2.csv`.
4. Set `H1_RATINGS_RETURNED=yes`. The agent then runs F8: `kappa.py` into a new folder, which produces `agreement.json`, `AGREEMENT.md` and `disagreements.csv`.

## P2: needed to complete the evaluation

### 6. [F1/D28] Decide whether to switch the verifier to incremental scanning

**Why:**
- **The change:** D28 is implemented and tested (`VERIFIER_SCAN_MODE=incremental`, `VERIFIER_SCAN_ANCHOR_DIR`). The full scan stays the default, so the API and the T7 hourly runs still scan from the creation block.
- **Live result:** in the session-2 live runs (`paper_v2_results/tables/live_verifier_runs_comparison.csv`), the full-scan run gave 23 verified, 16 unverified and 1 mismatched, with 12 partial scans. The incremental seed run gave the same result and wrote anchors. The incremental resume run 12 minutes later gave 32 verified, 7 unverified and 1 mismatched, with 0 partial scans, in 50 s instead of about 12 min. The 7 remaining unverified are the 6 NULL winner/tie proposals (item 8) and the draft.
- **Trust model:** event history up to an anchor is taken from an earlier run. Before use, the anchor's block hash is re-checked as canonical, and the anchor file's integrity is checked.

**Next step:** Decide whether production should use incremental mode, and where its anchor folder lives. It must be durable, writable only by the API, and backed up. If yes, set both variables in `.env` (outside git) and restart the API.

Keep T7 on full mode until its 7-day window ends, so the series stays comparable.

### 7. [F2/T4] Repair proposal 32's phantom assignment

**Why:**
- **The row:** `proposal_assignments.id = 196` comes from a **reverted** transaction (`0xd5110675…`, receipt status `0x0`), which the pre-fix C1 bug stored as `CONFIRMED`.
- **Effect:** it is the only live mismatch. It is still there in the session-2 runs.
- **Evidence:** `research_evaluation/proposal32_repair_t4/`.

**Next step:** Set `PROPOSAL_32_TARGETED_CORRECTION=yes` and the agent will run F2:
1. Save the before-state into a new folder.
2. Run the single-row correction in one transaction, with the transaction-hash condition.
3. Save the after-state.
4. Run and save the all-rows reverted-transaction check.

Alternatively, a DB admin can apply option (a) by hand. Check the allowed `receipt_status` values first:

```
BEGIN;
UPDATE proposal_assignments SET assigned = false, updated_at = now()
  WHERE id = 196 AND transaction_hash = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957';
UPDATE chain_transactions SET receipt_status = 'REVERTED', updated_at = now() WHERE id = 406;
COMMIT;
```

Then run `node research_evaluation/proposal32_repair_t4/verify_one.cjs d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21 <new folder>/verifier_report.json`.

### 8. [F3/T5] Approve the governance replay that backfills winner/tie

**Why:** On-chain proposals 5, 6, 7, 14, 23 and 39 have NULL `winning_option` and `tied` in SQL, because they were finalized before commit `e0a35f6`. Of the 16 unverified proposals, 6 are explained by this: 3 by this alone, and 3 together with a partial scan.

**Next step:** Set `GOVERNANCE_REPLAY_BACKFILL=yes`. This means the dev API, non-production, `DEV_AUTH_BYPASS_ENABLED=true`. The agent will then:
1. Run `POST /proposals/sync/governance {"full":true}`.
2. Confirm the six proposals have winner and tie filled.
3. Rerun the live verifier.

The replay does not fix proposal 32 (item 7).

### 9. [D8] Provide a second, independent CyberChain RPC endpoint

**Why:** The reference-provider freshness check is tested on fixtures only. Live reconciliation needs a node run independently of the primary.

**Next step:**
1. Set `CYBERCHAIN_REFERENCE_RPC_URL=<independent node URL>` in `dao-platform/.env`. Never commit it.
2. Restart the API.
3. Run `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.

### 10. [F7/T8] Supply real governance PDFs for corpus v2

**Why:** The agent must not generate governance content, and `research_evaluation/corpus_v2/incoming/` is still empty.

**Next step:**
1. Put `<name>.pdf` and `<name>.proposal.json` into `incoming/`. The format is in `incoming/README.md`.
2. Set `CORPUS_V2_PDFS_IN_INCOMING=yes`.

The agent then runs `pipeline.py validate`. The `prepare`, `publish` and `link` steps follow; `publish` sends real chain transactions and needs its explicit flag. Last comes `freeze_corpus.py`.

### 11. [F7/T9] Write and freeze the corpus v2 questions and gold answers

**Why:** Questions and reference answers must be written by people (rule 2).

**Next step:**
1. Fill `questions/QUESTIONS.csv` and `questions/GOLD.csv` from the templates.
2. Run `python research_evaluation/corpus_v2/questions/freeze_questions.py`.
3. Set `CORPUS_V2_QUESTIONS_FROZEN_BY_HUMANS=yes`. The agent then runs B2, B2_SQL and B4 on both models with equal budgets, as a separate evaluation.

### 12. [F6/D22] Read access for the B3 snapshot fingerprints

**Why:** The AI runtime role can read only selected columns of 5 tables (C5), so the equal-budget B3 rerun has no table fingerprints. This is described in `research_evaluation/bugs_t6/README.md`.

**Next step:** A DBA decides on access. Do not widen the runtime role without review.

- **Requested statement**, as DB owner and not recommended: `GRANT SELECT ON TABLE public.answers TO cyberdao_ai_runtime;`
- **Recommended instead**, a separate research role:

  ```
  CREATE ROLE cyberdao_research_reader LOGIN PASSWORD '<new>';
  GRANT USAGE ON SCHEMA public TO cyberdao_research_reader;
  GRANT SELECT ON ALL TABLES IN SCHEMA public TO cyberdao_research_reader;
  ```

Then set `ANSWERS_TABLE_GRANT_APPLIED_BY_DBA=yes`.

### 13. [F8/H1] Third-reviewer resolutions

**Why:** Human accuracy per model and condition needs resolved labels for the items the two raters disagree on.

**Next step:** After item 5, give `disagreements.csv` to a third reviewer and agree the format of their resolutions file: item_id, the field, and the resolved label. Then set `H1_THIRD_REVIEWER_RESOLUTIONS_PRESENT=yes`.

`kappa.py` today computes agreement only. Its `--key` input is the unblinding key, not a resolutions file. Human accuracy per model and condition is not implemented yet; the agent adds it, with tests, when resolutions exist. It will report the two denominators the brief asks for: rated items, and the full planned denominator with the excluded empty answers counted as wrong.

## P3: decisions and follow-ups

### 14. [T1] Delete the obsolete AI-service copy after rotation

**Why:** `api-ai-server/` and `api-ai-server.zip` are obsolete snapshots that contain live secrets, and the agent may not delete files.

**Next step:** After items 1 and 2, delete `E:\DAO\cyber-chain-work\api-ai-server\` and `E:\DAO\cyber-chain-work\api-ai-server.zip`.

### 15. [F10/D13] Decide whether a zero-vote proposal should finalize as tied

**Why:** `finalizeProposal` marks a proposal with no votes as `tied = true`, with winner 0. On the live chain this applies to proposals 5, 6 and 14. The facts, code lines and Slither findings are in `research_evaluation/notes/zero_vote_tie.md`. Changing it needs a contract redeployment.

**Next step:** Decide. If it should change, adjust `finalizeProposal` and its test, and plan the redeployment. If it stays, the paper and the UI should describe these proposals as "no votes", not as "tied".

### 16. [F9/D14] Ask a third person to reproduce the public minimal example

**Why:** The agent reproduced it twice from clean clones on this machine, which is not a third person.

**Next step:** Give them `research_evaluation/public_minimal_example/REPRODUCE.md` and the `paper-v4` tag, and record their outcome. Linux and macOS are not verified.

### 17. [T3] Prevent host sleep and console stalls during timing runs

**Next step:** Before long runs:
1. Run `powercfg /change standby-timeout-ac 0`, and restore it afterwards.
2. Keep the laptop on AC power.
3. Start runners without a console, for example with `Start-Process -WindowStyle Hidden`.

### 18. [D17] Remove the TikZ white-box overlay in the Overleaf `main.tex`

**Next step:**
1. Upload `research_evaluation/paper_v2_results/figures/fig_roadmap.png` to `images/`.
2. Replace the overlay with `\includegraphics[width=\textwidth]{images/fig_roadmap.png}`. See `figures/README.md`.
3. Take every number cited in the paper from `paper_v2_results/WRITER_NUMBERS.md`.
