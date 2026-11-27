"""Build the H1 blinded answer-adjudication sample (no model calls).

Population: saved responses for conditions B2, B4, A12 and B2_SQL (the D7 baseline, run
2026-11-27) from both models (8 cells x 133 questions). Questions are drawn stratified by category; every
non-empty response of a drawn question is included, so conditions can be
compared on the same questions. Items are shuffled and given blinded IDs.
Model, condition and automatic scores go only to coordinator_only/.

    python build_sample.py            # writes rater files, evidence, key, manifest
"""
import csv
import datetime
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                      # dao-platform
RESULTS = ROOT / 'CYBERDAO_FINAL_Q1_RESULTS'
RE = ROOT / 'research_evaluation'
TEMPLATE = HERE.parent / 'templates' / 'ANSWER_RATING_TEMPLATE.csv'
RESPONSE_FILES = [RESULTS / 'raw/responses.jsonl', RESULTS / 'raw/frozen_rag_responses.jsonl',
                  RESULTS / 'b2_sql_d7/raw/responses.jsonl',
                  RESULTS / 'live_campaign/raw/responses.jsonl']
QUESTIONS = RE / 'exploratory_frozen_v2/remaining_unexposed_questions.json'
GOLD = RE / 'benchmark_200/versions/claude_adjudicated_v3/confirmatory_gold.json'
AUTO = RESULTS / 'per_question_strict_metrics.csv'
AUTO_B2_SQL = RESULTS / 'b2_sql_d7/scored/scored_per_question.csv'

CONDITIONS = ('B2', 'B4', 'A12', 'B2_SQL')
SEED = 20261127
QUESTIONS_N = 56
MIN_ITEMS = 300
FROZEN = ['item_id', 'question', 'scope_label', 'dao_id', 'proposal_id',
          'reference_answer_provisional', 'reference_evidence', 'answer']
RATING = ['rater_id', 'reviewed_utc', 'independent_review_attestation', 'whole_answer_correct', 'reference_correct',
          'abstained', 'material_incorrect_claim', 'citations_support_answer', 'confidence', 'notes']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def allocate(counts, total):
    """Largest-remainder proportional allocation, ties broken by stratum name."""
    n = sum(counts.values())
    exact = {k: total * v / n for k, v in counts.items()}
    out = {k: int(x) for k, x in exact.items()}
    for k in sorted(exact, key=lambda k: (-(exact[k] - out[k]), k))[:total - sum(out.values())]:
        out[k] += 1
    return out


def shown_sources(sources):
    """Only fields present for every condition, so source metadata cannot reveal the pipeline."""
    out = []
    for s in sources or []:
        meta = s.get('metadata') or {}
        item = {'source_id': s.get('source_id'), 'content': s.get('content') or ''}
        filename = s.get('filename') or meta.get('filename')
        page = s.get('page_number', meta.get('page_number'))
        if filename:
            item['filename'] = filename
        if page is not None:
            item['page_number'] = page
        out.append(item)
    return out


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as f:      # BOM so spreadsheet apps read UTF-8
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, '') for k in fields} for r in rows)


