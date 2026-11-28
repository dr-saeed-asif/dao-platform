# Actions that need a human

This list replaces the session-2 version. It is ordered by priority, P1 first. Each item gives the task ID, what is needed and why, and the exact next step.

**Nothing listed here was done by the agent.** Session 3 (2026-11-28, G1–G7) is described in `SESSION_REPORT_3.md`.

**Done in session 3, so removed from this list:**
- the old item 0 (the approvals were filled in);
- item 7, the proposal 32 correction (G1, `repair_p32/CASE.md`);
- item 8, the winner/tie replay (G2, `replay_backfill_g2/README.md`).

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

### 3. [FINAL] Push both repositories and the paper-v3, paper-v4 and paper-v5 tags

**Why:** `PUSH_ALLOWED: no` in the session-3 brief. Everything is committed and tagged locally; `paper-v2`, `paper-v3` and `paper-v4` were not moved.

**Visibility check:** the brief says dao-platform is private until the ratings return. The paper-v3 session recorded it as public. The agent could not check this in sessions 2 or 3 because `gh` is not installed: **not verified**. Confirm the visibility on GitHub before pushing. The H1 unblinding key can be regenerated from this repository, so raters must not see it (item 5).

**Next step:**

```
cd E:\DAO\cyber-chain-work\dao-platform
git push origin fix/c2-production-auth-guards
git push origin paper-v3 paper-v4 paper-v5

cd E:\DAO\cyber-chain-work\api-ai-server1\api-ai-server
git push origin feature/ai-backend-development
git push origin paper-v3 paper-v4 paper-v5
```

### 4. [T7] Keep the host awake for the 7-day hourly verifier, then summarise it

**Why:** The scheduler runs from 2026-11-27 13:01 to 2026-12-04 13:01 UTC; its PID is in `research_evaluation/live_verifier_repeated_t7/state.json`. Sleep or a reboot causes missed hours. They are recorded as missed, but they still reduce coverage.

**Next step:**
1. Keep the laptop on AC power with sleep disabled (`powercfg /change standby-timeout-ac 0`).
2. Let it end by itself. To stop it early, run `New-Item research_evaluation/live_verifier_repeated_t7/STOP`. After a reboot, restart it with the Start command in that README.
3. When it ends, take a new snapshot: `python research_evaluation/live_verifier_repeated_t7/summarize.py --out research_evaluation/live_verifier_repeated_t7/snapshots/summary_<UTC stamp>`.
4. Rebuild the pack: `python research_evaluation/paper_v2_results/build_pack.py`.

The session-3 snapshot is in `snapshots/` (see `SESSION_REPORT_3.md`, G7). T7 runs from the 12:00 UTC slot on 2026-11-28 come after the G1 correction, and from the 13:00 slot also after the G2 replay. When the series is analysed, report the runs before and after the corrections separately.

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
- **Live result, session 3:** after the G1 correction and the G2 replay, the full-scan run gave 27 verified, 13 unverified and 0 mismatched; the 13 are 12 partial scans and the draft. The incremental resume run, from anchors written 11 minutes earlier, gave **39 of 39 published proposals verified**, with only the draft unverified, in 50 s instead of about 11 min (`paper_v2_results/tables/live_verifier_runs_comparison.csv`).
- **So:** in full mode, 12 long-history proposals can never verify, because of the 5,000,000-block page budget.
- **Trust model:** event history up to an anchor is taken from an earlier run. Before use, the anchor's block hash is re-checked as canonical, and the anchor file's integrity is checked.

**Next step:** Decide whether production should use incremental mode, and where its anchor folder lives. It must be durable, writable only by the API, and backed up. If yes, set both variables in `.env` (outside git) and restart the API.

Keep T7 on full mode until its 7-day window ends, so the series stays comparable.

### 7. [G1 follow-up] Decide about `chain_transactions` row 406

**Why:** G1 changed only the approved row: `proposal_assignments.id = 196` is now `assigned = false`. The matching `chain_transactions.id = 406` (transaction `0xd5110675…`, reverted on chain) still says `receipt_status = CONFIRMED`. The verifier does not compare this column, so no verification result depends on it. It is still a wrong record of what happened on chain. Evidence: `repair_p32/CASE.md`, section 3.

**Next step:** Decide whether to correct it. If yes, approve a single-row update. Check the allowed `receipt_status` values in the schema first:

```
BEGIN;
UPDATE chain_transactions SET receipt_status = 'REVERTED', updated_at = now()
 WHERE id = 406 AND transaction_hash = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957'
   AND receipt_status = 'CONFIRMED';
COMMIT;   -- only if exactly 1 row changed
```

### 8. [G2 follow-up] Accept or correct the replay's side effects on timestamps

**Why:** The approved replay changed two things besides winner/tie (`replay_backfill_g2/README.md`):
- **`finalized_at` and `updated_at` on the six targets:** changed from the time of first local indexing to the on-chain block time. This is arguably more correct; the verifier checks only that `finalized_at` is set.
- **Proposal 2's `cancelled_at` and `updated_at`:** now the replay time, 2026-11-28 12:14:57 UTC, instead of 2026-10-09 05:52. The sync use case applies `ProposalCancelled` with the current time, so any future replay will reset this column again.

**Next step:** Decide whether that is acceptable. If not, a code change (use the event's block timestamp for cancellations, as finalization already does) and a test are needed, then another replay.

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

**Why:** Human accuracy per model and condition needs resolved labels wherever the two raters disagree, including items only one rater labelled.

**Next step:** After item 5:
1. Give `disagreements.csv` to a third reviewer.
2. Have them return `submissions/resolutions.csv` with the columns `item_id, field, resolved_label, reviewer_id, resolved_utc`: one row per disagreement on `whole_answer_correct` or `reference_correct`, using the rater files' label sets.
3. Set `H1_THIRD_REVIEWER_RESOLUTIONS_PRESENT=yes`.

The agent then runs `accuracy.py` (G5; tested on dummy labels only) into a new folder. It reports accuracy over rated items and over the full planned denominator, where excluded empty answers count as wrong, each with Wilson 95% intervals, plus `reference_correct` rates. The command is in `human_adjudication_v2/answer_adjudication_h1/README.md`.

## P3: decisions and follow-ups

### 14. [T1] Delete the obsolete AI-service copy after rotation

**Why:** `api-ai-server/` and `api-ai-server.zip` are obsolete snapshots that contain live secrets, and the agent may not delete files.

**Next step:** After items 1 and 2, delete `E:\DAO\cyber-chain-work\api-ai-server\` and `E:\DAO\cyber-chain-work\api-ai-server.zip`.

### 15. [F10/D13] Decide whether a zero-vote proposal should finalize as tied

**Why:** `finalizeProposal` marks a proposal with no votes as `tied = true`, with winner 0. On the live chain this applies to proposals 5, 6 and 14. The facts, code lines and Slither findings are in `research_evaluation/notes/zero_vote_tie.md`. Changing it needs a contract redeployment.

**Next step:** Decide. If it should change, adjust `finalizeProposal` and its test, and plan the redeployment. If it stays, the paper and the UI should describe these proposals as "no votes", not as "tied".

### 16. [F9/D14] Ask a third person to reproduce the public minimal example

**Why:** The agent reproduced it twice from clean clones on this machine, which is not a third person.

**Next step:** Give them `research_evaluation/public_minimal_example/REPRODUCE.md` and the `paper-v5` tag, and record their outcome. Linux and macOS are not verified.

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
