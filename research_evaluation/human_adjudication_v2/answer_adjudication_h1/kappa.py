"""Cohen's kappa between the two H1 raters.

    python kappa.py --rater-1 R1.csv --rater-2 R2.csv --out <new dir> [--key coordinator_only/SAMPLE_KEY.csv]

Both submissions are validated against the blank rater file: same item IDs, no
duplicates, frozen columns (question, reference, answer ...) unchanged, labels
from the allowed sets, and distinct rater IDs. Any defect exits with code 2 and
writes nothing. Agreement uses only items both raters labelled for that field;
blanks are reported as missing, never imputed. With --key, the primary field is
also broken down by model and condition (unblinding: run only after both
submissions are sealed).
"""
import argparse
import csv
import datetime
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BLANK = HERE / 'rater_1' / 'ANSWER_RATINGS_H1_rater_1.csv'
FROZEN = ['item_id', 'question', 'scope_label', 'dao_id', 'proposal_id',
          'reference_answer_provisional', 'reference_evidence', 'answer']
LABELS = {
    'whole_answer_correct': {'yes', 'no', 'uncertain'},
    'reference_correct': {'yes', 'no', 'uncertain'},
    'abstained': {'yes', 'no'},
    'material_incorrect_claim': {'yes', 'no', 'uncertain'},
    'citations_support_answer': {'yes', 'partial', 'no', 'no_citations'},
    'confidence': {'low', 'medium', 'high'},
}
PRIMARY = 'whole_answer_correct'
BOOTSTRAP = 2000
SEED = 20261127


class InvalidSubmission(ValueError):
    pass


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        return reader.fieldnames or [], list(reader)


def same_text(value):
    """Spreadsheet saves may rewrite line endings or trailing space; content must not change."""
    return '\n'.join(line.rstrip() for line in (value or '').replace('\r\n', '\n').replace('\r', '\n').strip().split('\n'))


def validate(path, blank):
    """Return {item_id: row} with labels normalised to lower case, or raise InvalidSubmission."""
    fields, rows = read_rows(path)
    errors = []
    missing = [c for c in FROZEN + list(LABELS) + ['rater_id', 'reviewed_utc', 'independent_review_attestation'] if c not in fields]
    if missing:
        raise InvalidSubmission(f'{path}: missing columns {missing}')
    ids = [r['item_id'] for r in rows]
    dupes = sorted(k for k, n in Counter(ids).items() if n > 1)
    if dupes:
        errors.append(f'duplicate item_id {dupes[:5]}')
    if set(ids) != set(blank):
        errors.append(f'item IDs differ from the blank file (unknown {sorted(set(ids) - set(blank))[:5]}, missing {sorted(set(blank) - set(ids))[:5]})')
    out = {}
    raters = set()
    for r in rows:
        item = r['item_id']
        if item in blank:
            changed = [c for c in FROZEN if same_text(r.get(c)) != same_text(blank[item][c])]
            if changed:
                errors.append(f'{item}: frozen column(s) changed {changed}')
        clean = dict(r)
        labelled = False
        for field, allowed in LABELS.items():
            value = (r.get(field) or '').strip().lower()
            if value and value not in allowed:
                errors.append(f'{item}: {field}={r.get(field)!r} not in {sorted(allowed)}')
            clean[field] = value
            labelled |= bool(value)
        if labelled:
            rater = (r.get('rater_id') or '').strip()
            if not rater:
                errors.append(f'{item}: labelled row without rater_id')
            raters.add(rater)
            if (r.get('independent_review_attestation') or '').strip().lower() != 'yes':
                errors.append(f'{item}: labelled row without independent_review_attestation=yes')
            try:
                when = datetime.datetime.fromisoformat((r.get('reviewed_utc') or '').strip().replace('Z', '+00:00'))
                if when.tzinfo is None:
                    raise ValueError
            except ValueError:
                errors.append(f'{item}: reviewed_utc must be an ISO time with a timezone')
        out[item] = clean
    raters.discard('')
    if len(raters) > 1:
        errors.append(f'more than one rater_id in one file: {sorted(raters)}')
    if errors:
        raise InvalidSubmission(f'{path}: ' + '; '.join(errors[:20]) + (f' (+{len(errors) - 20} more)' if len(errors) > 20 else ''))
    return out, (raters.pop() if raters else None)


def cohen_kappa(pairs):
    """pairs: list of (label_1, label_2). Returns (kappa or None, p_o, p_e)."""
    n = len(pairs)
    if not n:
        return None, None, None
    p_o = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    p_e = sum(first[k] * second[k] for k in first.keys() | second.keys()) / (n * n)
    if p_e == 1:
        return None, p_o, p_e          # both raters used one identical label: kappa undefined
    return (p_o - p_e) / (1 - p_e), p_o, p_e


def bootstrap_ci(pairs, rng):
    if len(pairs) < 2:
        return None
    values = sorted(k for k in (cohen_kappa(rng.choices(pairs, k=len(pairs)))[0] for _ in range(BOOTSTRAP)) if k is not None)
    if len(values) < BOOTSTRAP * 0.9:
        return None
    return [values[int(0.025 * (len(values) - 1))], values[int(0.975 * (len(values) - 1))]]


