# Proxy vs strict reference match

Rescored 1862 saved responses; no model was called. Both scorers are automatic and provisional; neither establishes whole-answer correctness.

Strict = gold substring, or every gold number in a sentence naming the asked field (after removing echoed step headers); bounded questions match only when the answer itself is an abstention. Strict matches are a subset of proxy matches by construction. `false_abstention` = answerable question whose answer is itself an abstention.

| model | condition | n | proxy_n | proxy_substring_n | proxy_number_bag_n | proxy_cue_n | strict_n | strict_substring_n | strict_number_near_field_n | strict_abstention_n | proxy_only_n | false_abstention_n | median_answer_chars |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:0.6b | A1 | 133 | 13 | 8 | 1 | 4 | 12 | 8 | 1 | 3 | 1 | 12 | 330 |
| qwen3:0.6b | A12 | 133 | 14 | 8 | 2 | 4 | 13 | 8 | 2 | 3 | 1 | 16 | 361 |
| qwen3:0.6b | A2 | 133 | 25 | 16 | 5 | 4 | 23 | 16 | 4 | 3 | 2 | 15 | 414 |
| qwen3:0.6b | B1 | 133 | 13 | 1 | 2 | 10 | 11 | 1 | 2 | 8 | 2 | 74 | 213 |
| qwen3:0.6b | B2 | 133 | 39 | 26 | 3 | 10 | 35 | 26 | 3 | 6 | 4 | 18 | 304 |
| qwen3:0.6b | B3 | 133 | 8 | 0 | 1 | 7 | 5 | 0 | 1 | 4 | 3 | 15 | 284 |
| qwen3:0.6b | B4 | 133 | 23 | 14 | 5 | 4 | 21 | 14 | 4 | 3 | 2 | 16 | 384 |
| qwen3:4b-instruct | A1 | 133 | 56 | 28 | 22 | 6 | 48 | 28 | 18 | 2 | 8 | 1 | 806 |
| qwen3:4b-instruct | A12 | 133 | 84 | 43 | 35 | 6 | 73 | 43 | 27 | 3 | 11 | 2 | 1087 |
| qwen3:4b-instruct | A2 | 133 | 76 | 40 | 31 | 5 | 67 | 40 | 24 | 3 | 9 | 4 | 928 |
| qwen3:4b-instruct | B1 | 133 | 17 | 0 | 0 | 17 | 15 | 0 | 0 | 15 | 2 | 65 | 278 |
| qwen3:4b-instruct | B2 | 133 | 47 | 28 | 8 | 11 | 42 | 28 | 7 | 7 | 5 | 25 | 250 |
| qwen3:4b-instruct | B3 | 133 | 18 | 10 | 1 | 7 | 13 | 10 | 1 | 2 | 5 | 8 | 415 |
| qwen3:4b-instruct | B4 | 133 | 64 | 32 | 28 | 4 | 56 | 32 | 22 | 2 | 8 | 4 | 774 |
