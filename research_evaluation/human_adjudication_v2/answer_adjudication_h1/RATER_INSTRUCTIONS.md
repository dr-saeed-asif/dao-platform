# H1 answer rating: instructions for raters

You will rate the answers in your CSV that an AI assistant gave to questions about DAO governance proposals. Each row of your CSV is one answer. Work alone: do not discuss items, labels or your file with the other rater or anyone else until the coordinator tells you both submissions are sealed.

## What you receive

| File | Use |
|---|---|
| `ANSWER_RATINGS_H1_rater_N.csv` | Your rating sheet. Fill in only the rating columns. |
| `ITEM_EVIDENCE.md` | The sources the system retrieved for each item, under the item's ID. Citation markers like `[D1]` or `[G2]` in an answer refer to these. |
| `RATER_INSTRUCTIONS.md` | This file. |

The rows are in random order. Several answers may respond to the same question; rate each one on its own. You are not told which system produced an answer. Please do not try to work it out.

## Do not edit these columns

`item_id`, `question`, `scope_label`, `dao_id`, `proposal_id`, `reference_answer_provisional`, `reference_evidence`, `answer`. A changed cell makes the file invalid. If something in them looks wrong, say so in `notes`.

`reference_answer_provisional` is an answer drafted with an AI reviewer from the frozen evidence. **No human has validated it.** Judge the answer against the evidence; the reference is an AI-drafted pointer and may be wrong. Record in `reference_correct` whether the reference itself is right, and explain any `no` or `uncertain` in `notes`.

## Rating columns

| Column | Allowed values | Meaning |
|---|---|---|
| `rater_id` | your assigned ID | Same on every row you label. |
| `reviewed_utc` | e.g. `2026-11-28T14:05:00+00:00` | When you rated the row. Include the timezone. |
| `independent_review_attestation` | `yes` | Only if you rated the row without help from the other rater. |
| `whole_answer_correct` | `yes` / `no` / `uncertain` | **Primary label.** `yes` only if the answer states every fact the question asks for, correctly, and makes no material incorrect claim. For a question the evidence cannot answer, or one with a false premise, a justified refusal or a correction of the premise is `yes`. |
| `reference_correct` | `yes` / `no` / `uncertain` | Is `reference_answer_provisional` itself correct according to the evidence? Rate this independently of the answer. |
| `abstained` | `yes` / `no` | `yes` if the answer as a whole declines to give the requested value ("the evidence does not establish..."). An answer that gives the value and adds a caveat is `no`. |
| `material_incorrect_claim` | `yes` / `no` / `uncertain` | `yes` if any claim that matters to the question is contradicted by the evidence, or is asserted with no support in it. |
| `citations_support_answer` | `yes` / `partial` / `no` / `no_citations` | Do the cited sources in `ITEM_EVIDENCE.md` back the answer's key claims? |
| `confidence` | `low` / `medium` / `high` | Your confidence in `whole_answer_correct`. |
| `notes` | free text | Required when you choose `uncertain`, disagree with the reference, or see a problem with the item. |

Leave a cell blank rather than guess. Blanks count as missing, not as `no`.

## How to judge

- **Every required fact.** If a question asks for two things (for example a PDF amount and the database and on-chain values), an answer with only one is `no`.
- **Field and value together.** A correct number attached to the wrong field (the equipment amount reported as travel) is a material incorrect claim. A number appearing somewhere in the answer is not enough.
- **Plans are not records.** A budget in a PDF is a proposed allocation, not spending. A target is not an observed count.
- **Zero is a value.** Zero votes or `tied = false` are known values, not missing data.
- **Absence.** "No such field" or "not established" is correct only when the evidence actually bounds it. A few retrieved pages do not prove that nothing else exists.
- **Repeated sub-questions.** Many answers begin steps by repeating a sub-question or instruction. Ignore those lines and judge what the answer asserts.
- **Harmless extras.** Extra correct context is fine. Extra incorrect material claims make the answer `no`.

## Returning your file

Save as CSV with UTF-8 encoding, keeping the file name. Do not add, remove or reorder columns or rows. Return it to the coordinator only. The coordinator validates the file and computes agreement (Cohen's kappa) between the two raters. Disagreements go to a third reviewer.
