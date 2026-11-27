# Corpus v2: new on-chain proposals, questions and a separate evaluation (T8–T10)

This is tooling only. The corpus, questions and gold answers must come from humans (see `../PENDING_HUMAN.md`). The agent writes no governance content.

| Step | Tool | Human input | Status |
|---|---|---|---|
| 1. Ingest PDFs through the normal flow (stage, manifest hash, draft, on-chain publish, link) | `pipeline.py validate/prepare/publish/link` | `incoming/<name>.pdf` (multi-page) + `<name>.proposal.json` | Tested on a fixture with a fake API. **Not run against the real API**, because `incoming/` is empty. |
| 2. Freeze the corpus (SHA-256 per PDF, sidecar and ledger) | `freeze_corpus.py` → `FREEZE_corpus.json` | none | Tested on a fixture |
| 3. Write questions and gold | `questions/templates/QUESTIONS_TEMPLATE.csv`, `GOLD_TEMPLATE.csv` → `questions/QUESTIONS.csv`, `GOLD.csv` | all rows | Templates ready |
| 4. Freeze questions and gold | `questions/freeze_questions.py` → `FREEZE_questions.json` | none | Tested on a fixture |
| 5. Evaluate B2, B2_SQL and B4 × 2 models | `runner/run_corpus_v2.py` → `evaluation/run_<stamp>/` | none | Tested with a fake engine. **The live engine is not verified.** |

## Guarantees enforced in code

- **Publishing is opt-in.** `pipeline.py publish` sends real CyberChain transactions only with `--i-understand-this-sends-chain-transactions`.
- **Every step is checked:** the staged hash must equal the local PDF, and the manifest hash must equal SHA-256 of its canonical JSON. Every step is recorded in `ledger/<name>.json` and can be resumed.
- **Freezes are strict.** Neither freeze ever overwrites an existing one. The corpus freeze refuses incomplete or modified documents. The question freeze refuses:
  - mismatched or duplicate IDs;
  - unknown categories or behaviours;
  - blank references;
  - PDFs not in the corpus freeze, or changed since;
  - page numbers outside the PDF.
- **The runner checks the freezes.** It refuses to run unless `FREEZE_questions.json` exists and its hashes match `QUESTIONS.csv`, `GOLD.csv` and `FREEZE_corpus.json`.
- **Gold is isolated.** Generation receives only question rows; `GOLD.csv` is read after generation, for scoring.
- **Equal budgets:**
  - every case gets 200 s;
  - every chat call in every condition uses the workflow client's timeout (connect 5 s, read 300 s);
  - the model and generation options are set on every `/api/chat` request at the HTTP layer, as in `run_live_remaining.py`.
- **No reruns.** Failures and timeouts are rows and stay in every denominator. Nothing is retried; resuming skips only attempts that already have a row.
- **Scoring** uses the existing proxy and strict scorers (`CYBERDAO_FINAL_Q1_RESULTS/scripts/analyze.py`), unmodified.
- **Hardware** is recorded at start and end (`configuration.json`, `summary.json`).

## Tests

```
python -m unittest research_evaluation/corpus_v2/tests/test_corpus_pipeline.py      # 6 tests
python -m unittest research_evaluation/corpus_v2/tests/test_freeze_questions.py     # 5 tests
python -m unittest research_evaluation/corpus_v2/tests/test_corpus_v2_runner.py     # 4 tests
```

The fixtures are created in temporary folders: PDFs with the text "fixture page N" and placeholder sidecars and questions. Nothing is written to `incoming/` or `questions/`.
