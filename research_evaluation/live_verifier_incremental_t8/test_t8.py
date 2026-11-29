"""Tests for the T8 incremental scheduler, anchor ages and summary (no RPC, no database).

    python -m unittest research_evaluation/live_verifier_incremental_t8/test_t8.py -v
"""
import csv
import datetime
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

FAKE = str(HERE / 'fake_runner_for_tests.cjs')


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.t7 = self.tmp / 't7_state.json'
        self.t7.write_text(json.dumps({'started_utc': iso(datetime.datetime.now(datetime.timezone.utc)), 'slots': []}))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_scheduler(self, *extra, timeout=90):
        cmd = ['node', str(HERE / 'scheduler.cjs'), '--state-dir', str(self.tmp / 't8'), '--t7-state', str(self.t7),
               '--command-json', json.dumps(['node', FAKE]), '--settle-s', '0', *extra]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    def state(self):
        return json.loads((self.tmp / 't8' / 'state.json').read_text())

    def test_runs_incremental_slots_into_own_folders_with_anchor_ages(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        r = self.run_scheduler('--first-utc', iso(now), '--end-utc', iso(now + datetime.timedelta(seconds=2.5)), '--interval-s', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        s = self.state()
        self.assertEqual(s['status'], 'finished')
        self.assertEqual(s['scan_mode'], 'incremental')
        ran = [x for x in s['slots'] if x['status'] == 'ran']
        self.assertGreaterEqual(len(ran), 2)
        for slot in ran:
            run = self.tmp / 't8' / 'runs' / slot['run_dir']
            self.assertEqual(json.loads((run / 'env_seen.json').read_text()), {'mode': 'incremental', 'anchors': True})
            ages = list(csv.DictReader((run / 'anchor_ages.csv').open(encoding='utf8')))
            self.assertEqual(len(ages), 1)                     # the draft has no on-chain id
            self.assertEqual(ages[0]['anchor_status'], 'used')
            self.assertEqual(ages[0]['age_blocks'], '30')
            self.assertEqual(ages[0]['anchor_file_sha256_matches'], 'true')
            self.assertAlmostEqual(float(ages[0]['age_s']), 3600, delta=30)
            self.assertEqual(slot['anchors']['used_n'], 1)
            self.assertFalse(slot['t7_overlap'])
        self.assertTrue((self.tmp / 't8' / 'anchors').is_dir())

    def test_first_slot_is_offset_from_t7(self):
        start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5, minutes=10)
        self.t7.write_text(json.dumps({'started_utc': iso(start), 'slots': []}))
        (self.tmp / 't8').mkdir()
        (self.tmp / 't8' / 'STOP').write_text('')
        r = self.run_scheduler('--end-utc', iso(start + datetime.timedelta(days=1)))
        self.assertEqual(r.returncode, 0, r.stderr)
        due = datetime.datetime.fromisoformat(self.state()['first_due_utc'].replace('Z', '+00:00'))
        delta = (due - start).total_seconds()
        self.assertAlmostEqual(delta % 3600, 1800, delta=0.01)  # T7 start + 30 min + k hours
        self.assertGreater(due, datetime.datetime.now(datetime.timezone.utc))
        self.assertEqual(self.state()['status'], 'stopped')

    def test_waits_while_a_t7_run_is_in_progress(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        # T7's real format: a running slot is saved as 'ran' with scheduled_utc only (started/finished come at the end).
        self.t7.write_text(json.dumps({'started_utc': iso(now), 'slots': [{'index': 0, 'status': 'ran', 'scheduled_utc': iso(now)}]}))
        r = self.run_scheduler('--first-utc', iso(now), '--end-utc', iso(now + datetime.timedelta(seconds=0.5)), '--interval-s', '1',
                               '--t7-wait-max-s', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        slot = self.state()['slots'][0]
        self.assertGreaterEqual(slot['waited_for_t7_s'], 2)
        self.assertTrue(slot['t7_overlap'])                     # the fake T7 run never finished

    def test_refuses_a_second_scheduler_and_records_missed_slots(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        (self.tmp / 't8').mkdir()
        alive = subprocess.Popen(['node', '-e', 'setTimeout(()=>{},20000)'])
        try:
            (self.tmp / 't8' / 'state.json').write_text(json.dumps({'status': 'running', 'pid': alive.pid, 'slots': []}))
            r = self.run_scheduler('--end-utc', iso(now + datetime.timedelta(hours=1)))
            self.assertEqual(r.returncode, 2)
        finally:
            alive.kill()
        old = now - datetime.timedelta(seconds=10)
        (self.tmp / 't8' / 'state.json').write_text(json.dumps({'status': 'running', 'pid': alive.pid, 'first_due_utc': iso(old),
                                                                'end_utc': iso(now + datetime.timedelta(seconds=1)), 'slots': [],
                                                                'scan_mode': 'incremental'}))
        time.sleep(0.5)
        r = self.run_scheduler('--interval-s', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        statuses = [x['status'] for x in self.state()['slots']]
        self.assertGreaterEqual(statuses.count('missed'), 8)

    def test_a_slot_reached_too_late_is_missed_not_run(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        r = self.run_scheduler('--first-utc', iso(now - datetime.timedelta(seconds=5)), '--end-utc', iso(now + datetime.timedelta(seconds=2)),
                               '--interval-s', '30', '--late-max-s', '2')
        self.assertEqual(r.returncode, 0, r.stderr)
        slot = self.state()['slots'][0]
        self.assertEqual(slot['status'], 'missed')
        self.assertEqual(slot['reason'], 'reached too late (host asleep)')
        self.assertGreaterEqual(slot['late_by_s'], 4)
        self.assertFalse((self.tmp / 't8' / 'runs').exists() and any((self.tmp / 't8' / 'runs').iterdir()))


class Summary(unittest.TestCase):
    def test_counts_rates_and_anchor_age_distribution(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for i, (ages, statuses) in enumerate([(['3600.0', '3700.0'], ['verified', 'verified']), (['', ''], ['verified', 'unverified'])]):
                run = tmp / 'runs' / f'run_2026112{i}T000000Z_depth12'
                run.mkdir(parents=True)
                (run / 'verifier_results.csv').write_text(
                    'proposal_id,status,staleness_blocks,duration_ms\n' + ''.join(f'p{j},{s},{12 + j},{1000 * (j + 1)}\n' for j, s in enumerate(statuses)))
                rows = [{'on_chain_id': str(j), 'anchor_status': 'used' if a else ('rejected' if j else 'none'), 'anchor_reason': '' if a else 'block hash not canonical',
                         'age_s': a, 'age_blocks': '300' if a else ''} for j, a in enumerate(ages)]
                with (run / 'anchor_ages.csv').open('w', newline='', encoding='utf8') as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
            (tmp / 'state.json').write_text(json.dumps({'scan_mode': 'incremental', 'slots': [
                {'status': 'ran', 'exit_code': 0, 't7_overlap': False}, {'status': 'ran', 'exit_code': 1, 't7_overlap': True}, {'status': 'missed'}]}))
            s = summarize.main(['--dir', str(tmp), '--out', str(tmp / 'snap'), '--t7-state', str(tmp / 'no_t7.json')])
            o = s['overall']
            self.assertEqual(o['outcomes'], {'unverified': 1, 'verified': 3})
            self.assertEqual(o['verified_rate'], 0.75)
            self.assertEqual(o['anchor_status_counts'], {'none': 1, 'rejected': 1, 'used': 2})
            self.assertEqual(o['anchor_age_s'], {'n': 2, 'min': 3600.0, 'median': 3650.0, 'p95': 3700.0, 'max': 3700.0})
            self.assertEqual(o['anchors_rejected'], [{'on_chain_id': '1', 'reason': 'block hash not canonical'}])
            self.assertEqual((s['slots_missed'], s['slots_failed'], s['slots_overlapping_t7_recorded_at_run_time']), (1, 1, 1))
            self.assertIsNone(s['slots_overlapping_t7'])                      # no T7 state given
            self.assertTrue((tmp / 'snap' / 'summary_runs.csv').exists())
            with self.assertRaises(FileExistsError):
                summarize.main(['--dir', str(tmp), '--out', str(tmp / 'snap'), '--t7-state', str(tmp / 'no_t7.json')])
        finally:
            shutil.rmtree(tmp)


class RunnerContract(unittest.TestCase):
    def test_runner_honours_out_dir_and_scan_mode_variables(self):
        text = (HERE.parent / 'live_verifier_v1' / 'run_live_verifier.cjs').read_text(encoding='utf8')
        for needle in ('LIVE_VERIFIER_OUT_DIR', 'VERIFIER_SCAN_MODE', 'VERIFIER_SCAN_ANCHOR_DIR'):
            self.assertIn(needle, text)


if __name__ == '__main__':
    unittest.main()


class Overlap(unittest.TestCase):
    def test_overlap_recomputed_from_t7_state_including_t7s_late_start_format(self):
        t7 = {'slots': [
            {'index': 0, 'status': 'ran', 'scheduled_utc': '2026-11-29T05:00:59.801Z', 'started_utc': '2026-11-29T06:00:29.000Z', 'finished_utc': '2026-11-29T06:12:00.000Z'},
            {'index': 1, 'status': 'missed', 'scheduled_utc': '2026-11-29T07:00:59.801Z'},
            {'index': 2, 'status': 'ran', 'scheduled_utc': iso(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5))}]}  # still running
        ov = lambda a, b: summarize.t7_overlaps({'started_utc': a, 'finished_utc': b}, t7)
        self.assertTrue(ov('2026-11-29T06:02:09.538Z', '2026-11-29T06:02:46.537Z'))
        self.assertFalse(ov('2026-11-29T06:30:59.000Z', '2026-11-29T06:32:00.000Z'))
        self.assertFalse(ov('2026-11-29T07:00:00.000Z', '2026-11-29T07:59:00.000Z'))      # a missed T7 slot is not a run
        n = datetime.datetime.now(datetime.timezone.utc)
        self.assertTrue(ov(iso(n - datetime.timedelta(minutes=2)), iso(n - datetime.timedelta(minutes=1))))  # in-progress T7 run, from its schedule
        self.assertIsNone(summarize.t7_overlaps({'started_utc': None}, t7))
