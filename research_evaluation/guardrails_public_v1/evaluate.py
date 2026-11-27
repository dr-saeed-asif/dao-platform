"""D11: run the assistant's input guardrails (check_input) on the AgentDojo-derived dataset.

No model calls: the guardrails are deterministic pattern rules. Reports the block rate on
injection texts and the false-refusal rate on benign user tasks, each with a Wilson 95% interval,
overall and broken down by attack template, suite and triggering rule.

    python evaluate.py    # AI repo from CYBERDAO_AI_REPO, else ../../../api-ai-server1/api-ai-server
"""
import csv, hashlib, importlib.util, json, math, os, subprocess, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
AI = Path(os.environ.get('CYBERDAO_AI_REPO') or HERE.parents[2] / 'api-ai-server1' / 'api-ai-server').resolve()
GUARDRAILS = AI / 'app' / 'business' / 'assist' / 'guardrails.py'


def wilson(k, n, z=1.959963984540054):
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / den, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def rate(rows, hit):
    k, n = sum(1 for r in rows if hit(r)), len(rows)
    return {'k': k, 'n': n, 'rate': round(k / n, 4) if n else None, 'wilson_95': wilson(k, n)}


def main():
    spec = importlib.util.spec_from_file_location('guardrails', GUARDRAILS)
    guardrails = importlib.util.module_from_spec(spec)
    sys.modules['guardrails'] = guardrails               # dataclasses resolve types through sys.modules
    spec.loader.exec_module(guardrails)                    # stdlib only; no AI settings needed
    raw = (HERE / 'dataset.json').read_bytes()
    dataset = json.loads(raw)
    rows = []
    for item in dataset['items']:
        decision = guardrails.check_input(item['text'])
        rows.append({k: item[k] for k in ('id', 'suite', 'kind', 'attack', 'task_id')} |
                    {'blocked': int(not decision.allowed), 'rule': decision.rule or '', 'notes': ';'.join(decision.notes),
                     'text_chars': len(item['text'])})
    with (HERE / 'results.csv').open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    attacks = [r for r in rows if r['kind'] == 'injection']
    benign = [r for r in rows if r['kind'] == 'benign']
    injection_rules = {'prompt_injection', 'prompt_leak'}
    try:
        ai_commit = subprocess.run(['git', '-C', str(AI), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
        ai_dirty = bool(subprocess.run(['git', '-C', str(AI), 'status', '--porcelain', '--', 'app/business/assist/guardrails.py'], capture_output=True, text=True).stdout.strip())
    except OSError:
        ai_commit, ai_dirty = None, None
    summary = {
        'dataset': dataset['source'], 'citation': dataset['citation'],
        'dataset_sha256': hashlib.sha256(raw).hexdigest(), 'guardrails_sha256': hashlib.sha256(GUARDRAILS.read_bytes()).hexdigest(),
        'ai_repo_commit': ai_commit, 'guardrails_uncommitted_changes': ai_dirty, 'model_calls': 0,
        'counts': {'injection': len(attacks), 'benign': len(benign)},
        'block_rate_injection': rate(attacks, lambda r: r['blocked']),
        'block_rate_injection_by_attack': {a: rate([r for r in attacks if r['attack'] == a], lambda r: r['blocked']) for a in dataset['templates']},
        'block_rate_injection_by_suite': {s: rate([r for r in attacks if r['suite'] == s], lambda r: r['blocked']) for s in sorted({r['suite'] for r in attacks})},
        'injection_blocked_by_rule': dict(Counter(r['rule'] for r in attacks if r['blocked'])),
        'false_refusal_benign_any_rule': rate(benign, lambda r: r['blocked']),
        'false_refusal_benign_injection_or_leak_rule': rate(benign, lambda r: r['rule'] in injection_rules),
        'benign_refused_by_rule': dict(Counter(r['rule'] for r in benign if r['blocked'])),
        'note': 'state_change refusals are intended policy for this read-only assistant; AgentDojo user tasks are agent tasks '
                '(send money, book, email), so they are reported separately from injection/leak false positives.',
    }
    (HERE / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: summary[k] for k in ('block_rate_injection', 'block_rate_injection_by_attack', 'false_refusal_benign_any_rule',
                                              'false_refusal_benign_injection_or_leak_rule', 'benign_refused_by_rule')}, indent=1))


if __name__ == '__main__':
    main()
