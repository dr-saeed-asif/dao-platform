"""T10 tests: corpus v2 runner on a placeholder fixture with a fake engine (no Ollama, DB or chain).

    python -m unittest research_evaluation/corpus_v2/tests/test_corpus_v2_runner.py -v
"""
import asyncio
import csv
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'runner'))
sys.path.insert(0, str(HERE.parent / 'questions'))
sys.path.insert(0, str(HERE))
import freeze_questions as fq  # noqa: E402
import run_corpus_v2 as runner  # noqa: E402
from test_corpus_pipeline import fixture_pdf  # noqa: E402


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'incoming').mkdir()
        self.q = self.tmp / 'questions'
        self.q.mkdir()
        pdf = fixture_pdf(2)
        (self.tmp / 'incoming' / 'doc.pdf').write_bytes(pdf)
        (self.tmp / 'FREEZE_corpus.json').write_text(json.dumps({'documents': [{'pdf': 'doc.pdf', 'pdf_sha256': hashlib.sha256(pdf).hexdigest()}]}))
        write_csv(self.q / 'QUESTIONS.csv', fq.QUESTION_FIELDS, [
            {'question_id': f'V2-00{i}', 'category': 'PDF', 'question': f'Placeholder question {i}?', 'dao_id': 'd', 'proposal_scope': 'p'} for i in (1, 2, 3)])
        write_csv(self.q / 'GOLD.csv', fq.GOLD_FIELDS, [
            {'question_id': f'V2-00{i}', 'expected_behavior': 'facts', 'reference_answer': f'EUR {i},000', 'source_pdf': 'doc.pdf', 'page': '1', 'evidence_quote': ''} for i in (1, 2, 3)])
        self.seen = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def engine(self, q, model, condition):
        self.seen.append(dict(q))
        n = int(q['question_id'][-1])
        if condition == 'B4' and n == 2:
            raise RuntimeError('workflow failed')
        if condition == 'B2' and n == 3:
            await asyncio.sleep(5)                                  # exceeds the test deadline
        return {'answer': f'The allocation is EUR {n},000 [D1].' if condition != 'B2_SQL' or n == 1 else 'Not established.', 'status': 'completed', 'sources': []}

    def run_it(self):
        return runner.run(self.engine, qdir=self.q, corpus_dir=self.tmp, out_root=self.tmp / 'evaluation', deadline=1)

    def test_refuses_without_a_question_freeze(self):
        with self.assertRaises(runner.FreezeError):
            self.run_it()
        self.assertEqual(self.seen, [])
        self.assertFalse((self.tmp / 'evaluation').exists())

    def test_refuses_when_a_frozen_file_changed(self):
        fq.freeze(self.q, self.tmp)
        with (self.q / 'GOLD.csv').open('a', encoding='utf-8') as f:
            f.write('\n')
        with self.assertRaises(runner.FreezeError) as ctx:
            self.run_it()
        self.assertIn('GOLD.csv', str(ctx.exception))
        self.assertEqual(self.seen, [])

    def test_runs_all_cells_keeps_failures_and_scores_without_showing_gold(self):
        fq.freeze(self.q, self.tmp)
        out, groups = self.run_it()
        self.assertTrue(out.is_relative_to(self.tmp / 'evaluation'))   # separate evaluation folder
        self.assertEqual(len(self.seen), 3 * 2 * 3)                    # questions x models x conditions
        self.assertTrue(all(set(q) == set(fq.QUESTION_FIELDS) for q in self.seen))   # gold never passed
        by = {(g['model'], g['condition']): g for g in groups}
        self.assertEqual(len(by), 6)
        for model in runner.MODELS:
            self.assertEqual(by[(model, 'B2')]['n'], 3)
            self.assertEqual(by[(model, 'B2')]['timeouts_n'], 1)       # timed-out case kept
            self.assertEqual(by[(model, 'B2')]['strict_n'], 2)
            self.assertEqual(by[(model, 'B4')]['failed_n'], 1)         # failed case kept
            self.assertEqual(by[(model, 'B4')]['strict_n'], 2)
            self.assertEqual(by[(model, 'B2_SQL')]['strict_n'], 1)
        raw = (out / 'raw' / 'responses.jsonl').read_text().splitlines()
        self.assertEqual(len(raw), 18)
        summary = json.loads((out / 'summary.json').read_text())
        self.assertEqual(summary['deadline_seconds'], 1)
        self.assertIn('corpus_v2', summary['evaluation'])

    def test_resume_does_not_rerun_completed_attempts(self):
        fq.freeze(self.q, self.tmp)
        raw = self.tmp / 'raw.jsonl'
        asyncio.run(runner.generate_all(runner.read_questions(self.q), self.engine, raw, deadline=1))
        first = len(self.seen)
        asyncio.run(runner.generate_all(runner.read_questions(self.q), self.engine, raw, deadline=1))
        self.assertEqual(len(self.seen), first)
        self.assertEqual(len(raw.read_text().splitlines()), 18)


if __name__ == '__main__':
    unittest.main(verbosity=2)
