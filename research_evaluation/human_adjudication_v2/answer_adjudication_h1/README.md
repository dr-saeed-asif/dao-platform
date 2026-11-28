# H1: blinded human adjudication of answers (coordinator notes)

Two raters independently label a stratified, blinded sample of saved answers. Cohen's kappa measures their agreement. Disagreements then go to a third reviewer. No model is called at any step.

## Sample

- **Population:** the 1,064 saved responses for conditions B2, B4, A12 and B2_SQL (the D7 baseline) from qwen3:0.6b and qwen3:4b-instruct (133 questions per cell). Inputs and hashes are in `SAMPLE_MANIFEST.json`.
- **Draw:** 56 of the 133 questions, stratified by category with proportional allocation (PDF 15, CX 12, MS 11, DB 11, UN 7), seed 20261127. Adding B2_SQL did not change the draw: the builder asserts the drawn IDs equal the previous manifest's.
- **Responses:** every non-empty response to a drawn question from all eight cells, so conditions are compared on the same questions. That gives **426 items**.
  - 22 empty answers are excluded and listed in `coordinator_only/EXCLUDED_EMPTY_ANSWERS.csv`. Twelve of them are qwen3:4b-instruct B2, so that cell has 44 items; 4B B2_SQL has 53. The other cells have 52 to 56.
- **Rater columns:** besides the answer labels, `reference_correct` records whether the AI-drafted reference answer is itself right.
- **History:** a 317-item version (B2, B4, A12 only) was built first and committed in `dff5aaf`. The agent did not send it to anyone. If it was handed out, any ratings returned for it use different item IDs and must not be mixed with this sample.
- **Blinding:**
  - Items are shuffled and renamed `H1-0001…`.
  - Rater files and evidence omit model, condition, question ID and automatic scores.
  - Sources show only ID, content, filename and page, because the other metadata named the pipeline.
  - **Limit:** answer style and citation prefixes can still hint at the system ([G] governance sources never appear under B2).

Regenerate with `python build_sample.py`. The output is deterministic apart from the manifest timestamp.

## Files

| Path | Who sees it |
|---|---|
| `rater_1/ANSWER_RATINGS_H1_rater_1.csv`, `rater_2/ANSWER_RATINGS_H1_rater_2.csv` | One rater each. Blank and identical. Built from `../templates/ANSWER_RATING_TEMPLATE.csv`. |
| `ITEM_EVIDENCE.md` (readable), `ITEM_EVIDENCE.jsonl` | Both raters |
| `RATER_INSTRUCTIONS.md` | Both raters |
| `handoff/H1_rater_N.zip` | One rater each: their CSV, the evidence and the instructions (regenerate with `python make_handoff.py`) |
| `coordinator_only/SAMPLE_KEY.csv` | **Coordinator only.** Unblinding key with model, condition, question ID and the proxy/strict automatic scores. |
| `kappa.py`, `test_kappa.py`, `kappa-dummy-tests.log` | Coordinator |

`coordinator_only/`, `handoff/` and `submissions/` are git-ignored. All three are regenerable or private. Rater blinding assumes raters do not have access to this repository.

## After the raters return their files

1. Store the returned files unchanged as `submissions/rater_1.csv` and `submissions/rater_2.csv`. Record their SHA-256 hashes.
2. Validate and compute agreement into a fresh directory:

   ```
   python kappa.py --rater-1 submissions/rater_1.csv --rater-2 submissions/rater_2.csv --out submissions/agreement-01
   ```

   - The script rejects the files (exit code 2, nothing written) if:
     - item IDs differ, are duplicated or are missing;
     - any frozen column was edited (line-ending changes from spreadsheets are tolerated);
     - a label isn't in the allowed set;
     - `reviewed_utc` lacks a timezone or attestation is missing;
     - both files carry the same `rater_id`.
   - Kappa uses only items both raters labelled. Blanks are reported as missing. The 95% interval is an item bootstrap with 2,000 resamples.
   - Output: `agreement.json`, `AGREEMENT.md` and `disagreements.csv` (input for the third reviewer).
3. Only after both submissions are sealed, add `--key coordinator_only/SAMPLE_KEY.csv` to break the primary label down by model and condition. That is the unblinding step.

The script has been tested on dummy labels only (`python -m unittest test_kappa -v`, 10 tests). No real ratings exist yet.

## Human accuracy, after the third reviewer (G5)

`accuracy.py` turns the two sealed rater files plus the third reviewer's resolutions into human accuracy (`whole_answer_correct`) per model and condition. It reuses `kappa.py`'s submission checks.

```
python accuracy.py --rater-1 submissions/rater_1.csv --rater-2 submissions/rater_2.csv \
  --resolutions submissions/resolutions.csv --key coordinator_only/SAMPLE_KEY.csv \
  --excluded coordinator_only/EXCLUDED_EMPTY_ANSWERS.csv --out submissions/accuracy-01
```

- **Resolutions file:** columns `item_id, field, resolved_label, reviewer_id, resolved_utc`, with one row per disagreement on `whole_answer_correct` or `reference_correct`. A one-sided label (only one rater filled it) also needs a resolution. Labels use the same allowed sets as the rater files.
- **Final label:** the agreed label, else the resolution. If neither rater labelled the item, it is missing.
- **Rejected (exit 2, nothing written):** an unresolved disagreement; a resolution for an agreed item; an unknown item or field; a bad label; a duplicate; a reviewer who is one of the raters.
- **Counting:** only `yes` is correct; `no` and `uncertain` are not.
- **Two denominators, each with a Wilson 95% interval:**
  - (a) items with a final label;
  - (b) the planned denominator, 56 per cell (sample items + the 22 excluded empty answers), with excluded and missing items counted as not correct.
- **`reference_correct`:** its rate is reported over rated items.
- **Output:** `accuracy.json`, `ACCURACY.md`, `final_labels.csv`.

Tested on dummy labels only (`python -m unittest test_accuracy -v`, 7 tests). No ratings or resolutions exist yet.
