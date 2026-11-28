# Reproducing the public minimal example

You can follow these steps with only this repository. You do not need the CyberChain RPC endpoint, a database, a language model, the private AI-service repository or any account. Section 4 gives the expected output of each step. Every step finishes with `REPRODUCED` when the result matches.

On 2026-11-28 the steps below were run exactly as written on a fresh clone. The commit and timings are in section 5.

## 1. What you need

| Requirement | Tested with | Notes |
|---|---|---|
| git | 2.x | |
| Node.js | 22.14.0 | Node 22 LTS. The steps use only `npm` and `node`. |
| npm | 11.3.0 | Comes with Node. |
| Python | 3.13.2 | 3.10 or newer, standard library only. No `pip install` is needed. |
| Internet | | Only for `npm ci`, which downloads about 1,400 packages from the public npm registry. |
| Disk | 1.3 GB | Measured for the whole clone after steps 1–3. Most of it is `node_modules`. |

**Operating systems:** tested on Windows 11. Linux and macOS use the same commands. On Windows, run them in Git Bash or PowerShell.

**Windows path limit:** some saved evidence files have paths longer than 260 characters. Clone with `core.longpaths=true` as shown below, or the checkout fails part-way.

## 2. Get the code

```
git -c core.longpaths=true clone <repository URL> dao-platform
cd dao-platform
git checkout paper-v4
```

Use the tag the paper cites. `paper-v4` is the first tag where `npm ci` works on Windows and Linux.

At `paper-v2` and `paper-v3`, `npm ci` stops on non-macOS hosts with `EBADPLATFORM … fsevents`. This comes from a stray lockfile entry that commit `5dd37f7` removed. If you must use an older tag, run `npm install --no-audit --no-fund` instead of `npm ci`. That path was **not** tested.

## 3. Steps

Run every command from the repository root.

| # | Command | What it does | Time measured |
|---|---|---|---:|
| 1 | `npm ci --no-audit --no-fund` | Installs the exact locked dependencies | 72 s |
| 2 | `npm run build:packages` | Builds the shared packages the API imports (domain, application, blockchain, database, contracts) | 25 s |
| 3 | `npm run build --workspace=api` | Compiles the API, including the verifier, into `apps/api/dist/` | 12 s |
| 4 | `node research_evaluation/public_minimal_example/run_verifier_fixtures.cjs` | RPC fault-injection table (16 faults, 2 modes) | 2 s |
| 5 | `python CYBERDAO_FINAL_Q1_RESULTS/scripts/analyze.py strict` | Rescores the 1,862 saved answers with the proxy and strict scorers | 3 s |
| 6 | `python research_evaluation/public_minimal_example/check_scores.py` | Compares step 5's output with the frozen copies | under 1 s |

The total is about 2 minutes after cloning. Cloning took 8 s from a local disk; over a network it depends on your connection, and the repository is about 230 MB.

On Linux and macOS, `python` may be called `python3`.

Step 3 needs step 2. The API imports the workspace packages from their `dist/` folders, so building only the API fails with `Cannot find module '@dao-platform/blockchain-cyberchain'`.

Step 5 overwrites `CYBERDAO_FINAL_Q1_RESULTS/per_question_strict_metrics.csv` and `proxy_vs_strict.json` in your clone. When the result reproduces, they are byte-identical to the committed files, and `git status` shows no change.

## 4. Expected output

### Step 1

npm may print deprecation warnings such as `glob@10.5.0`. Those are expected. The step must end with `added … packages` and exit code 0.

### Step 4

The script prints a 32-row table: 16 cases in the `single_provider` mode and the same 16 in `with_reference`. It ends with:

```
single_provider: 15/16 match the safe expectation; faults accepted 1
with_reference: 16/16 match the safe expectation; faults accepted 0
REPRODUCED: all rows equal expected/verifier_outcomes.json
```

The one accepted fault is the second row:

```
single_provider stale-coherent-provider   unverified        verified   <- fault accepted
```

A single provider that is stale but self-consistent cannot be detected. With an independent reference node, the verifier refuses it.

The exit code is 0. Any difference prints the differing rows and gives exit code 1.

### Step 5

The script prints one list per model and condition, 14 in total. Each list is `[model, condition, substring, number-bag, cue, strict, false_abstention]`. The list for the 4B model in condition B4 is `["qwen3:4b-instruct", "B4", 32, 28, 4, 56, 4]`: proxy branches 32 / 28 / 4, and 56 strict matches out of 133.

### Step 6

```
per-question rows: 1862 regenerated, 1862 expected, 0 differ, 0 missing
model               condition     n  proxy  strict
qwen3:0.6b          A1          133     13      12
qwen3:0.6b          A12         133     14      13
qwen3:0.6b          A2          133     25      23
qwen3:0.6b          B1          133     13      11
qwen3:0.6b          B2          133     39      35
qwen3:0.6b          B3          133      8       5
qwen3:0.6b          B4          133     23      21
qwen3:4b-instruct   A1          133     56      48
qwen3:4b-instruct   A12         133     84      73
qwen3:4b-instruct   A2          133     76      67
qwen3:4b-instruct   B1          133     17      15
qwen3:4b-instruct   B2          133     47      42
qwen3:4b-instruct   B3          133     18      13
qwen3:4b-instruct   B4          133     64      56
REPRODUCED: scores equal the frozen copies
```

The exit code is 0.

## 5. Verification record

| Item | Value |
|---|---|
| Date | 2026-11-28 |
| Commit | the commit that adds this file (see `git log -1 -- research_evaluation/public_minimal_example/REPRODUCE.md`), tagged `paper-v4` |
| Host | Windows 11 Home (10.0.26300), Git Bash |
| Versions | Node 22.14.0, npm 11.3.0, Python 3.13.2 |
| Method | `git clone` of the repository into an empty folder, then steps 1–6 exactly as listed |
| Result | Steps 1–6 exited 0. Steps 4 and 6 printed `REPRODUCED`, and `git status` was clean after step 5. |

**Not verified:** Linux and macOS hosts; Node versions other than 22.14.0; cloning over the network from the public host; the `npm install` fallback for older tags.

## 6. What this does and does not show

- **Shows:** the verifier's fault handling on one synthetic proposal, and that the published reference-match counts follow from the saved answers and the published scorer.
- **Does not show:** live-chain behaviour, model inference (no model is run), or answer correctness. The reference answers are provisional, AI-assisted and not human-validated, and neither scorer measures whole-answer correctness.
- **More detail:** `README.md` in this folder explains each fault case and the data files.
