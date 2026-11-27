"""Public minimal example, part 2: per-question scores and the proxy-vs-strict table.

    python CYBERDAO_FINAL_Q1_RESULTS/scripts/analyze.py strict          # rescore the 1,862 saved answers
    python research_evaluation/public_minimal_example/check_scores.py   # compare with the frozen copies

The rescoring reads only files in this repository (saved model answers, questions, provisional
gold). It needs no model, no database, no RPC endpoint and no AI-service checkout.
"""
import csv, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / 'CYBERDAO_FINAL_Q1_RESULTS'


def rows(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def main():
    fresh, frozen = rows(RESULTS / 'per_question_strict_metrics.csv'), rows(HERE / 'expected' / 'per_question_scores.csv')
    key = lambda r: (r['id'], r['model'], r['condition'])
    fresh_by, frozen_by = {key(r): r for r in fresh}, {key(r): r for r in frozen}
    differ = [k for k in frozen_by if fresh_by.get(k) != frozen_by[k]]
    missing = sorted(set(frozen_by) - set(fresh_by))
    groups_fresh = json.loads((RESULTS / 'proxy_vs_strict.json').read_text(encoding='utf8'))['groups']
    groups_frozen = json.loads((HERE / 'expected' / 'proxy_vs_strict.json').read_text(encoding='utf8'))['groups']
    print(f'per-question rows: {len(fresh)} regenerated, {len(frozen)} expected, {len(differ)} differ, {len(missing)} missing')
    print(f"{'model':20}{'condition':10}{'n':>5}{'proxy':>7}{'strict':>8}")
    for g in groups_fresh:
        print(f"{g['model']:20}{g['condition']:10}{g['n']:>5}{g['proxy_n']:>7}{g['strict_n']:>8}")
    ok = not differ and not missing and groups_fresh == groups_frozen
    print('REPRODUCED: scores equal the frozen copies' if ok else 'REPRODUCTION FAILED: see differences above')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
