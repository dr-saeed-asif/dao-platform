"""T9: validate and freeze the corpus v2 question set and its gold (reference) answers.

Two human-written files, kept separate because generation must never see the gold:
  QUESTIONS.csv  question_id, category, question, dao_id, proposal_scope      (what models see)
  GOLD.csv       question_id, expected_behavior, reference_answer, source_pdf, page, evidence_quote
Templates: templates/QUESTIONS_TEMPLATE.csv and templates/GOLD_TEMPLATE.csv.

Checks before freezing:
  * identical, unique question IDs in both files; no blank required fields;
  * category from CATEGORIES; expected_behavior from BEHAVIOURS;
  * every gold row cites a PDF of the frozen corpus (../FREEZE_corpus.json) and a page within it
    (page count read from the PDF in ../incoming).
Writes FREEZE_questions.json with the SHA-256 of both files; never overwrites an existing freeze.
The corpus v2 runner refuses to run unless these hashes match the files.

    python freeze_questions.py [--dir questions] [--corpus-dir ..]
"""
import argparse
import csv
import datetime
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pipeline import pdf_pages  # noqa: E402

QUESTION_FIELDS = ['question_id', 'category', 'question', 'dao_id', 'proposal_scope']
GOLD_FIELDS = ['question_id', 'expected_behavior', 'reference_answer', 'source_pdf', 'page', 'evidence_quote']
CATEGORIES = {'DB', 'PDF', 'CX', 'MS', 'UN'}                 # same categories as the 133-question set
BEHAVIOURS = {'facts', 'bounded_abstention_or_reject_false_premise'}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path, fields):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != fields:
            raise SystemExit(f'{path.name}: columns must be exactly {fields}')
        return list(reader)


def validate(qdir: Path, corpus_dir: Path):
    questions, gold = read(qdir / 'QUESTIONS.csv', QUESTION_FIELDS), read(qdir / 'GOLD.csv', GOLD_FIELDS)
    problems = []
    qids, gids = [q['question_id'] for q in questions], [g['question_id'] for g in gold]
    for label, ids in (('QUESTIONS', qids), ('GOLD', gids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            problems.append(f'{label}: duplicate IDs {dupes}')
    if set(qids) != set(gids):
        problems.append(f'IDs differ: only in QUESTIONS {sorted(set(qids) - set(gids))}, only in GOLD {sorted(set(gids) - set(qids))}')
    if not questions:
        problems.append('no questions')
    for q in questions:
        blank = [k for k in ('question_id', 'category', 'question') if not (q[k] or '').strip()]
        if blank:
            problems.append(f"{q['question_id'] or '?'}: blank {blank}")
        if q['category'] not in CATEGORIES:
            problems.append(f"{q['question_id']}: category must be one of {sorted(CATEGORIES)}")
    freeze_file = corpus_dir / 'FREEZE_corpus.json'
    corpus = {d['pdf']: d for d in json.loads(freeze_file.read_text(encoding='utf-8'))['documents']} if freeze_file.exists() else None
    if corpus is None:
        problems.append('corpus is not frozen (FREEZE_corpus.json missing): gold cannot cite frozen PDFs')
    for g in gold:
        qid = g['question_id']
        if g['expected_behavior'] not in BEHAVIOURS:
            problems.append(f'{qid}: expected_behavior must be one of {sorted(BEHAVIOURS)}')
        if not (g['reference_answer'] or '').strip():
            problems.append(f'{qid}: blank reference_answer')
        if g['expected_behavior'] == 'facts' and corpus is not None:
            doc = corpus.get(g['source_pdf'])
            if not doc:
                problems.append(f"{qid}: source_pdf {g['source_pdf']!r} is not in the frozen corpus")
                continue
            pdf = corpus_dir / 'incoming' / g['source_pdf']
            if not pdf.exists() or sha256(pdf) != doc['pdf_sha256']:
                problems.append(f"{qid}: {g['source_pdf']} missing or changed since the corpus freeze")
                continue
            if not g['page'].isdigit() or not 1 <= int(g['page']) <= pdf_pages(pdf.read_bytes()):
                problems.append(f"{qid}: page {g['page']!r} is outside {g['source_pdf']}")
    return questions, gold, problems


def freeze(qdir: Path, corpus_dir: Path):
    target = qdir / 'FREEZE_questions.json'
    if target.exists():
        raise SystemExit(f'{target} already exists; a freeze is never overwritten')
    questions, gold, problems = validate(qdir, corpus_dir)
    if problems:
        raise SystemExit('refusing to freeze:\n  ' + '\n  '.join(problems))
    body = {'frozen_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'questions_n': len(questions),
            'questions_sha256': sha256(qdir / 'QUESTIONS.csv'), 'gold_sha256': sha256(qdir / 'GOLD.csv'),
            'corpus_freeze_sha256': sha256(corpus_dir / 'FREEZE_corpus.json')}
    target.write_text(json.dumps(body, indent=2) + '\n', encoding='utf-8')
    return body


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--dir', default=str(HERE))
    p.add_argument('--corpus-dir', default=str(HERE.parent))
    a = p.parse_args(argv)
    print(json.dumps(freeze(Path(a.dir), Path(a.corpus_dir)), indent=2))


if __name__ == '__main__':
    main()
