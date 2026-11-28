"""Tests for the results-pack helpers (no repository data needed).

    python -m unittest research_evaluation/paper_v2_results/test_build_pack.py -v
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_pack as bp  # noqa: E402


def report(**kw):
    base = {'status': 'unverified', 'on_chain_id': '9', 'comparisons': [], 'errors': [], 'event_scan': {'status': 'complete'}}
    base.update(kw)
    return base


class Causes(unittest.TestCase):
    def test_draft(self):
        self.assertEqual(bp.unverified_cause(report(on_chain_id=None)), 'draft: no on-chain identifier (never published)')

    def test_partial_scan_reports_budget_position_and_mode(self):
        r = report(event_scan={'status': 'partial', 'scanned_through': '5000000', 'target_block': '5600000', 'from_block': '1'},
                   comparisons=[{'field': 'governance_events.historical_coverage', 'status': 'unverified'}])
        self.assertEqual(bp.unverified_cause(r), 'event scan partial: page budget reached at block 5000000 of 5600000 (scan from 1, mode full)')

    def test_null_winner_tie_and_partial_scan_both_listed(self):
        r = report(event_scan={'status': 'partial', 'scanned_through': '10', 'target_block': '20', 'from_block': '1',
                               'scan_start_block': '5', 'scan_mode': 'incremental'},
                   comparisons=[{'field': 'tied', 'status': 'unverified'}, {'field': 'winning_option', 'status': 'unverified'}])
        cause = bp.unverified_cause(r)
        self.assertIn('scan from 5, mode incremental', cause)
        self.assertIn('winning_option/tied NULL in SQL', cause)

    def test_mismatch_names_fields_and_marks_proposal_32(self):
        r = report(status='mismatched', on_chain_id='32',
                   comparisons=[{'field': 'public.proposal_assignments.count', 'status': 'mismatched'}])
        self.assertIn('SQL/chain divergence in public.proposal_assignments.count (phantom assignment row 196', bp.unverified_cause(r))
        r['on_chain_id'] = '33'
        self.assertNotIn('row 196', bp.unverified_cause(r))

    def test_other_fields_and_errors(self):
        self.assertEqual(bp.unverified_cause(report(comparisons=[{'field': 'provider_freshness', 'status': 'unverified'}])),
                         'other unverified fields: provider_freshness')
        self.assertEqual(bp.unverified_cause(report(errors=['RPC down'])), 'errors: RPC down')
        self.assertEqual(bp.unverified_cause({'exception': 'Error: x'}), 'verifier exception: Error: x')


class RunNotes(unittest.TestCase):
    def test_modes(self):
        runs = ['r1', 'r2', 'r3']
        self.assertEqual(bp.run_note('r1', runs, {}), 'before D9 (no checkpoint hashes)')
        self.assertEqual(bp.run_note('r2', runs, {'scan_mode': 'full'}), 'after D9 (hashes + indexer confirmations)')
        self.assertIn('no anchors yet', bp.run_note('r2', runs, {'scan_mode': 'incremental', 'anchor_status_counts': {'none': 39}}))
        self.assertIn('12 proposals resumed', bp.run_note('r3', runs, {'scan_mode': 'incremental', 'anchor_status_counts': {'used': 12}}))
        self.assertEqual(bp.scan_mode({}), 'full (pre-D28 runner)')

    def test_after_data_correction(self):
        runs = ['r1', 'r2', 'r3']
        corrected = '2026-11-28T13:00:00.000Z'
        self.assertEqual(bp.run_note('r2', runs, {'scan_mode': 'full', 'started_utc': '2026-11-28T12:00:00.000Z'}, corrected),
                         'after D9 (hashes + indexer confirmations)')
        self.assertEqual(bp.run_note('r2', runs, {'scan_mode': 'full', 'started_utc': '2026-11-28T13:05:00.000Z'}, corrected),
                         'after D9 (hashes + indexer confirmations) (after the G1 correction and G2 replay)')
        self.assertTrue(bp.run_note('r3', runs, {'scan_mode': 'incremental', 'started_utc': '2026-11-28T14:00:00Z',
                                                 'anchor_status_counts': {'used': 3}}, corrected).endswith('(after the G1 correction and G2 replay)'))
        self.assertNotIn('after the G1', bp.run_note('r2', runs, {'scan_mode': 'full', 'started_utc': '2026-11-28T14:00:00Z'}, None))

    def test_cause_text_no_longer_says_not_approved(self):
        r = report(status='mismatched', on_chain_id='32', comparisons=[{'field': 'public.proposal_assignments.count', 'status': 'mismatched'},
                                                                      {'field': 'tied', 'status': 'unverified'}])
        self.assertNotIn('not approved', bp.unverified_cause(r))



class WriterNumbers(unittest.TestCase):
    def test_every_numeric_cell_listed_with_table_and_column_and_headlines_looked_up(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        saved = bp.TABLES, bp.HERE
        try:
            bp.TABLES, bp.HERE = tmp / 'tables', tmp
            bp.write('proxy_vs_strict.csv', [{'model': 'qwen3:4b-instruct', 'condition': 'B4', 'n': '133', 'strict_n': '56', 'proxy_substring_n': '32',
                                              'proxy_number_bag_n': '28', 'proxy_cue_n': '4', 'note': 'text'}])
            bp.write_writer_numbers({'proxy_vs_strict.csv'})
            text = (tmp / 'WRITER_NUMBERS.md').read_text(encoding='utf8')
        finally:
            bp.TABLES, bp.HERE = saved
        self.assertIn('| 4B B4 strict reference matches (of 133) | 56 | `tables/proxy_vs_strict.csv` | model=qwen3:4b-instruct, condition=B4 | `strict_n` |', text)
        self.assertIn('| model=qwen3:4b-instruct, condition=B4 | `proxy_number_bag_n` | 28 |', text)
        self.assertNotIn('`note`', text)                      # text cells are not numbers
        self.assertNotIn('B2_SQL', text)                      # headlines for tables not built are skipped


if __name__ == '__main__':
    unittest.main(verbosity=2)
