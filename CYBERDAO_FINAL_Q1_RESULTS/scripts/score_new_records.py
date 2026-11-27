"""Score new response files (D6 equal-budget reruns, D7 B2+SQL) with the existing proxy and strict scorers.

No model calls. Failed or empty answers stay in every denominator (scored as no match).
Writes per-question rows and a per model x condition table, next to each input's run directory.

    python score_new_records.py <responses.jsonl> [<responses.jsonl> ...] --out <dir>
Run like analyze.py: from dao-platform/ with RAG_DEV_TOKEN set and the AI repo importable.
"""
import argparse
import csv
import json
import statistics
from pathlib import Path

import analyze as A


def score(paths):
    questions = {q['id']: q for q in A.read(A.R / 'exploratory_frozen_v2/remaining_unexposed_questions.json')}
    gold = {g['id']: g for g in A.read(A.R / 'benchmark_200/versions/claude_adjudicated_v3/confirmatory_gold.json')}
    rows = []
    for path in paths:
        for record in map(json.loads, Path(path).read_text(encoding='utf8').splitlines()):
            answer = record.get('answer') or ''
            body = answer.replace(record['question'], '')
            g = gold[record['id']]
            pp, sp = A.proxy_path(body, g), A.strict_path(body, g, questions[record['id']]['question'])
            rows.append({
                'id': record['id'], 'model': record['model'], 'condition': record['condition'],
                'category': record.get('category'), 'status': record.get('status'), 'error': (record.get('error') or '')[:80],
                'expected_behavior': g['expected_behavior'], 'answer_chars': len(answer), 'wall_ms': round(record.get('wall_ms') or 0),
                'failed': int(record.get('status') == 'failed' or not answer),
                'reference_match_proxy': int(pp is not None), 'proxy_path': pp,
                'strict_match': int(sp is not None), 'strict_path': sp,
                'false_abstention': int(g['expected_behavior'] == 'facts' and A.is_abstention(body)),
                'source_file': str(Path(path).as_posix()),
            })
    keys = {(r['id'], r['model'], r['condition']) for r in rows}
    assert len(keys) == len(rows), 'duplicate (id, model, condition) records'
    return rows


def table(rows):
    out = []
    for key in sorted({(r['model'], r['condition']) for r in rows}):
        s = [r for r in rows if (r['model'], r['condition']) == key]
        n = len(s)
        out.append({'model': key[0], 'condition': key[1], 'n': n, 'failed_n': sum(r['failed'] for r in s),
                    'timeouts_n': sum('Timeout' in r['error'] for r in s),
                    'proxy_n': sum(r['reference_match_proxy'] for r in s), 'strict_n': sum(r['strict_match'] for r in s),
                    'proxy_rate': round(sum(r['reference_match_proxy'] for r in s) / n, 4),
                    'strict_rate': round(sum(r['strict_match'] for r in s) / n, 4),
                    'false_abstention_n': sum(r['false_abstention'] for r in s),
                    'median_wall_s': round(statistics.median(r['wall_ms'] for r in s) / 1000, 1),
                    'max_wall_s': round(max(r['wall_ms'] for r in s) / 1000, 1)})
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('files', nargs='+')
    p.add_argument('--out', required=True)
    a = p.parse_args()
    rows = score(a.files)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'scored_per_question.csv').open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    groups = table(rows)
    (out / 'scored_summary.json').write_text(json.dumps({'records': len(rows), 'model_calls': 0,
        'denominators': 'all attempted records; failed or empty answers count as no match', 'groups': groups}, indent=2) + '\n', encoding='utf8')
    for g in groups:
        print(g)


if __name__ == '__main__':
    main()
