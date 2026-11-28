"""H1 human accuracy per model and condition, from two rater files plus third-reviewer resolutions.

    python accuracy.py --rater-1 submissions/rater_1.csv --rater-2 submissions/rater_2.csv \
        --resolutions submissions/resolutions.csv --key coordinator_only/SAMPLE_KEY.csv \
        --excluded coordinator_only/EXCLUDED_EMPTY_ANSWERS.csv --out submissions/accuracy-01

Run only after both submissions are sealed and the third reviewer has returned resolutions:
--key unblinds the items.

Final label of an item, per field (whole_answer_correct, reference_correct):
  * both raters gave the same label -> that label;
  * otherwise (different labels, or only one rater labelled) -> the third reviewer's label;
  * neither rater labelled -> missing.
A disagreement without a resolution is an error (exit 2, nothing written), as is a
resolution for an item the raters agree on, an unknown item or field, a label outside
the allowed set, a duplicate, or a reviewer who is also one of the raters.

Only the label 'yes' counts as correct; 'no' and 'uncertain' do not. Accuracy is reported twice:
  (a) rated:   correct / items with a final label;
  (b) planned: correct / planned items per cell (rated items + excluded empty answers);
      excluded empty answers and missing labels count as not correct.
Every rate has a Wilson 95% interval.

Resolutions file columns: item_id, field, resolved_label, reviewer_id, resolved_utc.
"""
import argparse
import csv
import datetime
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import kappa

FIELDS = ['whole_answer_correct', 'reference_correct']
RESOLUTION_COLUMNS = ['item_id', 'field', 'resolved_label', 'reviewer_id', 'resolved_utc']
Z = 1.959963984540054


def wilson(k, n):
    """Wilson score 95% interval for k successes in n trials; None when n == 0."""
    if n == 0:
        return None
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def rate(k, n):
    return {'correct': k, 'n': n, 'rate': (k / n) if n else None, 'wilson_95': wilson(k, n)}


def read_resolutions(path, items, one, two, rater_ids):
    fields, rows = kappa.read_rows(path)
    missing = [c for c in RESOLUTION_COLUMNS if c not in fields]
    if missing:
        raise kappa.InvalidSubmission(f'{path}: missing columns {missing}')
    errors, out = [], {}
    for r in rows:
        item, field = (r.get('item_id') or '').strip(), (r.get('field') or '').strip()
        label = (r.get('resolved_label') or '').strip().lower()
        reviewer = (r.get('reviewer_id') or '').strip()
        if item not in items:
            errors.append(f'unknown item_id {item!r}')
            continue
        if field not in FIELDS:
            errors.append(f'{item}: field {field!r} not in {FIELDS}')
            continue
        if label not in kappa.LABELS[field]:
            errors.append(f'{item}: {field} resolved_label {label!r} not in {sorted(kappa.LABELS[field])}')
        if not reviewer:
            errors.append(f'{item}: resolution without reviewer_id')
        elif reviewer in rater_ids:
            errors.append(f'{item}: reviewer {reviewer!r} is one of the two raters')
        try:
            when = datetime.datetime.fromisoformat((r.get('resolved_utc') or '').strip().replace('Z', '+00:00'))
            if when.tzinfo is None:
                raise ValueError
        except ValueError:
            errors.append(f'{item}: resolved_utc must be an ISO time with a timezone')
        if (item, field) in out:
            errors.append(f'{item}: duplicate resolution for {field}')
        a, b = one[item][field], two[item][field]
        if a and a == b:
            errors.append(f'{item}: resolution for {field}, but both raters gave {a!r}')
        if not a and not b:
            errors.append(f'{item}: resolution for {field}, but neither rater labelled it')
        out[(item, field)] = label
    if errors:
        raise kappa.InvalidSubmission(f'{path}: ' + '; '.join(errors[:20]) + (f' (+{len(errors) - 20} more)' if len(errors) > 20 else ''))
    return out


def final_labels(one, two, resolutions, items):
    labels, unresolved = {}, []
    for i in items:
        for f in FIELDS:
            a, b = one[i][f], two[i][f]
            if a and a == b:
                labels[(i, f)] = (a, 'agreed')
            elif not a and not b:
                labels[(i, f)] = ('', 'missing')
            elif (i, f) in resolutions:
                labels[(i, f)] = (resolutions[(i, f)], 'resolved')
            else:
                unresolved.append(f'{i}:{f}')
    if unresolved:
        raise kappa.InvalidSubmission(f'{len(unresolved)} disagreement(s) without a resolution: {unresolved[:10]}')
    return labels


