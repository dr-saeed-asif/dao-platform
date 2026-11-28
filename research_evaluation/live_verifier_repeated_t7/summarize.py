"""T7 summary of the repeated live-verifier runs.

Per run and overall: counts per outcome, verified rate, median staleness (blocks), and median / p95
verification duration per proposal (seconds). Also reports scheduled slots that were missed.

    python research_evaluation/live_verifier_repeated_t7/summarize.py [--dir <state dir>] [--out <new folder>]
Writes summary_runs.csv and summary.json next to state.json, or into --out (created; must not exist yet,
so a dated snapshot is never overwritten). Read-only on the run folders.
"""
import argparse
import csv
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent


def p95(values):
    """Nearest-rank 95th percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def summarize_rows(rows):
    outcomes = {}
    for r in rows:
        outcomes[r['status']] = outcomes.get(r['status'], 0) + 1
    stale = [int(r['staleness_blocks']) for r in rows if (r.get('staleness_blocks') or '').strip()]
    durations = [int(r['duration_ms']) / 1000 for r in rows if (r.get('duration_ms') or '').strip()]
    n = len(rows)
    return {'proposals': n, 'outcomes': dict(sorted(outcomes.items())),
            'verified_rate': round(outcomes.get('verified', 0) / n, 4) if n else None,
            'median_staleness_blocks': statistics.median(stale) if stale else None,
            'median_duration_s': round(statistics.median(durations), 3) if durations else None,
            'p95_duration_s': round(p95(durations), 3) if durations else None}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--dir', default=str(HERE))
    p.add_argument('--out', default=None)
    a = p.parse_args(argv)
    base = Path(a.dir)
    out = base
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=False)
    state = json.loads((base / 'state.json').read_text(encoding='utf8')) if (base / 'state.json').exists() else {'slots': []}
    per_run, all_rows = [], []
    for run in sorted(d for d in (base / 'runs').glob('run_*') if (d / 'verifier_results.csv').exists()):
        with (run / 'verifier_results.csv').open(encoding='utf8', newline='') as f:
            rows = list(csv.DictReader(f))
        all_rows += rows
        s = summarize_rows(rows)
        per_run.append({'run': run.name, **{k: v for k, v in s.items() if k != 'outcomes'},
                        **{f'{k}_n': v for k, v in s['outcomes'].items()}})
    slots = state.get('slots', [])
    summary = {'summarized_utc': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
               'scheduler_started_utc': state.get('started_utc'), 'scheduler_end_utc': state.get('end_utc'),
               'runs_completed': len(per_run), 'slots_scheduled_so_far': len(slots),
               'slots_missed': sum(1 for x in slots if x.get('status') == 'missed'),
               'slots_failed': sum(1 for x in slots if x.get('status') == 'ran' and x.get('exit_code') not in (0, None)),
               'scheduler_status': state.get('status'), 'overall': summarize_rows(all_rows) if all_rows else None,
               'note': 'Each run verifies every proposal; overall pools all proposal-verifications across runs. '
                       'Unverified and mismatched outcomes stay in the denominator of verified_rate.'}
    (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf8')
    if per_run:
        fields = sorted({k for r in per_run for k in r}, key=lambda k: (k != 'run', k))
        with (out / 'summary_runs.csv').open('w', encoding='utf8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(per_run)
    print(json.dumps(summary, indent=1))
    return summary


if __name__ == '__main__':
    main()