def agreement(one, two, field, ids, rng):
    pairs = [(one[i][field], two[i][field]) for i in ids if one[i][field] and two[i][field]]
    kappa, p_o, p_e = cohen_kappa(pairs)
    labels = sorted(LABELS[field])
    matrix = {a: {b: sum(1 for x, y in pairs if (x, y) == (a, b)) for b in labels} for a in labels}
    return {'field': field, 'paired_n': len(pairs), 'items_n': len(ids),
            'missing_rater_1': sum(not one[i][field] for i in ids), 'missing_rater_2': sum(not two[i][field] for i in ids),
            'observed_agreement': p_o, 'expected_agreement': p_e, 'kappa': kappa,
            'kappa_bootstrap_95': bootstrap_ci(pairs, rng),
            'kappa_undefined_reason': 'both raters used a single identical label' if pairs and kappa is None else None,
            'confusion_rater_1_rows_rater_2_columns': matrix}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(rater_1, rater_2, out, key=None, blank_path=BLANK):
    _, blank_rows = read_rows(blank_path)
    blank = {r['item_id']: r for r in blank_rows}
    one, id_1 = validate(rater_1, blank)
    two, id_2 = validate(rater_2, blank)
    if id_1 and id_1 == id_2:
        raise InvalidSubmission(f'both files carry rater_id {id_1!r}; agreement needs two different raters')
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise InvalidSubmission(f'{out} is not empty; use a fresh output directory')
    ids = sorted(blank)
    rng = random.Random(SEED)
    fields = [agreement(one, two, f, ids, rng) for f in LABELS]
    report = {'generated_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'rater_1_id': id_1, 'rater_2_id': id_2,
              'inputs_sha256': {'rater_1': sha(rater_1), 'rater_2': sha(rater_2), 'blank': sha(blank_path)},
              'primary_field': PRIMARY, 'bootstrap_resamples': BOOTSTRAP, 'seed': SEED, 'fields': fields}
    if key:
        meta = {r['item_id']: r for r in csv.DictReader(Path(key).open(encoding='utf-8-sig'))}
        groups = defaultdict(list)
        for i in ids:
            groups[(meta[i]['model'], meta[i]['condition'])].append(i)
        report['inputs_sha256']['key'] = sha(key)
        report['primary_by_model_condition'] = [
            {'model': m, 'condition': c, **{k: v for k, v in agreement(one, two, PRIMARY, g, rng).items() if k != 'field'}}
            for (m, c), g in sorted(groups.items())]
    out.mkdir(parents=True, exist_ok=True)
    (out / 'agreement.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    with (out / 'disagreements.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['item_id', *[f'{f}_rater_{n}' for f in LABELS for n in (1, 2)], 'notes_rater_1', 'notes_rater_2'])
        for i in ids:
            if any(one[i][f] != two[i][f] for f in LABELS):
                w.writerow([i, *[x[i][f] for f in LABELS for x in (one, two)], one[i].get('notes', ''), two[i].get('notes', '')])
    fmt = lambda x: '' if x is None else f'{x:.3f}'
    md = ['# H1 inter-rater agreement (Cohen\'s kappa)', '',
          f'Raters: `{id_1}` and `{id_2}`. Only items labelled by both raters count; blanks are missing, not imputed. '
          f'95% intervals: item bootstrap, {BOOTSTRAP} resamples.', '',
          '| field | paired n | missing r1 | missing r2 | observed | expected | kappa | 95% CI |', '|---|---|---|---|---|---|---|---|']
    for a in fields:
        ci = a['kappa_bootstrap_95']
        md.append(f"| {a['field']} | {a['paired_n']} | {a['missing_rater_1']} | {a['missing_rater_2']} | {fmt(a['observed_agreement'])} | "
                  f"{fmt(a['expected_agreement'])} | {fmt(a['kappa']) or 'undefined'} | {'' if not ci else f'{ci[0]:.3f} to {ci[1]:.3f}'} |")
    if key:
        md += ['', f'## {PRIMARY} by model and condition', '', '| model | condition | paired n | observed | kappa |', '|---|---|---|---|---|']
        md += [f"| {g['model']} | {g['condition']} | {g['paired_n']} | {fmt(g['observed_agreement'])} | {fmt(g['kappa']) or 'undefined'} |"
               for g in report['primary_by_model_condition']]
    (out / 'AGREEMENT.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--rater-1', required=True)
    p.add_argument('--rater-2', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--key')
    p.add_argument('--blank', default=str(BLANK))
    a = p.parse_args(argv)
    try:
        report = run(a.rater_1, a.rater_2, a.out, a.key, Path(a.blank))
    except InvalidSubmission as e:
        print(f'INVALID: {e}', file=sys.stderr)
        return 2
    for f in report['fields']:
        print(f"{f['field']}: n={f['paired_n']} kappa={f['kappa']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
