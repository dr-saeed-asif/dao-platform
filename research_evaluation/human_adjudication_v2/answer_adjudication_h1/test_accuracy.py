"""accuracy.py checks on dummy labels only; no real ratings are read, created or changed.

    python -m unittest test_accuracy -v
"""
import csv
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

import accuracy
import kappa
from test_kappa import dummy, load, save

LABELLED = ['whole_answer_correct', 'reference_correct', 'abstained', 'material_incorrect_claim', 'citations_support_answer', 'confidence']


class Wilson(unittest.TestCase):
    def test_known_values(self):
        lo, hi = accuracy.wilson(8, 10)
        self.assertAlmostEqual(lo, 0.4902, places=4)
        self.assertAlmostEqual(hi, 0.9433, places=4)
        lo, hi = accuracy.wilson(0, 97)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.0381, places=4)
        self.assertIsNone(accuracy.wilson(0, 0))


class Fixture(unittest.TestCase):
    """A 6-item blank file, 2 cells of 3 items, plus excluded empty answers."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        fields, rows = load(kappa.BLANK)
        self.fields, self.rows = fields, rows[:6]
        self.ids = [r['item_id'] for r in self.rows]
        self.blank = self.tmp / 'blank.csv'
        save(self.blank, fields, self.rows)
        self.key = self.tmp / 'key.csv'
        with self.key.open('w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['item_id', 'question_id', 'model', 'condition'])
            for n, i in enumerate(self.ids):
                w.writerow([i, f'Q{n % 3}', 'm', 'A' if n < 3 else 'B'])
        self.excluded = self.tmp / 'excluded.csv'
        with self.excluded.open('w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['question_id', 'model', 'condition', 'status', 'error'])
            w.writerow(['Q9', 'm', 'B', 'failed', 'ReadTimeout'])
            w.writerow(['Q8', 'm', 'C', 'failed', 'ReadTimeout'])

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def rater(self, name, rid, whole, ref):
        rows = []
        for r, w_, f_ in zip(self.rows, whole, ref):
            r = dict(r)
            labelled = bool(w_ or f_)
            r.update(rater_id=rid if labelled else '', reviewed_utc='2026-11-27T09:00:00+00:00' if labelled else '',
                     independent_review_attestation='yes' if labelled else '', notes='DUMMY')
            for fl in LABELLED:
                r[fl] = ''
            r['whole_answer_correct'], r['reference_correct'] = w_, f_
            rows.append(r)
        path = self.tmp / f'{name}.csv'
        save(path, self.fields, rows)
        return path

    def resolutions(self, rows):
        path = self.tmp / 'res.csv'
        with path.open('w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(accuracy.RESOLUTION_COLUMNS)
            for item, field, label, *rest in rows:
                w.writerow([self.ids[item], field, label, rest[0] if rest else 'reviewer-3', '2026-12-01T10:00:00Z'])
        return path

    def run_(self, r1, r2, res, out='out'):
        return accuracy.run(r1, r2, res, self.key, self.excluded, self.tmp / out, self.blank)


class Accuracy(Fixture):
    def test_rated_and_planned_denominators(self):
        # whole_answer: A = yes, yes, no ; B = yes, uncertain, (both blank -> missing)
        r1 = self.rater('r1', 'rater-a', ['yes', 'yes', 'no', 'yes', 'uncertain', ''], ['yes', 'no', 'yes', 'yes', 'yes', ''])
        r2 = self.rater('r2', 'rater-b', ['yes', 'no', 'no', 'yes', 'uncertain', ''], ['yes', 'no', 'yes', 'no', 'yes', ''])
        res = self.resolutions([(1, 'whole_answer_correct', 'yes'), (3, 'reference_correct', 'no')])
        rep = self.run_(r1, r2, res)
        cells = {r['condition']: r for r in rep['by_model_condition']}
        a, b, c = cells['A'], cells['B'], cells['C']
        self.assertEqual((a['whole_answer_correct_rated']['correct'], a['whole_answer_correct_rated']['n']), (2, 3))
        self.assertEqual((a['whole_answer_correct_planned']['correct'], a['whole_answer_correct_planned']['n']), (2, 3))
        # B: yes, uncertain, missing; 1 excluded empty answer -> rated 1/2, planned 1/4
        self.assertEqual((b['whole_answer_correct_rated']['correct'], b['whole_answer_correct_rated']['n']), (1, 2))
        self.assertEqual((b['whole_answer_correct_planned']['correct'], b['whole_answer_correct_planned']['n']), (1, 4))
        self.assertEqual(b['whole_answer_labels'], {'yes': 1, 'uncertain': 1, 'missing': 1})
        # C has only an excluded answer: rated n/a, planned 0/1
        self.assertIsNone(c['whole_answer_correct_rated']['rate'])
        self.assertEqual((c['whole_answer_correct_planned']['correct'], c['whole_answer_correct_planned']['n']), (0, 1))
        # reference_correct: A yes,no,yes ; B no(resolved),yes,missing
        self.assertEqual((a['reference_correct_rated']['correct'], a['reference_correct_rated']['n']), (2, 3))
        self.assertEqual((b['reference_correct_rated']['correct'], b['reference_correct_rated']['n']), (1, 2))
        o = rep['overall']
        self.assertEqual((o['whole_answer_correct_planned']['correct'], o['whole_answer_correct_planned']['n']), (3, 8))
        self.assertEqual(rep['whole_answer_label_source'], {'agreed': 4, 'resolved': 1, 'missing': 1})
        lo, hi = o['whole_answer_correct_planned']['wilson_95']
        self.assertAlmostEqual(lo, accuracy.wilson(3, 8)[0])
        out = self.tmp / 'out'
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['ACCURACY.md', 'accuracy.json', 'final_labels.csv'])
        finals = list(csv.DictReader((out / 'final_labels.csv').open(encoding='utf-8')))
        self.assertEqual(finals[1]['whole_answer_correct_source'], 'resolved')

    def test_one_sided_label_needs_resolution(self):
        r1 = self.rater('r1', 'rater-a', ['yes'] * 6, ['yes'] * 6)
        r2 = self.rater('r2', 'rater-b', ['yes'] * 5 + [''], ['yes'] * 5 + [''])
        with self.assertRaisesRegex(kappa.InvalidSubmission, 'without a resolution'):
            self.run_(r1, r2, self.resolutions([]))
        rep = self.run_(r1, r2, self.resolutions([(5, 'whole_answer_correct', 'no'), (5, 'reference_correct', 'yes')]), 'out2')
        self.assertEqual(rep['overall']['whole_answer_correct_rated']['correct'], 5)

    def test_bad_resolutions_rejected_and_nothing_written(self):
        r1 = self.rater('r1', 'rater-a', ['yes', 'no'] * 3, ['yes'] * 6)
        r2 = self.rater('r2', 'rater-b', ['yes', 'yes'] * 3, ['yes'] * 6)
        needed = [(1, 'whole_answer_correct', 'no'), (3, 'whole_answer_correct', 'no'), (5, 'whole_answer_correct', 'no')]
        cases = {
            'both raters gave': needed + [(0, 'whole_answer_correct', 'no')],
            'not in': needed[:2] + [(5, 'whole_answer_correct', 'maybe')],
            'is one of the two raters': needed[:2] + [(5, 'whole_answer_correct', 'no', 'rater-a')],
            'duplicate': needed + [(5, 'whole_answer_correct', 'yes')],
            "field 'abstained'": needed + [(1, 'abstained', 'no')],
        }
        for msg, rows in cases.items():
            with self.subTest(msg):
                with self.assertRaisesRegex(kappa.InvalidSubmission, msg):
                    self.run_(r1, r2, self.resolutions(rows), 'bad')
                self.assertFalse((self.tmp / 'bad').exists())

    def test_refuses_non_empty_output(self):
        r1 = self.rater('r1', 'rater-a', ['yes'] * 6, ['yes'] * 6)
        r2 = self.rater('r2', 'rater-b', ['yes'] * 6, ['yes'] * 6)
        (self.tmp / 'used').mkdir()
        (self.tmp / 'used' / 'x').write_text('x')
        with self.assertRaisesRegex(kappa.InvalidSubmission, 'not empty'):
            self.run_(r1, r2, self.resolutions([]), 'used')

    def test_cli_exit_codes(self):
        r1 = self.rater('r1', 'rater-a', ['yes'] * 6, ['yes'] * 6)
        r2 = self.rater('r2', 'rater-b', ['no'] * 6, ['yes'] * 6)
        args = ['--rater-1', str(r1), '--rater-2', str(r2), '--key', str(self.key), '--excluded', str(self.excluded), '--blank', str(self.blank)]
        self.assertEqual(accuracy.main(args + ['--resolutions', str(self.resolutions([])), '--out', str(self.tmp / 'o1')]), 2)
        res = self.resolutions([(i, 'whole_answer_correct', 'yes') for i in range(6)])
        self.assertEqual(accuracy.main(args + ['--resolutions', str(res), '--out', str(self.tmp / 'o2')]), 0)
        self.assertEqual(json.loads((self.tmp / 'o2' / 'accuracy.json').read_text())['overall']['whole_answer_correct_rated']['rate'], 1.0)


class FullSizeDummy(unittest.TestCase):
    """The real 426-item blank file with random dummy labels and a synthetic 8-cell key."""

    def test_full_sample(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            r1, r2 = tmp / 'r1.csv', tmp / 'r2.csv'
            dummy(r1, 'dummy-1', 1)
            dummy(r2, 'dummy-2', 2, agree_with=r1, agreement=0.8)
            one, _ = kappa.validate(r1, {r['item_id']: r for r in load(kappa.BLANK)[1]})
            two, _ = kappa.validate(r2, {r['item_id']: r for r in load(kappa.BLANK)[1]})
            res = tmp / 'res.csv'
            rng = random.Random(3)
            with res.open('w', encoding='utf-8', newline='') as f:
                w = csv.writer(f)
                w.writerow(accuracy.RESOLUTION_COLUMNS)
                for i in sorted(one):
                    for fl in accuracy.FIELDS:
                        if one[i][fl] != two[i][fl]:
                            w.writerow([i, fl, rng.choice(['yes', 'no', 'uncertain']), 'dummy-3', '2026-12-01T00:00:00Z'])
            key, excl = tmp / 'key.csv', tmp / 'excl.csv'
            cells = [(m, c) for m in ('m0', 'm1') for c in ('A12', 'B2', 'B2_SQL', 'B4')]
            ids = sorted(one)
            with key.open('w', encoding='utf-8', newline='') as f:
                w = csv.writer(f)
                w.writerow(['item_id', 'question_id', 'model', 'condition'])
                for n, i in enumerate(ids):
                    w.writerow([i, f'Q{n}', *cells[n % 8]])
            with excl.open('w', encoding='utf-8', newline='') as f:
                w = csv.writer(f)
                w.writerow(['question_id', 'model', 'condition', 'status', 'error'])
                for n in range(22):
                    w.writerow([f'E{n}', *cells[5 if n < 12 else n % 8], 'failed', 'ReadTimeout'])
            rep = accuracy.run(r1, r2, res, key, excl, tmp / 'out')
            self.assertEqual(len(rep['by_model_condition']), 8)
            self.assertEqual(rep['overall']['planned_n'], 426 + 22)
            self.assertEqual(sum(r['planned_n'] for r in rep['by_model_condition']), 448)
            for r in rep['by_model_condition']:
                self.assertLessEqual(r['whole_answer_correct_planned']['correct'], r['whole_answer_correct_rated']['n'])
                self.assertLessEqual(r['whole_answer_correct_planned']['rate'], r['whole_answer_correct_rated']['rate'])
        finally:
            shutil.rmtree(tmp)


if __name__ == '__main__':
    unittest.main()
