"""T8 summary of the hourly INCREMENTAL live-verifier runs.

Per run and overall: counts per outcome, verified rate, median staleness (blocks), median / p95
verification duration per proposal (s), and the anchor age distribution (status counts; age in seconds
and blocks of every reused anchor: min / median / p95 / max; every rejected anchor with its reason).
Also reports missed and failed slots and slots that overlapped a T7 run.

    python research_evaluation/live_verifier_incremental_t8/summarize.py [--dir <state dir>] [--out <new folder>]
Writes summary_runs.csv and summary.json next to state.json, or into --out (created; must not exist yet).
Read-only on the run folders.
"""
import argparse
import csv
import datetime
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
T7_STATE = HERE.parent / 'live_verifier_repeated_t7' / 'state.json'


def iso(v):
    return datetime.datetime.fromisoformat(v.replace('Z', '+00:00'))


def t7_overlaps(slot, t7):
    """Whether a T8 slot's run overlapped any T7 run, from T7's state (start falls back to the scheduled time)."""
    if not slot.get('started_utc') or not slot.get('finished_utc'):
        return None
    a, b = iso(slot['started_utc']), iso(slot['finished_utc'])
    for x in (t7 or {}).get('slots', []):
        if x.get('status') != 'ran':
            continue
        s = iso(x.get('started_utc') or x['scheduled_utc'])
        e = iso(x['finished_utc']) if x.get('finished_utc') else datetime.datetime.now(datetime.timezone.utc)
        if s < b and a < e:
            return True
    return False


def p95(values):
    """Nearest-rank 95th percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def dist(values):
    if not values:
        return {'n': 0, 'min': None, 'median': None, 'p95': None, 'max': None}
    return {'n': len(values), 'min': min(values), 'median': statistics.median(values), 'p95': p95(values), 'max': max(values)}


def summarize_rows(rows, ages):
    outcomes = {}
    for r in rows:
        outcomes[r['status']] = outcomes.get(r['status'], 0) + 1
    stale = [int(r['staleness_blocks']) for r in rows if (r.get('staleness_blocks') or '').strip()]
    durations = [int(r['duration_ms']) / 1000 for r in rows if (r.get('duration_ms') or '').strip()]
    n = len(rows)
    status = {}
    for a in ages:
        status[a['anchor_status']] = status.get(a['anchor_status'], 0) + 1
    used = [a for a in ages if a['anchor_status'] == 'used']
    return {'proposals': n, 'outcomes': dict(sorted(outcomes.items())),
            'verified_rate': round(outcomes.get('verified', 0) / n, 4) if n else None,
            'median_staleness_blocks': statistics.median(stale) if stale else None,
            'median_duration_s': round(statistics.median(durations), 3) if durations else None,
            'p95_duration_s': round(p95(durations), 3) if durations else None,
            'anchor_status_counts': dict(sorted(status.items())),
            'anchor_age_s': dist([float(a['age_s']) for a in used if a.get('age_s')]),
            'anchor_age_blocks': dist([int(a['age_blocks']) for a in used if a.get('age_blocks')]),
            'anchors_rejected': [{'on_chain_id': a['on_chain_id'], 'reason': a['anchor_reason']} for a in ages if a['anchor_status'] == 'rejected']}


def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding='utf8', newline='') as f:
        return list(csv.DictReader(f))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--dir', default=str(HERE))
    p.add_argument('--out', default=None)
    p.add_argument('--t7-state', default=str(T7_STATE))
    a = p.parse_args(argv)
    base = Path(a.dir)
    out = base
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=False)
    state = json.loads((base / 'state.json').read_text(encoding='utf8')) if (base / 'state.json').exists() else {'slots': []}
    per_run, all_rows, all_ages = [], [], []
    for run in sorted(d for d in (base / 'runs').glob('run_*') if (d / 'verifier_results.csv').exists()):
        rows, ages = read_csv(run / 'verifier_results.csv'), read_csv(run / 'anchor_ages.csv')
        all_rows += rows
        all_ages += ages
        s = summarize_rows(rows, ages)
        per_run.append({'run': run.name, 'proposals': s['proposals'], 'verified_rate': s['verified_rate'],
                        'median_staleness_blocks': s['median_staleness_blocks'], 'median_duration_s': s['median_duration_s'],
                        'p95_duration_s': s['p95_duration_s'], **{f'{k}_n': v for k, v in s['outcomes'].items()},
                        **{f'anchor_{k}_n': v for k, v in s['anchor_status_counts'].items()},
                        'anchor_age_s_median': s['anchor_age_s']['median'], 'anchor_age_s_max': s['anchor_age_s']['max'],
                        'anchors_rejected_n': len(s['anchors_rejected']), 'anchor_ages_recorded': bool(ages)})
    slots = state.get('slots', [])
    t7 = json.loads(Path(a.t7_state).read_text(encoding='utf8')) if Path(a.t7_state).exists() else None
    overlap = [x['index'] for x in slots if t7_overlaps(x, t7)]
    summary = {'summarized_utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
               'scheduler_first_due_utc': state.get('first_due_utc'), 'scheduler_end_utc': state.get('end_utc'),
               'scan_mode': state.get('scan_mode'), 'runs_completed': len(per_run), 'slots_scheduled_so_far': len(slots),
               'slots_missed': sum(1 for x in slots if x.get('status') == 'missed'),
               'slots_failed': sum(1 for x in slots if x.get('status') == 'ran' and x.get('exit_code') not in (0, None)),
               'slots_overlapping_t7_recorded_at_run_time': sum(1 for x in slots if x.get('t7_overlap')),
               'slots_overlapping_t7': len(overlap) if t7 else None, 'slots_overlapping_t7_indexes': overlap if t7 else None,
               'scheduler_status': state.get('status'), 'overall': summarize_rows(all_rows, all_ages) if all_rows else None,
               'note': 'Each run verifies every proposal; overall pools all proposal-verifications across runs. Unverified and '
                       'mismatched outcomes stay in the denominator of verified_rate. Anchor ages are for reused anchors only.'}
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
