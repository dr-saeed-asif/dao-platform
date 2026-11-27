"""T9 tests: question/gold validation and freeze, on placeholder fixtures in a temporary folder.

    python -m unittest research_evaluation/corpus_v2/tests/test_freeze_questions.py -v
"""
import csv
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / 'questions'))
sys.path.insert(0, str(HERE))
import freeze_questions as fq  # noqa: E402
from test_corpus_pipeline import fixture_pdf  # noqa: E402


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


class FreezeQuestions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'incoming').mkdir()
        self.q = self.tmp / 'questions'
        self.q.mkdir()
        pdf = fixture_pdf(3)
        (self.tmp / 'incoming' / 'doc.pdf').write_bytes(pdf)
        (self.tmp / 'FREEZE_corpus.json').write_text(json.dumps({'documents': [{'pdf': 'doc.pdf', 'pdf_sha256': hashlib.sha256(pdf).hexdigest()}]}))
        self.questions = [{'question_id': 'V2-001', 'category': 'PDF', 'question': 'Placeholder question one?', 'dao_id': 'd', 'proposal_scope': 'p'},
                          {'question_id': 'V2-002', 'category': 'UN', 'question': 'Placeholder question two?', 'dao_id': 'd', 'proposal_scope': 'p'}]
        self.gold = [{'question_id': 'V2-001', 'expected_behavior': 'facts', 'reference_answer': 'placeholder', 'source_pdf': 'doc.pdf', 'page': '2', 'evidence_quote': 'fixture page 2'},
                     {'question_id': 'V2-002', 'expected_behavior': 'bounded_abstention_or_reject_false_premise', 'reference_answer': 'not established', 'source_pdf': '', 'page': '', 'evidence_quote': ''}]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self):
        write_csv(self.q / 'QUESTIONS.csv', fq.QUESTION_FIELDS, self.questions)
        write_csv(self.q / 'GOLD.csv', fq.GOLD_FIELDS, self.gold)

    def test_templates_have_the_frozen_columns(self):
        tpl = HERE.parent / 'questions' / 'templates'
        self.assertEqual((tpl / 'QUESTIONS_TEMPLATE.csv').read_text().strip().split(','), fq.QUESTION_FIELDS)
        self.assertEqual((tpl / 'GOLD_TEMPLATE.csv').read_text().strip().split(','), fq.GOLD_FIELDS)

    def test_valid_set_freezes_with_both_hashes_and_is_never_overwritten(self):
        self.write()
        body = fq.freeze(self.q, self.tmp)
        self.assertEqual(body['questions_n'], 2)
        self.assertEqual(body['questions_sha256'], hashlib.sha256((self.q / 'QUESTIONS.csv').read_bytes()).hexdigest())
        self.assertEqual(body['gold_sha256'], hashlib.sha256((self.q / 'GOLD.csv').read_bytes()).hexdigest())
        with self.assertRaises(SystemExit):
            fq.freeze(self.q, self.tmp)

    def test_problems_block_the_freeze(self):
        cases = {
            'page outside PDF': lambda: self.gold[0].update(page='4'),
            'pdf not in corpus': lambda: self.gold[0].update(source_pdf='other.pdf'),
            'id mismatch': lambda: self.gold[1].update(question_id='V2-999'),
            'duplicate id': lambda: self.questions.append(dict(self.questions[0])),
            'bad category': lambda: self.questions[0].update(category='XX'),
            'blank reference': lambda: self.gold[0].update(reference_answer=' '),
            'bad behaviour': lambda: self.gold[0].update(expected_behavior='abstain'),
        }
        original_q, original_g = [dict(x) for x in self.questions], [dict(x) for x in self.gold]
        for name, change in cases.items():
            with self.subTest(name):
                self.questions, self.gold = [dict(x) for x in original_q], [dict(x) for x in original_g]
                change()
                self.write()
                self.assertTrue(fq.validate(self.q, self.tmp)[2], name)
                with self.assertRaises(SystemExit):
                    fq.freeze(self.q, self.tmp)
                self.assertFalse((self.q / 'FREEZE_questions.json').exists())

    def test_changed_pdf_after_corpus_freeze_is_rejected(self):
        self.write()
        (self.tmp / 'incoming' / 'doc.pdf').write_bytes(fixture_pdf(5))
        self.assertTrue(any('changed' in p for p in fq.validate(self.q, self.tmp)[2]))

    def test_unfrozen_corpus_is_rejected(self):
        self.write()
        (self.tmp / 'FREEZE_corpus.json').unlink()
        self.assertTrue(any('not frozen' in p for p in fq.validate(self.q, self.tmp)[2]))


if __name__ == '__main__':
    unittest.main(verbosity=2)
