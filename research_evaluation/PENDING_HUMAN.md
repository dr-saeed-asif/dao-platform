# Actions that need a human

Ordered by priority (P1 first). Each item has the task ID, what is needed and why, and the exact next step. **Nothing listed here was done by the agent.**

## P1: do first (security, time-sensitive, or blocks publication)

### 1. [T1] Rotate the shared server token

**Why:** The obsolete api-ai-server/.env and api-ai-server.zip contain the value currently used as AI_SERVER_TOKEN (dao-platform/.env) and RAG_DEV_TOKEN/DAO_BACKEND_TOKEN (AI .env).

**Next step:** Generate a new token (e.g. `python -c "import secrets;print(secrets.token_urlsafe(48))"`), set it in all three variables, restart both services. See research_evaluation/credentials_audit_t1/CREDENTIALS_AUDIT.md.

### 2. [T1] Disable or rotate the old PostgreSQL role

**Why:** The obsolete .env has a POSTGRES_URL for the same host and database with a different user/password than today's runtime role; it may still log in.

**Next step:** As DB admin: `\du` to find the role named in api-ai-server/.env, then `ALTER ROLE <role> NOLOGIN;` or `ALTER ROLE <role> PASSWORD '<new>';`.

### 3. [FINAL] Push both repositories and the new paper-v3 tags

**Why:** The agent may not push. All work is committed locally; paper-v3 tags created locally on both repos (paper-v2 untouched).

**Next step:** In E:\DAO\cyber-chain-work\dao-platform: `git push origin fix/c2-production-auth-guards` and `git push origin paper-v3`. In E:\DAO\cyber-chain-work\api-ai-server1\api-ai-server: `git push origin feature/ai-backend-development` and `git push origin paper-v3`. Note: dao-platform is PUBLIC - the H1 builder can regenerate the unblinding key, so raters must not see the repo until ratings are returned (see T2).

### 4. [T7] Keep the host awake for the 7-day hourly verifier and stop it when done

**Why:** The scheduler (PID in research_evaluation/live_verifier_repeated_t7/state.json) runs 2026-11-27 13:01 to 2026-12-04 13:01 UTC; sleep or reboot causes missed hours (recorded as missed).

**Next step:** Keep on AC power with sleep disabled (`powercfg /change standby-timeout-ac 0`). It ends by itself; to stop early: `New-Item research_evaluation/live_verifier_repeated_t7/STOP`. After a reboot, restart with the Start command in that README. Then `python research_evaluation/live_verifier_repeated_t7/summarize.py` and rebuild the pack.

### 5. [T2] Send the H1 rating packages to two independent raters

**Why:** Human ratings are the only way to establish answer correctness (needed before claiming B2_SQL > B4). The agent may not contact raters or write ratings.

**Next step:** Send `research_evaluation/human_adjudication_v2/answer_adjudication_h1/handoff/H1_rater_1.zip` to rater 1 and `H1_rater_2.zip` to rater 2 (separately; ~426 items each). Raters must not have access to this repository (it is public and build_sample.py can regenerate the unblinding key). When both return: save as `submissions/rater_1.csv` / `rater_2.csv`, then run `python kappa.py --rater-1 submissions/rater_1.csv --rater-2 submissions/rater_2.csv --out submissions/agreement-01`.

## P2: needed to complete the evaluation

### 6. [T1] Delete the obsolete AI-service copy after rotation

**Why:** api-ai-server/ and api-ai-server.zip are byte-identical obsolete snapshots containing live secrets (agent may not delete files).

