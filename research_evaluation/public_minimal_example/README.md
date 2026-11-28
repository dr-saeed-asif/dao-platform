# Public minimal example (D14)

This lets a third person reproduce two result tables from a clean clone of this repository, with no access to the private deployment:

- **RPC fault-injection table:** expected vs observed verifier outcomes for 16 controlled faults. This is "RPC fault-injection experiment" in the v5 manuscript.
- **Reference-match table:** proxy and strict matches per model and condition, plus every per-question score. This is "Reference matches, failures and time per condition" in v5.

In the v5 manuscript these were Tables 14 and 16. Check which numbers they have in the current manuscript (the task list calls them Tables 10–11).

Nothing here needs the CyberChain RPC endpoint, a database, a language model or the (private) AI-service repository. Sanitization was checked: the inputs contain no private RPC host, no credentials and no local paths. Wallet and contract addresses in saved answers were already redacted at collection.

## 1. Verifier fault-injection table

```
npm ci
npm run build:packages
npm run build --workspace=api
node research_evaluation/public_minimal_example/run_verifier_fixtures.cjs
```

`REPRODUCE.md` gives the full step-by-step procedure, the expected output and the measured time for each step.

- **Fixture:** the compiled verifier is run on the frozen in-memory fixture from the unit tests (`apps/api/src/ai/__tests__/blockchain-verification.spec.ts`), one synthetic proposal with its ProposalCreated event.
- **Fault cases:** each of the 16 cases changes exactly one aspect of the RPC or SQL view (stale node, wrong chain, missing or duplicate logs, timeouts, reorganisation and so on).
- **Two modes:**

| Mode | Matches the safe expectation | Faults accepted |
|---|---:|---:|
| `single_provider` (as in the paper) | 15/16 | 1 (stale-coherent provider) |
| `with_reference` (independent reference node, D8) | 16/16 | 0 |

- **Data files:**
  - `fixtures/discrepancy_fixture.json`: the fixture's SQL rows, raw RPC responses and decoded event data, regenerated with `--export-fixture`. The mock database returns the event row for every non-vote table, so `proposal_assignments` shows that row. It is synthetic data.
  - `expected/verifier_outcomes.json`: the frozen expected outcomes. The script prints `REPRODUCED` and exits 0 only if every row matches.

## 2. Scorer and per-question scores

```
python CYBERDAO_FINAL_Q1_RESULTS/scripts/analyze.py strict
python research_evaluation/public_minimal_example/check_scores.py
```

- **Rescoring:** the first command rescores the 1,862 saved model answers (`CYBERDAO_FINAL_Q1_RESULTS/raw/*.jsonl`, plus `live_campaign/raw/responses.jsonl.gz`) against the provisional reference answers. It uses both the proxy and the strict scorer and writes `per_question_strict_metrics.csv` and `proxy_vs_strict.json`.
- **Check:** the second command compares them with `expected/`, row by row.
- **Requirements:** Python 3.10+, standard library only.
- **Windows:** clone with `git -c core.longpaths=true clone …`, because some evidence file names exceed the 260-character path limit.
- **Reference answers:** the gold is provisional, AI-assisted and not human-validated. Neither scorer establishes whole-answer correctness.