def main():
    header = TEMPLATE.read_text(encoding='utf-8').strip().split(',')
    assert header == FROZEN + RATING, 'templates/ANSWER_RATING_TEMPLATE.csv does not match build_sample.py'
    questions = {q['id']: q for q in read_json(QUESTIONS)}
    gold = {g['id']: g for g in read_json(GOLD)}
    auto = {(r['id'], r['model'], r['condition']): r
            for path in (AUTO, AUTO_B2_SQL) for r in csv.DictReader(path.open(encoding='utf-8-sig'))}
    responses = [json.loads(line) for f in RESPONSE_FILES for line in f.read_text(encoding='utf-8').splitlines()]
    cells = [r for r in responses if r['condition'] in CONDITIONS]
    models = sorted({r['model'] for r in cells})
    assert len(models) == 2 and len(cells) == 2 * len(CONDITIONS) * len(questions), (models, len(cells))

    rng = random.Random(SEED)
    by_category = defaultdict(list)
    for qid in sorted(questions):
        by_category[questions[qid]['category']].append(qid)
    quota = allocate({k: len(v) for k, v in by_category.items()}, QUESTIONS_N)
    drawn = sorted(qid for cat in sorted(by_category) for qid in rng.sample(by_category[cat], quota[cat]))
    previous = HERE / 'SAMPLE_MANIFEST.json'
    if previous.exists():   # adding a condition must not change which questions are sampled
        assert drawn == json.loads(previous.read_text(encoding='utf-8'))['question_ids_drawn'], 'question draw changed'

    included, excluded = [], []
    for r in sorted(cells, key=lambda r: (r['id'], r['model'], r['condition'])):
        if r['id'] not in drawn:
            continue
        (included if (r.get('answer') or '').strip() else excluded).append(r)
    if len(included) < MIN_ITEMS:
        sys.exit(f'only {len(included)} rateable responses; raise QUESTIONS_N')
    rng.shuffle(included)

    rater_rows, evidence, key = [], [], []
    for i, r in enumerate(included, 1):
        item_id = f'H1-{i:04d}'
        q, g = questions[r['id']], gold[r['id']]
        a = auto.get((r['id'], r['model'], r['condition']), {})
        rater_rows.append({
            'item_id': item_id, 'question': r['question'], 'scope_label': q['scope_label'],
            'dao_id': q.get('dao', ''), 'proposal_id': q.get('proposal', ''),
            'reference_answer_provisional': g['expected_answer'],
            'reference_evidence': '; '.join(g.get('reviewer_evidence_refs') or g.get('source_identifiers') or []),
            'answer': r['answer'],
        })
        evidence.append({'item_id': item_id, 'question': r['question'], 'sources': shown_sources(r.get('sources'))})
        key.append({'item_id': item_id, 'question_id': r['id'], 'category': q['category'],
                    'scope_label': q['scope_label'], 'model': r['model'], 'condition': r['condition'],
                    'status': r.get('status'), 'expected_behavior': g['expected_behavior'],
                    'answer_sha256': hashlib.sha256(r['answer'].encode('utf-8')).hexdigest(),
                    'reference_match_proxy': a.get('reference_match_proxy'),
                    'strict_match': a.get('strict_match'), 'false_abstention_strict': a.get('false_abstention')})

    for n in (1, 2):
        write_csv(HERE / f'rater_{n}' / f'ANSWER_RATINGS_H1_rater_{n}.csv', rater_rows, FROZEN + RATING)
    with (HERE / 'ITEM_EVIDENCE.jsonl').open('w', encoding='utf-8', newline='\n') as f:
        for e in evidence:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    md = ['# H1 item evidence', '',
          'Sources the system retrieved for each item, in the order it received them. '
          'Citation markers such as [D1] or [G1] in an answer refer to these source IDs.', '']
    for e in evidence:
        md += [f'## {e["item_id"]}', '', f'**Question:** {e["question"]}', '']
        if not e['sources']:
            md += ['_No sources were retrieved for this answer._', '']
        for s in e['sources']:
            where = ', '.join(x for x in (s.get('filename'), f'page {s["page_number"]}' if 'page_number' in s else None) if x)
            md += [f'### [{s["source_id"]}]' + (f' {where}' if where else ''), '', '```text', s['content'].rstrip(), '```', '']
    (HERE / 'ITEM_EVIDENCE.md').write_text('\n'.join(md), encoding='utf-8')

    write_csv(HERE / 'coordinator_only' / 'SAMPLE_KEY.csv', key, list(key[0]))
    write_csv(HERE / 'coordinator_only' / 'EXCLUDED_EMPTY_ANSWERS.csv',
              [{'question_id': r['id'], 'model': r['model'], 'condition': r['condition'],
                'status': r.get('status'), 'error': r.get('error') or ''} for r in excluded],
              ['question_id', 'model', 'condition', 'status', 'error'])
    rater_files = {f'rater_{n}/ANSWER_RATINGS_H1_rater_{n}.csv': sha(HERE / f'rater_{n}' / f'ANSWER_RATINGS_H1_rater_{n}.csv') for n in (1, 2)}
    manifest = {
        'generated_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'purpose': 'H1 blinded human adjudication of saved answers; no model calls',
        'seed': SEED, 'conditions': list(CONDITIONS), 'models': models,
        'population_responses': len(cells), 'questions_drawn': len(drawn),
        'question_quota_by_category': quota, 'question_ids_drawn': drawn,
        'items_for_rating': len(included), 'excluded_empty_answers': len(excluded),
        'items_by_model_condition': {f'{m} / {c}': n for (m, c), n in sorted(Counter((k['model'], k['condition']) for k in key).items())},
        'items_by_category': dict(sorted(Counter(k['category'] for k in key).items())),
        'blinding': 'Rater files and evidence omit model, condition, question ID and automatic scores; '
                    'items are shuffled; sources show only source_id, content, filename and page. '
                    'Answer style and citation prefixes ([G] governance sources never occur under B2) can still hint at the pipeline.',
        'rater_files_sha256': rater_files,
        'rater_files_identical': len(set(rater_files.values())) == 1,
        'evidence_sha256': {'ITEM_EVIDENCE.jsonl': sha(HERE / 'ITEM_EVIDENCE.jsonl'), 'ITEM_EVIDENCE.md': sha(HERE / 'ITEM_EVIDENCE.md')},
        'coordinator_key_sha256': sha(HERE / 'coordinator_only' / 'SAMPLE_KEY.csv'),
        'inputs_sha256': {str(p.relative_to(ROOT)).replace('\\', '/'): sha(p) for p in [*RESPONSE_FILES, QUESTIONS, GOLD, AUTO, AUTO_B2_SQL, TEMPLATE, Path(__file__)]},
    }
    (HERE / 'SAMPLE_MANIFEST.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: manifest[k] for k in ('questions_drawn', 'items_for_rating', 'excluded_empty_answers', 'items_by_model_condition', 'items_by_category')}, indent=1))


if __name__ == '__main__':
    main()
