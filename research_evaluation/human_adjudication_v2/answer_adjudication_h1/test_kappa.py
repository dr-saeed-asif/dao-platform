"""Kappa script checks on dummy labels only; no real ratings are used or produced.

    python -m unittest test_kappa -v
"""
import csv
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

import kappa

HERE = Path(__file__).resolve().parent
BLANK = kappa.BLANK


def load(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def save(path, fields, rows):
    with Path(path).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def dummy(path, rater, seed, agree_with=None, agreement=0.8):
    """Fill the blank file with random dummy labels; optionally copy another file's labels with given probability."""
    fields, rows = load(BLANK)
    other = {r['item_id']: r for r in load(agree_with)[1]} if agree_with else {}
    rng = random.Random(seed)
    for r in rows:
        r.update(rater_id=rater, reviewed_utc='2026-11-27T09:00:00+00:00', independent_review_attestation='yes', notes='DUMMY')
        for field, allowed in kappa.LABELS.items():
            if other and rng.random() < agreement:
                r[field] = other[r['item_id']][field]
            else:
                r[field] = rng.choice(sorted(allowed))
    save(path, fields, rows)
    return rows


class CohenKappa(unittest.TestCase):
    def test_textbook_two_by_two(self):
        # 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no: p_o=0.70, p_e=0.50, kappa=0.40
        pairs = [('yes', 'yes')] * 20 + [('yes', 'no')] * 5 + [('no', 'yes')] * 10 + [('no', 'no')] * 15
        k, p_o, p_e = kappa.cohen_kappa(pairs)
        self.assertAlmostEqual(p_o, 0.70)
        self.assertAlmostEqual(p_e, 0.50)
        self.assertAlmostEqual(k, 0.40)

    def test_three_categories(self):
        # Matrix rows r1, cols r2 over a/b/c: [[10,2,0],[1,8,1],[0,3,5]], n=30
        cells = {('a', 'a'): 10, ('a', 'b'): 2, ('b', 'a'): 1, ('b', 'b'): 8, ('b', 'c'): 1, ('c', 'b'): 3, ('c', 'c'): 5}
        pairs = [p for p, n in cells.items() for _ in range(n)]
        p_e = (12 * 11 + 10 * 13 + 8 * 6) / 900
        k, p_o, got_pe = kappa.cohen_kappa(pairs)
        self.assertAlmostEqual(p_o, 23 / 30)
        self.assertAlmostEqual(got_pe, p_e)
        self.assertAlmostEqual(k, (23 / 30 - p_e) / (1 - p_e))

    def test_perfect_and_chance_and_undefined(self):
        self.assertEqual(kappa.cohen_kappa([('yes', 'yes'), ('no', 'no')])[0], 1.0)
        self.assertAlmostEqual(kappa.cohen_kappa([('yes', 'yes'), ('yes', 'no'), ('no', 'yes'), ('no', 'no')])[0], 0.0)
        self.assertIsNone(kappa.cohen_kappa([('yes', 'yes')] * 5)[0])
        self.assertEqual(kappa.cohen_kappa([]), (None, None, None))


class Submissions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_blank_files_are_identical_and_unlabelled(self):
        f1, rows_1 = load(HERE / 'rater_1' / 'ANSWER_RATINGS_H1_rater_1.csv')
        f2, rows_2 = load(HERE / 'rater_2' / 'ANSWER_RATINGS_H1_rater_2.csv')
        self.assertEqual((f1, rows_1), (f2, rows_2))
        self.assertGreaterEqual(len(rows_1), 300)
        self.assertTrue(all(not r[c] for r in rows_1 for c in kappa.LABELS))
        hidden = {'model', 'condition', 'question_id', 'strict_match', 'reference_match_proxy'}
        self.assertFalse(hidden & set(f1))

    def test_blank_pair_gives_no_agreement(self):
        report = kappa.run(BLANK, HERE / 'rater_2' / 'ANSWER_RATINGS_H1_rater_2.csv', self.tmp / 'out')
        self.assertTrue(all(f['paired_n'] == 0 and f['kappa'] is None for f in report['fields']))

    def test_dummy_labels_end_to_end(self):
        r1 = dummy(self.tmp / 'r1.csv', 'dummy-rater-1', 1)
        r2 = dummy(self.tmp / 'r2.csv', 'dummy-rater-2', 2, agree_with=self.tmp / 'r1.csv')
        r2[0]['whole_answer_correct'] = ''                       # one missing label stays missing
        save(self.tmp / 'r2.csv', load(self.tmp / 'r2.csv')[0], r2)
        report = kappa.run(self.tmp / 'r1.csv', self.tmp / 'r2.csv', self.tmp / 'out', key=HERE / 'coordinator_only' / 'SAMPLE_KEY.csv')
        primary = next(f for f in report['fields'] if f['field'] == 'whole_answer_correct')
        a = {r['item_id']: r for r in r1}
        pairs = [(a[r['item_id']]['whole_answer_correct'], r['whole_answer_correct']) for r in r2 if r['whole_answer_correct']]
        self.assertEqual(primary['paired_n'], len(r1) - 1)
        self.assertEqual(primary['missing_rater_2'], 1)
        self.assertAlmostEqual(primary['kappa'], kappa.cohen_kappa(pairs)[0])
        self.assertGreater(primary['kappa'], 0.5)
        low, high = primary['kappa_bootstrap_95']
        self.assertLessEqual(low, primary['kappa'])
        self.assertGreaterEqual(high, primary['kappa'])
        self.assertEqual(sum(sum(row.values()) for row in primary['confusion_rater_1_rows_rater_2_columns'].values()), len(pairs))
        self.assertEqual(sum(g['paired_n'] for g in report['primary_by_model_condition']), len(pairs))
        with (HERE / 'coordinator_only' / 'SAMPLE_KEY.csv').open(encoding='utf-8-sig', newline='') as f:
            cells = {(r['model'], r['condition']) for r in csv.DictReader(f)}
        self.assertEqual(len(report['primary_by_model_condition']), len(cells))
        for name in ('agreement.json', 'AGREEMENT.md', 'disagreements.csv'):
            self.assertTrue((self.tmp / 'out' / name).exists())

    def test_rejections(self):
        dummy(self.tmp / 'r1.csv', 'dummy-rater-1', 1)
        fields, rows = load(self.tmp / 'r1.csv')
        cases = {
            'altered answer': lambda rs: rs[3].update(answer=rs[3]['answer'] + ' edited'),
            'invalid label': lambda rs: rs[0].update(whole_answer_correct='maybe'),
            'duplicate id': lambda rs: rs.append(dict(rs[0])),
            'missing id': lambda rs: rs.pop(),
            'naive time': lambda rs: rs[0].update(reviewed_utc='2026-11-27 09:00'),
            'no attestation': lambda rs: rs[0].update(independent_review_attestation='no'),
            'two raters in one file': lambda rs: rs[1].update(rater_id='someone-else'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                bad = [dict(r) for r in rows]
                change(bad)
                save(self.tmp / 'bad.csv', fields, bad)
                with self.assertRaises(kappa.InvalidSubmission):
                    kappa.run(self.tmp / 'bad.csv', self.tmp / 'r1.csv', self.tmp / f'out-{len(name)}')

    def test_same_rater_twice_rejected(self):
        dummy(self.tmp / 'r1.csv', 'dummy-rater-1', 1)
        with self.assertRaises(kappa.InvalidSubmission):
            kappa.run(self.tmp / 'r1.csv', self.tmp / 'r1.csv', self.tmp / 'out')

    def test_spreadsheet_line_endings_accepted(self):
        dummy(self.tmp / 'r1.csv', 'dummy-rater-1', 1)
        dummy(self.tmp / 'r2.csv', 'dummy-rater-2', 2)
        fields, rows = load(self.tmp / 'r2.csv')
        for r in rows:
            r['answer'] = r['answer'].replace('\n', '\r\n') + '  '
        save(self.tmp / 'r2.csv', fields, rows)
        self.assertEqual(kappa.main(['--rater-1', str(self.tmp / 'r1.csv'), '--rater-2', str(self.tmp / 'r2.csv'), '--out', str(self.tmp / 'out')]), 0)

    def test_cli_refuses_nonempty_output(self):
        dummy(self.tmp / 'r1.csv', 'dummy-rater-1', 1)
        dummy(self.tmp / 'r2.csv', 'dummy-rater-2', 2)
        (self.tmp / 'out').mkdir()
        (self.tmp / 'out' / 'keep.txt').write_text('x')
        self.assertEqual(kappa.main(['--rater-1', str(self.tmp / 'r1.csv'), '--rater-2', str(self.tmp / 'r2.csv'), '--out', str(self.tmp / 'out')]), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