**Next step:** After the two rotations above: delete `E:\DAO\cyber-chain-work\api-ai-server\` and `E:\DAO\cyber-chain-work\api-ai-server.zip` (keep README_WORKSPACE.md updated).

### 7. [T4] Decide how to repair proposal 32's phantom assignment

**Why:** Row proposal_assignments.id=196 (member 0x43b30c…) comes from a REVERTED transaction (0xd5110675…, receipt status 0x0) stored as CONFIRMED by the pre-fix C1 bug. The allowed repair (sync rebuild) either cannot remove it (replay) or would delete all proposals and re-create them under new IDs (clear+replay), breaking frozen benchmark references. Evidence: research_evaluation/proposal32_repair_t4/.

**Next step:** Choose one: (a) targeted correction approved by a DB admin, e.g. `BEGIN; UPDATE proposal_assignments SET assigned = false, updated_at = now() WHERE id = 196 AND transaction_hash = '0xd5110675bec8f4a3d11597a7ab480250e352961de346fc63a67b6661f3d09957'; UPDATE chain_transactions SET receipt_status = 'REVERTED', updated_at = now() WHERE id = 406; COMMIT;` (check the allowed receipt_status values first); or (b) approve a code change that makes full sync deactivate assignments with no MemberAssigned event. Then run `node research_evaluation/proposal32_repair_t4/verify_one.cjs d79ac7ba-c040-4e5e-9ee5-ebdbfa1d5a21 research_evaluation/proposal32_repair_t4/after/verifier_report.json`. Also check other proposals for the same pattern (assignments whose transaction has no MemberAssigned event).

### 8. [T5] Run one full governance replay to backfill winner/tie of the 6 finalized proposals

**Why:** All finalized proposals (on-chain 5, 6, 7, 14, 23, 39) have NULL winning_option/tied because they were finalized before commit e0a35f6; the code is fixed but old events are only re-read by a full replay. The only trigger is an admin-authorised endpoint, and the replay rewrites the live read model (checkpoint moves through history while it runs, ~30+ min).

**Next step:** With the dev API running (DEV_AUTH_BYPASS_ENABLED=true, non-production): `curl -X POST http://127.0.0.1:3000/proposals/sync/governance -H "Content-Type: application/json" -H "x-wallet-address: <DAO_ADMIN_ADDRESS>" -d "{\"full\":true}"` (add the API prefix if one is configured). Afterwards: `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`. Note this replay does NOT fix proposal 32 (see T4).

### 9. [D8] Provide a second, independent CyberChain RPC endpoint

**Why:** The reference-provider freshness check is implemented and tested on fixtures, but live reconciliation with two real providers needs a node operated independently of cyberchain-bc.bisite.es.

**Next step:** Set `CYBERCHAIN_REFERENCE_RPC_URL=<independent node URL>` in dao-platform/.env (never commit it), restart the API, then `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12` and save the run as the D8 live reconciliation.

### 10. [T8] Supply real governance PDFs for corpus v2

**Why:** The pipeline needs real multi-page governance documents and human-written proposal sidecars; the agent must not generate governance content. research_evaluation/corpus_v2/incoming/ is empty.

**Next step:** Put `<name>.pdf` + `<name>.proposal.json` (format in incoming/README.md) into research_evaluation/corpus_v2/incoming/, then: `python research_evaluation/corpus_v2/pipeline.py validate`; with the API running: `... pipeline.py prepare --api http://127.0.0.1:3000 --actor <admin wallet>`; review drafts; `... pipeline.py publish --api ... --actor ... --i-understand-this-sends-chain-transactions` (real chain transactions); after the indexer catches up `... pipeline.py link ...`; then `python research_evaluation/corpus_v2/freeze_corpus.py`.

### 11. [T9] Write the corpus v2 questions and gold answers

**Why:** Questions and reference answers must be human-written (rule 2), each citing a frozen PDF and page.

**Next step:** Copy questions/templates/QUESTIONS_TEMPLATE.csv to questions/QUESTIONS.csv and GOLD_TEMPLATE.csv to questions/GOLD.csv, fill them (categories DB/PDF/CX/MS/UN; expected_behavior facts or bounded_abstention_or_reject_false_premise), then `python research_evaluation/corpus_v2/questions/freeze_questions.py`.

