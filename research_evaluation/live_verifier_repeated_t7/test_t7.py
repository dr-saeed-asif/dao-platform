"""Tests for the T7 scheduler and summary (no RPC, no database: a fake command stands in for the verifier).

    python -m unittest research_evaluation/live_verifier_repeated_t7/test_t7.py -v
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import summarize  # noqa: E402

# Fake verifier: writes a run folder with a 3-proposal verifier_results.csv into LIVE_VERIFIER_OUT_DIR.
FAKE = r"""
const fs=require('fs'),path=require('path');const out=path.join(process.env.LIVE_VERIFIER_OUT_DIR,'run_'+Date.now()+'_depth12');
fs.mkdirSync(out);fs.writeFileSync(path.join(out,'verifier_results.csv'),
'proposal_id,status,staleness_blocks,duration_ms\na,verified,12,1000\nb,unverified,14,3000\nc,verified,13,2000\n');
"""


def write_run(base, name, rows):
    run = base / 'runs' / name
    run.mkdir(parents=True)
    with (run / 'verifier_results.csv').open('w', newline='', encoding='utf8') as f:
        w = csv.DictWriter(f, fieldnames=['proposal_id', 'status', 'staleness_blocks', 'duration_ms'])
        w.writeheader()
        w.writerows(rows)


class Summary(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_counts_rates_staleness_and_durations(self):
        write_run(self.tmp, 'run_1', [{'proposal_id': 'a', 'status': 'verified', 'staleness_blocks': '12', 'duration_ms': '1000'},
                                      {'proposal_id': 'b', 'status': 'mismatched', 'staleness_blocks': '20', 'duration_ms': '4000'}])
        write_run(self.tmp, 'run_2', [{'proposal_id': 'a', 'status': 'unverified', 'staleness_blocks': '', 'duration_ms': '2000'},
                                      {'proposal_id': 'b', 'status': 'verified', 'staleness_blocks': '14', 'duration_ms': '3000'}])
        (self.tmp / 'state.json').write_text(json.dumps({'status': 'running', 'slots': [
            {'index': 0, 'status': 'ran', 'exit_code': 0}, {'index': 1, 'status': 'missed'}, {'index': 2, 'status': 'ran', 'exit_code': 1}]}))
        s = summarize.main(['--dir', str(self.tmp)])
        self.assertEqual(s['runs_completed'], 2)
        self.assertEqual((s['slots_missed'], s['slots_failed']), (1, 1))
        o = s['overall']
        self.assertEqual(o['outcomes'], {'mismatched': 1, 'unverified': 1, 'verified': 2})
        self.assertEqual(o['verified_rate'], 0.5)              # failures stay in the denominator
        self.assertEqual(o['median_staleness_blocks'], 14)     # blank staleness (draft) excluded
        self.assertEqual(o['median_duration_s'], 2.5)
        self.assertEqual(o['p95_duration_s'], 4.0)
        self.assertTrue((self.tmp / 'summary_runs.csv').exists())

    def test_out_writes_a_new_snapshot_folder_and_never_overwrites_it(self):
        write_run(self.tmp, 'run_1', [{'proposal_id': 'a', 'status': 'verified', 'staleness_blocks': '12', 'duration_ms': '1000'}])
        out = self.tmp / 'snap'
        s = summarize.main(['--dir', str(self.tmp), '--out', str(out)])
        self.assertEqual(s['runs_completed'], 1)
        self.assertTrue((out / 'summary.json').exists() and (out / 'summary_runs.csv').exists())
        self.assertFalse((self.tmp / 'summary.json').exists())
        with self.assertRaises(FileExistsError):
            summarize.main(['--dir', str(self.tmp), '--out', str(out)])

    def test_nearest_rank_p95(self):
        self.assertEqual(summarize.p95(list(range(1, 101))), 95)
        self.assertEqual(summarize.p95([7]), 7)
        self.assertIsNone(summarize.p95([]))


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_scheduler(self, *extra, timeout=60):
        cmd = ['node', str(HERE / 'scheduler.cjs'), '--state-dir', str(self.tmp),
               '--command-json', json.dumps(['node', '-e', FAKE]), *extra]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    def test_runs_each_slot_into_timestamped_folders_then_finishes(self):
        result = self.run_scheduler('--hours', str(3.5 / 3600), '--interval-s', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((self.tmp / 'state.json').read_text())
        self.assertEqual(state['status'], 'finished')
        ran = [x for x in state['slots'] if x['status'] == 'ran']
        self.assertEqual(len(ran), 4)                          # slots at 0, 1, 2, 3 s
        self.assertTrue(all(x['exit_code'] == 0 and x['run_dir'] for x in ran))
        self.assertEqual(len(list((self.tmp / 'runs').glob('run_*'))), 4)
        self.assertEqual(summarize.main(['--dir', str(self.tmp)])['overall']['proposals'], 12)

    def test_stop_file_ends_the_schedule(self):
        (self.tmp / 'STOP').write_text('stop')
        result = self.run_scheduler('--hours', '1', '--interval-s', '600')
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((self.tmp / 'state.json').read_text())
        self.assertEqual(state['status'], 'stopped')
        self.assertEqual(state['slots'], [])

    def test_refuses_a_second_scheduler_on_the_same_folder(self):
        (self.tmp / 'state.json').write_text(json.dumps({'status': 'running', 'pid': __import__('os').getpid(), 'slots': [],
                                                         'started_utc': '2026-01-01T00:00:00Z', 'end_utc': '2026-01-02T00:00:00Z'}))
        result = self.run_scheduler('--hours', '1', '--interval-s', '600')
        self.assertEqual(result.returncode, 2)
        self.assertIn('already running', result.stderr)

    def test_missed_slots_are_recorded_not_dropped(self):
        start = time.time() - 5
        (self.tmp / 'state.json').write_text(json.dumps({'status': 'stopped', 'slots': [],
            'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(start)),
            'end_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(start + 6.5))}))
        result = self.run_scheduler('--interval-s', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        slots = json.loads((self.tmp / 'state.json').read_text())['slots']
        self.assertGreaterEqual(sum(x['status'] == 'missed' for x in slots), 3)
        self.assertGreaterEqual(sum(x['status'] == 'ran' for x in slots), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)


class RunnerContract(unittest.TestCase):
    """The scheduler relies on two properties of run_live_verifier.cjs (checked statically: running it needs RPC + DB)."""

    def test_runner_writes_into_live_verifier_out_dir_and_hashes_itself_at_start(self):
        src = (HERE.parent / 'live_verifier_v1' / 'run_live_verifier.cjs').read_text(encoding='utf8')
        self.assertIn("path.join(process.env.LIVE_VERIFIER_OUT_DIR || __dirname, `run_", src)
        start = src.index('const runnerShaAtStart = sha(__filename);')
        self.assertLess(start, src.index('await verifier.verify('))
        self.assertIn('runner_sha256: runnerShaAtStart', src)

    def test_runner_defaults_to_the_full_scan_and_appends_d28_columns(self):
        src = (HERE.parent / 'live_verifier_v1' / 'run_live_verifier.cjs').read_text(encoding='utf8')
        self.assertIn("const scanMode = process.env.VERIFIER_SCAN_MODE || 'full';", src)
        fields = src[src.index('const FIELDS = ['):src.index('];', src.index('const FIELDS = ['))]
        self.assertLess(fields.index("'duration_ms'"), fields.index("'scan_mode'"))  # earlier positions unchanged
        for col in ('scan_start_block', 'anchor_status', 'anchor_written_block'):
            self.assertIn(f"'{col}'", fields)