def run(rater_1, rater_2, resolutions_path, key, excluded, out, blank_path=kappa.BLANK):
    _, blank_rows = kappa.read_rows(blank_path)
    blank = {r['item_id']: r for r in blank_rows}
    one, id_1 = kappa.validate(rater_1, blank)
    two, id_2 = kappa.validate(rater_2, blank)
    if id_1 and id_1 == id_2:
        raise kappa.InvalidSubmission(f'both files carry rater_id {id_1!r}')
    items = sorted(blank)
    resolutions = read_resolutions(resolutions_path, set(items), one, two, {id_1, id_2} - {None})
    labels = final_labels(one, two, resolutions, items)

    meta = {r['item_id']: r for r in kappa.read_rows(key)[1]}
    if set(meta) != set(items):
        raise kappa.InvalidSubmission('key item IDs differ from the blank rater file')
    excl = Counter((r['model'], r['condition']) for r in kappa.read_rows(excluded)[1])
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise kappa.InvalidSubmission(f'{out} is not empty; use a fresh output directory')

    cells = defaultdict(list)
    for i in items:
        cells[(meta[i]['model'], meta[i]['condition'])].append(i)
    for cell in excl:
        cells.setdefault(cell, [])

    def summarise(ids, excluded_n):
        w = [labels[(i, 'whole_answer_correct')][0] for i in ids]
        ref = [labels[(i, 'reference_correct')][0] for i in ids]
        rated = [x for x in w if x]
        correct = sum(x == 'yes' for x in w)
        ref_rated = [x for x in ref if x]
        return {
            'items_in_sample': len(ids),
            'excluded_empty_answers': excluded_n,
            'planned_n': len(ids) + excluded_n,
            'whole_answer_labels': dict(Counter(x or 'missing' for x in w)),
            'whole_answer_correct_rated': rate(correct, len(rated)),
            'whole_answer_correct_planned': rate(correct, len(ids) + excluded_n),
            'reference_correct_labels': dict(Counter(x or 'missing' for x in ref)),
            'reference_correct_rated': rate(sum(x == 'yes' for x in ref_rated), len(ref_rated)),
        }

    by_cell = [{'model': m, 'condition': c, **summarise(ids, excl.get((m, c), 0))} for (m, c), ids in sorted(cells.items())]
    overall = summarise(items, sum(excl.values()))
    sources = Counter(src for (_, f), (_, src) in labels.items() if f == 'whole_answer_correct')
    report = {
        'generated_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'rater_1_id': id_1, 'rater_2_id': id_2,
        'reviewers': sorted({r for r in (x.get('reviewer_id', '').strip() for x in kappa.read_rows(resolutions_path)[1]) if r}),
        'inputs_sha256': {'rater_1': kappa.sha(rater_1), 'rater_2': kappa.sha(rater_2), 'resolutions': kappa.sha(resolutions_path),
                          'key': kappa.sha(key), 'excluded': kappa.sha(excluded), 'blank': kappa.sha(blank_path)},
        'correct_label': 'yes', 'not_correct_labels': ['no', 'uncertain'],
        'whole_answer_label_source': dict(sources),
        'overall': overall,
        'by_model_condition': by_cell,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / 'accuracy.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    with (out / 'final_labels.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['item_id', 'model', 'condition', 'question_id', *[x for fl in FIELDS for x in (fl, f'{fl}_source')]])
        for i in items:
            w.writerow([i, meta[i]['model'], meta[i]['condition'], meta[i].get('question_id', ''),
                        *[x for fl in FIELDS for x in labels[(i, fl)]]])

    def pct(r):
        if r['rate'] is None:
            return 'n/a'
        lo, hi = r['wilson_95']
        return f"{r['correct']}/{r['n']} = {100 * r['rate']:.1f}% ({100 * lo:.1f}–{100 * hi:.1f})"

    md = ['# H1 human accuracy (whole_answer_correct)', '',
          f'Raters `{id_1}` and `{id_2}`; disagreements resolved by {", ".join(report["reviewers"]) or "nobody (none needed)"}. '
          "Only 'yes' counts as correct. Intervals are Wilson 95%.", '',
          '- **Rated:** correct / items with a final label.',
          '- **Planned:** correct / planned items (sample items + excluded empty answers); excluded and missing count as not correct.', '',
          '| model | condition | planned n | excluded empty | rated n | accuracy, rated | accuracy, planned | reference correct, rated |',
          '|---|---|---:|---:|---:|---|---|---|']
    for r in by_cell + [{'model': 'all', 'condition': 'all', **overall}]:
        md.append(f"| {r['model']} | {r['condition']} | {r['planned_n']} | {r['excluded_empty_answers']} | "
                  f"{r['whole_answer_correct_rated']['n']} | {pct(r['whole_answer_correct_rated'])} | "
                  f"{pct(r['whole_answer_correct_planned'])} | {pct(r['reference_correct_rated'])} |")
    md += ['', f"Label sources for whole_answer_correct: {dict(sources)}."]
    (out / 'ACCURACY.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ('--rater-1', '--rater-2', '--resolutions', '--key', '--excluded', '--out'):
        p.add_argument(a, required=True)
    p.add_argument('--blank', default=str(kappa.BLANK))
    a = p.parse_args(argv)
    try:
        report = run(a.rater_1, a.rater_2, a.resolutions, a.key, a.excluded, a.out, Path(a.blank))
    except kappa.InvalidSubmission as e:
        print(f'INVALID: {e}', file=sys.stderr)
        return 2
    for r in report['by_model_condition']:
        print(f"{r['model']} {r['condition']}: rated {r['whole_answer_correct_rated']['rate']} planned {r['whole_answer_correct_planned']['rate']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