## P3: decisions and follow-ups

### 12. [T5] Decide the verifier's event-scan budget

**Why:** 12 old proposals (on-chain 1-12) always end with a partial scan: creation-to-pin spans 5.3-5.6M blocks, the verifier allows 5,000 pages x 1,000 blocks = 5M. The chain grows ~38k blocks/day, so more proposals cross the bound over time. Changing it changes verifier outcomes and RPC load (design decision, not a bug).

**Next step:** Options: raise the page size (e.g. 10,000 blocks per eth_getLogs, if the node allows), raise maxPages, or anchor old history on the hash-anchored indexer checkpoint. Then rerun `node research_evaluation/live_verifier_v1/run_live_verifier.cjs 12`.

### 13. [T10] Run the corpus v2 evaluation

**Why:** Requires the frozen corpus and questions above; the live engine has only been tested with a fake engine.

**Next step:** From the AI repo root (venv, PYTHONPATH=AI repo, RAG_DEV_TOKEN set): `python <dao>/research_evaluation/corpus_v2/runner/run_corpus_v2.py`. Prevent host sleep first (see T3 item).

### 14. [T3] Prevent host sleep and console stalls during timing runs

**Why:** The original 4B B3 run lost up to 33 min to a system sleep and a process stall, inflating max wall times; the 7-day hourly verifier (T7) is also affected by sleep.

**Next step:** Before long runs: `powercfg /change standby-timeout-ac 0` (and restore afterwards), keep the laptop on AC power, and start runners without a console (e.g. `Start-Process -WindowStyle Hidden` with stdout redirected) or disable QuickEdit in the console properties.

### 15. [T6] Decide on read access for research fingerprints (do NOT widen the AI runtime role without review)

**Why:** The AI runtime role cyberdao_ai_runtime has no table-level SELECT on any public table (C5 design, column grants on 5 tables only) and nothing on public.answers. The app does not need answers; only the research snapshot fingerprint does, so the 4B B3 equal-budget rerun recorded no table fingerprints. Evidence: research_evaluation/bugs_t6/README.md.

**Next step:** Exact statement requested for the answers table (as DB owner, NOT recommended for the runtime role): `GRANT SELECT ON TABLE public.answers TO cyberdao_ai_runtime;`. Recommended instead: a separate research role, e.g. `CREATE ROLE cyberdao_research_reader LOGIN PASSWORD '<new>'; GRANT USAGE ON SCHEMA public TO cyberdao_research_reader; GRANT SELECT ON ALL TABLES IN SCHEMA public TO cyberdao_research_reader;` and use it only for fingerprints.

### 16. [D13] Decide whether a zero-vote proposal should finalize as tied

**Why:** CyberDAOGovernance.finalizeProposal marks a proposal with no votes as tied = true, winner 0 (pinned by a test; root of Slither's uninitialized-local findings). Changing it needs a new contract deployment.

**Next step:** Decide; if it should change, adjust finalizeProposal and the test "marks a proposal with zero votes as tied ..." and plan a redeployment.

### 17. [D14] Ask a third person to reproduce the public minimal example

**Why:** "Done when a third person reproduces" cannot be verified by the agent; the agent only verified it on this machine and the scorer part from a fresh clone.

**Next step:** Give them research_evaluation/public_minimal_example/README.md (clone with `git -c core.longpaths=true clone ...` on Windows) and record their outcome.

### 18. [D17] Remove the TikZ white-box overlay in the Overleaf main.tex

**Why:** The regenerated Figure 2 (research_evaluation/paper_v2_results/figures/fig_roadmap.png) already shows the cache/latency results; the manuscript with the overlay exists only on Overleaf.

**Next step:** Upload fig_roadmap.png to images/, replace the overlay tikzpicture with `\includegraphics[width=\textwidth]{images/fig_roadmap.png}` (see figures/README.md; also review the other outdated roadmap cells listed there).
