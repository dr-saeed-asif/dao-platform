"""D16: results pack for the writer. Rebuilds every new paper-v2 table as CSV from its source files.

    python research_evaluation/paper_v2_results/build_pack.py

Every CSV row is derived from a file in this repository (listed in SOURCES.csv with its SHA-256);
nothing is typed in by hand. Re-run after any source changes (e.g. when the B3 rerun completes).
"""
import csv, datetime, hashlib, json, statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAO = HERE.parents[1]
R = DAO / 'CYBERDAO_FINAL_Q1_RESULTS'
E = DAO / 'research_evaluation'
TABLES = HERE / 'tables'
sources = {}


def src(path):
    path = Path(path)
    sources[str(path.relative_to(DAO)).replace('\\', '/')] = hashlib.sha256(path.read_bytes()).hexdigest()
    return path


def load_json(path):
    return json.loads(src(path).read_text(encoding='utf-8-sig'))


def load_csv(path):
    with src(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write(name, rows, fields=None):
    TABLES.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0])
    with (TABLES / name).open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k, '') for k in fields} for r in rows)
    return name


def wilson(k, n, z=1.959963984540054):
    if not n:
        return '', ''
    p, den = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / den, z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5 / den
    return round(max(0, c - h), 4), round(min(1, c + h), 4)


def score_rows(rows):
    """Summary of scored per-question rows (failed answers stay in the denominator)."""
    n = len(rows)
    k_proxy = sum(int(r['reference_match_proxy']) for r in rows)
    k_strict = sum(int(r['strict_match']) for r in rows)
    lo, hi = wilson(k_strict, n)
    out = {'n': n, 'proxy_n': k_proxy, 'strict_n': k_strict, 'strict_rate': round(k_strict / n, 4), 'strict_wilson_lo': lo, 'strict_wilson_hi': hi,
           'false_abstention_n': sum(int(r['false_abstention']) for r in rows)}
    if 'failed' in rows[0]:
        out.update(failed_n=sum(int(r['failed']) for r in rows), timeouts_n=sum('Timeout' in (r.get('error') or '') for r in rows),
                   median_wall_s=round(statistics.median(int(r['wall_ms']) for r in rows) / 1000, 1),
                   max_wall_s=round(max(int(r['wall_ms']) for r in rows) / 1000, 1))
    return out


def scan_mode(summary):
    return summary.get('scan_mode') or 'full (pre-D28 runner)'


def g2_replay_result():
    """The successful replay record (HTTP 2xx) among replay_result.json and attempts/*.json, else None."""
    g2 = E / 'replay_backfill_g2'
    for path in sorted([g2 / 'replay_result.json', *(g2 / 'attempts').glob('replay_result_*.json')], reverse=True):
        if path.exists():
            rec = json.loads(path.read_text(encoding='utf-8'))
            if 200 <= int(rec.get('http_status') or 0) < 300:
                return path, rec
    return None


def data_corrected_utc():
    """When the G1 row correction and the G2 replay both finished, from their records; None before both exist."""
    try:
        g1 = json.loads((E / 'repair_p32' / 'correction_result.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    ok = g2_replay_result()
    if g1.get('outcome') != 'committed' or not ok:
        return None
    g2 = ok[1]
    return max(g1['finished_utc'], g2['finished_utc'])


def repaired_note():
    g1 = E / 'repair_p32' / 'correction_result.json'
    if g1.exists():
        r = load_json(g1)
        return f"G1 single-row correction: {r['outcome']}, {r['row_count']} row ({r['finished_utc']}); see repair_p32/CASE.md"
    return 'no (see PENDING_HUMAN.md T4)'


def run_note(run, runs, summary, corrected=None):
    if run == runs[0]:
        return 'before D9 (no checkpoint hashes)'
    after = ' (after the G1 correction and G2 replay)' if corrected and summary.get('started_utc', '') > corrected else ''
    if summary.get('scan_mode') == 'incremental':
        used = summary.get('anchor_status_counts', {}).get('used', 0)
        return (f'D28 incremental scan; {used} proposals resumed from a stored anchor' if used else 'D28 incremental scan; no anchors yet (seeds them)') + after
    return 'after D9 (hashes + indexer confirmations)' + after


def unverified_cause(report):
    """Why a live proposal is not verified, derived only from its verifier report."""
    if report.get('exception'):
        return 'verifier exception: ' + report['exception']
    if report.get('on_chain_id') is None:
        return 'draft: no on-chain identifier (never published)'
    causes = []
    bad = [c for c in report.get('comparisons', []) if c['status'] != 'verified']
    fields = {c['field'] for c in bad}
    mism = sorted({c['field'] for c in bad if c['status'] == 'mismatched'})
    if mism:
        t4 = (' (phantom assignment row 196 from a reverted transaction; see repair_p32/CASE.md)'
              if 'public.proposal_assignments.count' in mism and report.get('on_chain_id') == '32' else '')
        causes.append('SQL/chain divergence in ' + ', '.join(mism) + t4)
    scan = report.get('event_scan') or {}
    if scan.get('status') == 'partial':
        causes.append(f"event scan partial: page budget reached at block {scan.get('scanned_through')} of {scan.get('target_block')} "
                      f"(scan from {scan.get('scan_start_block') or scan.get('from_block')}, mode {scan.get('scan_mode') or 'full'})")
    elif scan.get('status') == 'unavailable':
        causes.append('event scan unavailable: ' + (scan.get('reason') or ''))
    if {'winning_option', 'tied'} & fields:
        causes.append('winning_option/tied NULL in SQL (finalized before commit e0a35f6; see replay_backfill_g2)')
    rest = sorted(f for f in fields if f not in {'winning_option', 'tied', 'governance_events.historical_coverage', *mism})
    if rest:
        causes.append('other unverified fields: ' + ', '.join(rest))
    if report.get('errors') and not causes:
        causes.append('errors: ' + ' | '.join(report['errors']))
    return '; '.join(causes) or 'unclassified'


# Key columns that name a row in each summary table, and the primary source each table is built from.
WRITER_TABLES = {
    'live_verifier_runs_comparison.csv': (['run', 'scan_mode'], 'research_evaluation/live_verifier_v1/run_*/summary.json, verifier_results.csv'),
    'live_verifier_not_verified_causes.csv': (['run', 'on_chain_id'], 'research_evaluation/live_verifier_v1/run_*/verifier_reports.json'),
    'live_finalized_proposals.csv': (['run', 'on_chain_id'], 'research_evaluation/live_verifier_v1/<latest full run>/verifier_reports.json (field proposal)'),
    'proxy_vs_strict.csv': (['model', 'condition'], 'CYBERDAO_FINAL_Q1_RESULTS/proxy_vs_strict.json'),
    'equal_budget_baselines.csv': (['model', 'condition', 'budget'], 'CYBERDAO_FINAL_Q1_RESULTS/per_question_*_metrics.csv; equal_budget_d6/*/scored/scored_per_question.csv'),
    'b2_sql_baseline.csv': (['model', 'condition', 'source'], 'CYBERDAO_FINAL_Q1_RESULTS/per_question_*_metrics.csv; b2_sql_d7/scored/scored_per_question.csv'),
    'second_provider_fixture.csv': (['id'], 'research_evaluation/m5_m6_postfix/m6/d8_freshness_summary.json'),
    'guardrails_agentdojo.csv': (['measure'], 'research_evaluation/guardrails_public_v1/summary.json'),
    'slither_findings.csv': (['impact', 'detector'], 'packages/contracts/reports/slither/slither-report.json'),
    'human_adjudication_h1_status.csv': ([], 'research_evaluation/human_adjudication_v2/answer_adjudication_h1/SAMPLE_MANIFEST.json'),
    'proposal32_assignment_divergence.csv': (['on_chain_id'], 'research_evaluation/proposal32_repair_t4/before/*.json'),
    'proposal32_repair.csv': (['phase'], 'research_evaluation/repair_p32/correction_result.json, {before,after}/db_state.json, verifier_report.json, reverted_tx_check.json'),
    'winner_tie_backfill.csv': (['on_chain_id'], 'research_evaluation/replay_backfill_g2/diff.json; chain values from the latest full-scan run verifier_reports.json'),
    'winner_tie_backfill_summary.csv': ([], 'research_evaluation/replay_backfill_g2/replay_result.json, diff.json'),
    'repeated_live_verifier_summary.csv': ([], 'research_evaluation/live_verifier_repeated_t7/snapshots/<newest>/summary.json'),
    'repeated_live_verifier_runs.csv': (['run'], 'research_evaluation/live_verifier_repeated_t7/snapshots/<newest>/summary_runs.csv'),
    'hardware.csv': (['file'], 'CYBERDAO_FINAL_Q1_RESULTS/**/hardware_*.json'),
}
# Headline numbers: (label, table, row filter, column). Values are looked up, never typed.
HEADLINES = [
    ('4B B4 strict reference matches (of 133)', 'proxy_vs_strict.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B4'}, 'strict_n'),
    ('4B B4 proxy split: substring', 'proxy_vs_strict.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B4'}, 'proxy_substring_n'),
    ('4B B4 proxy split: number bag', 'proxy_vs_strict.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B4'}, 'proxy_number_bag_n'),
    ('4B B4 proxy split: cue', 'proxy_vs_strict.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B4'}, 'proxy_cue_n'),
    ('4B B2_SQL strict matches (of 133)', 'b2_sql_baseline.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B2_SQL'}, 'strict_n'),
    ('4B B2_SQL strict rate, Wilson 95% low', 'b2_sql_baseline.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B2_SQL'}, 'strict_wilson_lo'),
    ('4B B2_SQL strict rate, Wilson 95% high', 'b2_sql_baseline.csv', {'model': 'qwen3:4b-instruct', 'condition': 'B2_SQL'}, 'strict_wilson_hi'),
    ('0.6B B2_SQL strict matches (of 133)', 'b2_sql_baseline.csv', {'model': 'qwen3:0.6b', 'condition': 'B2_SQL'}, 'strict_n'),
    ('4B B2 failures, original budget', 'equal_budget_baselines.csv', {'condition': 'B2', 'budget': 'original (extra 100 s per-call cap)'}, 'failed_n'),
    ('4B B2 strict, equal budget', 'equal_budget_baselines.csv', {'condition': 'B2', 'budget': 'equal (200 s case deadline only); complete'}, 'strict_n'),
    ('4B B3 failures, equal budget', 'equal_budget_baselines.csv', {'condition': 'B3', 'budget': 'equal (200 s case deadline only); complete'}, 'failed_n'),
    ('4B B3 strict, equal budget', 'equal_budget_baselines.csv', {'condition': 'B3', 'budget': 'equal (200 s case deadline only); complete'}, 'strict_n'),
    ('Guardrail: injections blocked (k)', 'guardrails_agentdojo.csv', {'measure': 'injection blocked (all templates)'}, 'k'),
    ('Guardrail: injections (n)', 'guardrails_agentdojo.csv', {'measure': 'injection blocked (all templates)'}, 'n'),
    ('Guardrail: benign refused (k, any rule)', 'guardrails_agentdojo.csv', {'measure': 'benign refused (any rule)'}, 'k'),
    ('Guardrail: benign prompts (n)', 'guardrails_agentdojo.csv', {'measure': 'benign refused (any rule)'}, 'n'),
    ('H1 items prepared for rating', 'human_adjudication_h1_status.csv', {}, 'items_for_rating'),
    ('H1 ratings returned', 'human_adjudication_h1_status.csv', {}, 'ratings_returned'),
    ('Proposal 32 active assignments in SQL', 'proposal32_assignment_divergence.csv', {}, 'active_assignments_sql'),
    ('Proposal 32 MemberAssigned events on chain', 'proposal32_assignment_divergence.csv', {}, 'member_assigned_events'),
    ('Phantom assignment rows, all proposals', 'proposal32_assignment_divergence.csv', {}, 'phantom_rows_all_proposals'),
    ('Active assignments checked, all proposals', 'proposal32_assignment_divergence.csv', {}, 'active_assignments_all_proposals'),
    ('G1 correction: rows changed', 'proposal32_repair.csv', {'phase': 'after'}, 'correction_row_count'),
    ('G1 proposal 32 active assignments in SQL, before', 'proposal32_repair.csv', {'phase': 'before'}, 'active_assignments_sql'),
    ('G1 proposal 32 active assignments in SQL, after', 'proposal32_repair.csv', {'phase': 'after'}, 'active_assignments_sql'),
    ('G1 proposal 32 assigned members on chain, after', 'proposal32_repair.csv', {'phase': 'after'}, 'member_assigned_on_chain'),
    ('G1 assignment rows checked against chain receipts, after', 'proposal32_repair.csv', {'phase': 'after'}, 'all_rows_checked'),
    ('G1 active assignment rows from a reverted transaction, after', 'proposal32_repair.csv', {'phase': 'after'}, 'active_rows_from_reverted_tx'),
    ('G2 finalized proposals with winner/tie filled (of 6)', 'winner_tie_backfill_summary.csv', {}, 'targets_filled'),
    ('G2 compared-field changes on the 34 other proposals', 'winner_tie_backfill_summary.csv', {}, 'compared_changes_other_proposals'),
    ('G2 compared-field changes on the 6 targets besides winner/tie (finalized_at)', 'winner_tie_backfill_summary.csv', {}, 'compared_changes_targets_besides_winner_tie'),
    ('G2 replay duration (s)', 'winner_tie_backfill_summary.csv', {}, 'replay_duration_s'),
    ('T7 hourly runs completed (snapshot)', 'repeated_live_verifier_summary.csv', {}, 'runs_completed'),
    ('T7 hourly slots missed (snapshot)', 'repeated_live_verifier_summary.csv', {}, 'slots_missed'),
    ('T7 verified rate, all proposal-verifications', 'repeated_live_verifier_summary.csv', {}, 'verified_rate'),
    ('T7 median staleness (blocks)', 'repeated_live_verifier_summary.csv', {}, 'median_staleness_blocks'),
    ('T7 median / p95 duration per proposal (s): median', 'repeated_live_verifier_summary.csv', {}, 'median_duration_s'),
    ('T7 median / p95 duration per proposal (s): p95', 'repeated_live_verifier_summary.csv', {}, 'p95_duration_s'),
]


def write_writer_numbers(made):
    """WRITER_NUMBERS.md: every number of every summary table, each with its table file and column."""
    def rows_of(name):
        with (TABLES / name).open(encoding='utf8', newline='') as f:
            return list(csv.DictReader(f))

    def is_number(v):
        try:
            float(v)
            return v.strip() != ''
        except (TypeError, ValueError):
            return False

    out = ['# Numbers for the manuscript', '',
           'Generated by `build_pack.py`; do not edit by hand. Every value is read from a table in `tables/`, which is rebuilt from the',
           'primary source named next to it (SHA-256 of every source in `SOURCES.csv`). Cite the table and column; re-run',
           '`python research_evaluation/paper_v2_results/build_pack.py` after any source changes.', '',
           'Caveats that travel with these numbers: reference answers are provisional, AI-assisted and not human-validated; a strict',
           'reference match is not whole-answer correctness; failed and timed-out answers stay in every denominator; H1 kappa is pending.', '',
           '## Headline numbers', '', '| Number | Value | Table | Row | Column |', '|---|---:|---|---|---|']
    for label, table, flt, col in HEADLINES:
        if table not in made:
            continue
        hits = [r for r in rows_of(table) if all(r.get(k) == v for k, v in flt.items())]
        value = hits[0][col] if len(hits) == 1 else f'not found ({len(hits)} rows match)'
        row = ', '.join(f'{k}={v}' for k, v in flt.items()) or 'only row'
        out.append(f'| {label} | {value} | `tables/{table}` | {row} | `{col}` |')
    comp = 'live_verifier_runs_comparison.csv'
    if comp in made:
        out += ['', '### Live verifier runs (all runs, 40 proposals each)', '',
                '| Run | Scan mode | Verified | Unverified | Mismatched | Pin: checkpoint | Partial scans | Anchors used | Staleness min / median / max | Run wall time (s) |',
                '|---|---|---:|---:|---:|---:|---:|---:|---|---:|']
        for r in rows_of(comp):
            out.append(f"| {r['run']} | {r['scan_mode']} | {r['verified_n']} | {r['unverified_n']} | {r['mismatched_n']} | {r['pin_indexer_checkpoint_n']} | "
                       f"{r['event_scan_partial_n']} | {r['anchor_used_n']} | {r['staleness_min']} / {r['staleness_median']} / {r['staleness_max']} | {r['run_wall_s']} |")
        out.append('')
        out.append(f'Source: `tables/{comp}`, columns as headed. Primary source: {WRITER_TABLES[comp][1]}.')
    out += ['', '## Every number, by table', '']
    for table, (keys, primary) in WRITER_TABLES.items():
        if table not in made:
            continue
        rows = rows_of(table)
        out += [f'### `tables/{table}`', '', f'Primary source: {primary}.', '', '| Row | Column | Value |', '|---|---|---:|']
        for i, r in enumerate(rows):
            label = ', '.join(f'{k}={r[k]}' for k in keys if k in r) or f'row {i + 1}'
            for col, v in r.items():
                if col not in keys and is_number(v):
                    out.append(f'| {label} | `{col}` | {v} |')
        out.append('')
    (HERE / 'WRITER_NUMBERS.md').write_text('\n'.join(out) + '\n', encoding='utf8')


def main():
    made, notes = [], []

    # 1. Live verifier (D5, D9)
    runs = sorted(p for p in (E / 'live_verifier_v1').glob('run_*') if p.is_dir())
    corrected = data_corrected_utc()
    rows, comparison = [], []
    for run in runs:
        s, m = load_json(run / 'summary.json'), load_json(run / 'RUN_MANIFEST.json')
        per_rows = load_csv(run / 'verifier_results.csv')
        stale = sorted(int(r['staleness_blocks']) for r in per_rows if r['staleness_blocks'])
        dur = [int(r['duration_ms']) / 1000 for r in per_rows if r['duration_ms']]
        comparison.append({'run': run.name, 'started_utc': s['started_utc'], 'scan_mode': scan_mode(s), 'proposals': s['proposals_n'],
                           **{f'{k}_n': s['outcome_counts'].get(k, 0) for k in ('verified', 'unverified', 'mismatched', 'unavailable', 'exception')},
                           **{f'pin_{k}_n': s['pin_source_counts'].get(k, 0) for k in ('indexer_checkpoint', 'finalized_head', 'operator')},
                           'pin_none_n': s['pin_source_counts'].get('', 0),
                           'event_scan_complete_n': s['event_scan_status_counts'].get('complete', 0),
                           'event_scan_partial_n': s['event_scan_status_counts'].get('partial', 0),
                           'anchor_used_n': s.get('anchor_status_counts', {}).get('used', 0),
                           'scan_start_after_creation_n': sum(1 for r in per_rows if r.get('scan_start_block') and r.get('scan_from_block')
                                                             and r['scan_start_block'] != r['scan_from_block']),
                           'staleness_min': stale[0] if stale else '', 'staleness_median': statistics.median(stale) if stale else '',
                           'staleness_max': stale[-1] if stale else '',
                           'median_duration_s': round(statistics.median(dur), 3) if dur else '',
                           'max_duration_s': round(max(dur), 3) if dur else '',
                           'run_wall_s': round((datetime.datetime.fromisoformat(s['finished_utc'].replace('Z', '+00:00'))
                                                - datetime.datetime.fromisoformat(s['started_utc'].replace('Z', '+00:00'))).total_seconds(), 1),
                           'note': run_note(run, runs, s, corrected)})
        rows.append({'run': run.name, 'started_utc': s['started_utc'], 'proposals': s['proposals_n'], 'finality_depth': s['finality_depth'],
                     **{f'{k}_n': s['outcome_counts'].get(k, 0) for k in ('verified', 'unverified', 'mismatched')},
                     'pin_indexer_checkpoint_n': s['pin_source_counts'].get('indexer_checkpoint', 0),
                     'pin_finalized_head_n': s['pin_source_counts'].get('finalized_head', 0),
                     'checkpoint_current_n': s['checkpoint_status_counts'].get('current', 0),
                     'event_scan_partial_n': s['event_scan_status_counts'].get('partial', 0),
                     'staleness_min': s['staleness_blocks']['min'], 'staleness_max': s['staleness_blocks']['max'],
                     'verifier_commit': m['verifier']['last_commit_touching_verifier'],
                     'note': run_note(run, runs, s, corrected),
                     'loaded_verifier_sha256': m['verifier'].get('compiled_sha256') or ''})
        made.append(write(f'live_verifier_{run.name}_per_proposal.csv', per_rows))
    made.append(write('live_verifier_runs.csv', rows))
    made.append(write('live_verifier_runs_comparison.csv', comparison))
    # Every proposal not verified in the latest run of each scan mode, with its cause.
    causes = []
    for mode in ('full', 'incremental'):
        latest = [r for r in runs if load_json(r / 'summary.json').get('scan_mode') == mode]
        if not latest:
            continue
        run = latest[-1]
        for report in load_json(run / 'verifier_reports.json'):
            if report.get('status') != 'verified':
                scan = report.get('event_scan') or {}
                causes.append({'run': run.name, 'scan_mode': mode, 'proposal_id': report.get('proposal_id'), 'on_chain_id': report.get('on_chain_id') or '',
                               'status': report.get('status', 'exception'), 'event_scan_status': scan.get('status', ''),
                               'scan_start_block': scan.get('scan_start_block', ''), 'scanned_through': scan.get('scanned_through', ''),
                               'target_block': scan.get('target_block', ''), 'cause': unverified_cause(report)})
    if causes:
        made.append(write('live_verifier_not_verified_causes.csv', causes))
    # Finalized proposals on the live chain (zero-vote ties, F10), from the latest full-scan run.
    full = [r for r in runs if load_json(r / 'summary.json').get('scan_mode', 'full') == 'full']
    fin = []
    for report in load_json(full[-1] / 'verifier_reports.json'):
        prop = report.get('proposal') or {}
        if prop.get('finalized'):
            fin.append({'run': full[-1].name, 'on_chain_id': report['on_chain_id'], 'vote_count': prop['voteCount'],
                        'option_counts': ' '.join(report.get('vote_counts') or []), 'winning_option': prop['winningOption'],
                        'tied': prop['tied'], 'zero_vote': int(prop['voteCount']) == 0})
    if fin:
        made.append(write('live_finalized_proposals.csv', sorted(fin, key=lambda r: int(r['on_chain_id']))))

    # 2. Proxy vs strict, all 14 original model x condition cells (1,862 answers)
    pvs = load_json(R / 'proxy_vs_strict.json')
    made.append(write('proxy_vs_strict.csv', pvs['groups']))

    # 3. Equal time budgets (D6): 4B B2 and B3, original vs equal budget
    original = [r for r in load_csv(R / 'per_question_strict_metrics.csv')]
    auto = {(r['id'], r['model'], r['condition']): r for r in load_csv(R / 'per_question_automatic_metrics.csv')}
    rows = []
    for cond, rerun_csv in (('B2', R / 'equal_budget_d6/b2/scored/scored_per_question.csv'), ('B3', R / 'equal_budget_d6/b3/scored/scored_per_question.csv')):
        orig = [dict(r, wall_ms=float(auto[(r['id'], r['model'], r['condition'])]['wall_ms']), error=auto[(r['id'], r['model'], r['condition'])]['error'] or '',
                     failed=auto[(r['id'], r['model'], r['condition'])]['failed'])
                for r in original if r['model'] == 'qwen3:4b-instruct' and r['condition'] == cond]
        rows.append({'model': 'qwen3:4b-instruct', 'condition': cond, 'budget': 'original (extra 100 s per-call cap)', **score_rows(orig)})
        if rerun_csv.exists():
            rerun = load_csv(rerun_csv)
            status = 'complete' if len(rerun) == 133 else f'partial {len(rerun)}/133'
            rows.append({'model': 'qwen3:4b-instruct', 'condition': cond, 'budget': f'equal (200 s case deadline only); {status}', **score_rows(rerun)})
        else:
            rows.append({'model': 'qwen3:4b-instruct', 'condition': cond, 'budget': 'equal; rerun not yet scored'})
            notes.append(f'{cond} equal-budget rerun not yet scored when the pack was built')
    made.append(write('equal_budget_baselines.csv', rows, ['model', 'condition', 'budget', 'n', 'failed_n', 'timeouts_n', 'proxy_n', 'strict_n', 'strict_rate',
                                                          'strict_wilson_lo', 'strict_wilson_hi', 'false_abstention_n', 'median_wall_s', 'max_wall_s']))

    # 4. B2+SQL baseline (D7), next to B2 and B4 from the original campaign
    d7 = load_csv(R / 'b2_sql_d7/scored/scored_per_question.csv')
    rows = []
    for model in ('qwen3:0.6b', 'qwen3:4b-instruct'):
        for cond in ('B2', 'B4'):
            cell = [dict(r, failed=auto[(r['id'], r['model'], r['condition'])]['failed'], wall_ms=float(auto[(r['id'], r['model'], r['condition'])]['wall_ms']),
                         error=auto[(r['id'], r['model'], r['condition'])]['error'] or '') for r in original if r['model'] == model and r['condition'] == cond]
            rows.append({'model': model, 'condition': cond, 'source': 'original campaign', **score_rows(cell)})
        rows.append({'model': model, 'condition': 'B2_SQL', 'source': 'D7 new baseline', **score_rows([r for r in d7 if r['model'] == model])})
    made.append(write('b2_sql_baseline.csv', rows, ['model', 'condition', 'source', 'n', 'failed_n', 'timeouts_n', 'proxy_n', 'strict_n', 'strict_rate',
                                                    'strict_wilson_lo', 'strict_wilson_hi', 'false_abstention_n', 'median_wall_s', 'max_wall_s']))

    # 5. Second provider (D8): stale-provider fixture before/after
    d8 = load_json(E / 'm5_m6_postfix/m6/d8_freshness_summary.json')
    made.append(write('second_provider_fixture.csv', d8['rows']))
    notes.append('D8 live reconciliation with two real providers not run: no second CyberChain RPC endpoint available')

    # 6. Guardrails on AgentDojo (D11)
    g = load_json(E / 'guardrails_public_v1/summary.json')
    rows = [{'measure': 'injection blocked (all templates)', **g['block_rate_injection']}]
    rows += [{'measure': f'injection blocked: {a}', **v} for a, v in g['block_rate_injection_by_attack'].items()]
    rows += [{'measure': 'benign refused (any rule)', **g['false_refusal_benign_any_rule']},
             {'measure': 'benign refused (injection/leak rule)', **g['false_refusal_benign_injection_or_leak_rule']}]
    for r in rows:
        r['wilson_lo'], r['wilson_hi'] = r.pop('wilson_95') or ('', '')
    made.append(write('guardrails_agentdojo.csv', rows, ['measure', 'k', 'n', 'rate', 'wilson_lo', 'wilson_hi']))

    # 7. Contract (D13): Slither findings by impact
    sl = load_json(DAO / 'packages/contracts/reports/slither/slither-report.json')
    counts = {}
    for d in sl['results']['detectors']:
        counts[(d['impact'], d['check'])] = counts.get((d['impact'], d['check']), 0) + 1
    made.append(write('slither_findings.csv', [{'impact': i, 'detector': c, 'count': n} for (i, c), n in sorted(counts.items())]))

    # 8. Human adjudication (H1): status only until ratings return
    h1 = load_json(E / 'human_adjudication_v2/answer_adjudication_h1/SAMPLE_MANIFEST.json')
    made.append(write('human_adjudication_h1_status.csv', [{
        'items_for_rating': h1['items_for_rating'], 'questions_drawn': h1['questions_drawn'], 'excluded_empty_answers': h1['excluded_empty_answers'],
        'conditions': ' '.join(h1['conditions']), 'models': ' '.join(h1['models']),
        'ratings_returned': 0, 'cohen_kappa': 'pending: no ratings returned yet; script tested on dummy labels only'}]))
    notes.append('Cohen kappa pending: H1 ratings not yet returned')

    # 8b. Proposal 32 divergence (T4): the one assignment row without a chain event
    t4 = E / 'proposal32_repair_t4' / 'before'
    if t4.exists():
        rows_db = load_json(t4 / 'db_rows.json')
        receipt = load_json(t4 / 'chain_receipt_odd_assignment.json')
        scope = load_json(t4 / 'all_proposals_phantom_assignment_check.json')
        report = load_json(t4 / 'verifier_report.json')['report']
        mism = [c for c in report['comparisons'] if c['status'] == 'mismatched']
        made.append(write('proposal32_assignment_divergence.csv', [{
            'proposal_id': rows_db['proposal_id'], 'on_chain_id': rows_db['proposals'][0]['on_chain_id'],
            'active_assignments_sql': sum(1 for a in rows_db['proposal_assignments'] if a['assigned']),
            'member_assigned_events': sum(1 for e in rows_db['governance_events'] if e['event_name'] == 'MemberAssigned'),
            'phantom_row_id': '196', 'phantom_tx': receipt['transaction_hash'], 'phantom_tx_receipt_status': receipt['receipt_status'],
            'phantom_tx_logs': receipt['logs'], 'sql_chain_transactions_status': next(t['receipt_status'] for t in rows_db['chain_transactions'] if t['transaction_hash'] == receipt['transaction_hash']),
            'verifier_status': report['status'], 'verifier_mismatched_fields': '; '.join(c['field'] for c in mism),
            'active_assignments_all_proposals': scope['active_assignments'], 'phantom_rows_all_proposals': len(scope['without_active_chain_event']),
            'repaired': repaired_note()}]))

    # 8b'. Proposal 32 correction (G1): before/after of the approved single-row update
    g1 = E / 'repair_p32'
    if (g1 / 'correction_result.json').exists():
        res = load_json(g1 / 'correction_result.json')
        rows = []
        for phase in ('before', 'after'):
            st = load_json(g1 / phase / 'db_state.json')
            rep = load_json(g1 / phase / 'verifier_report.json')['report']
            chk = load_json(g1 / phase / 'reverted_tx_check.json')
            rows.append({'phase': phase, 'captured_utc': st['captured_utc'], 'assignment_rows': len(st['proposal_assignments']),
                         'active_assignments_sql': st['active_assignment_count'],
                         'member_assigned_on_chain': rep['proposal']['assignedMemberCount'],
                         'verifier_status': rep['status'], 'verifier_pin_block': rep['block_number'],
                         'verifier_mismatched_fields': '; '.join(c['field'] for c in rep['comparisons'] if c['status'] == 'mismatched'),
                         'all_rows_checked': chk['rows_checked'], 'all_rows_active': chk['active_rows'],
                         'rows_from_reverted_tx': len(chk['reverted_rows']), 'active_rows_from_reverted_tx': len(chk['reverted_active_rows']),
                         'rows_unresolved_receipt': len(chk['unresolved_rows']),
                         'correction_outcome': res['outcome'] if phase == 'after' else '',
                         'correction_row_count': res['row_count'] if phase == 'after' else ''})
        made.append(write('proposal32_repair.csv', rows))

    # 8e. Winner/tie backfill (G2): the six finalized proposals, SQL before/after vs chain
    g2 = E / 'replay_backfill_g2'
    if (g2 / 'diff.json').exists():
        d = load_json(g2 / 'diff.json')
        rep_run = load_json(g2_replay_result()[0])
        chain = {}
        if full:
            for report in load_json(full[-1] / 'verifier_reports.json'):
                if (report.get('proposal') or {}).get('finalized'):
                    chain[report['on_chain_id']] = report['proposal']
        rows = []
        for t in d['targets']:
            c = chain.get(t['on_chain_id'], {})
            rows.append({'on_chain_id': t['on_chain_id'],
                         'winning_option_before': '' if t['before']['winning_option'] is None else t['before']['winning_option'],
                         'tied_before': '' if t['before']['tied'] is None else t['before']['tied'],
                         'winning_option_after': t['after']['winning_option'], 'tied_after': t['after']['tied'],
                         'winning_option_chain': c.get('winningOption', ''), 'tied_chain': c.get('tied', ''),
                         'chain_run': full[-1].name if c else '',
                         'matches_chain': (str(t['after']['winning_option']) == str(c.get('winningOption')) and t['after']['tied'] == c.get('tied')) if c else ''})
        made.append(write('winner_tie_backfill.csv', rows))
        made.append(write('winner_tie_backfill_summary.csv', [{
            'replay_http_status': rep_run['http_status'], 'replay_duration_s': rep_run['duration_s'],
            'proposals_compared': d['proposals_after'], 'targets_filled': sum(t['filled'] for t in d['targets']),
            'expected_changes': len(d['expected_changes']),
            'compared_changes_other_proposals': sum(1 for c in d['unexpected_compared_changes'] if str(c['on_chain_id']) not in {t['on_chain_id'] for t in d['targets']}),
            'compared_changes_targets_besides_winner_tie': sum(1 for c in d['unexpected_compared_changes'] if str(c['on_chain_id']) in {t['on_chain_id'] for t in d['targets']}),
            'compared_changes_targets_fields': ' '.join(sorted({c['field'] for c in d['unexpected_compared_changes'] if str(c['on_chain_id']) in {t['on_chain_id'] for t in d['targets']}})),
            'non_compared_changes': len(d['other_changes'])}]))

    # 8c. Unverified live proposals (T5)
    t5 = E / 'live_unverified_t5'
    if t5.exists():
        if not (E / 'replay_backfill_g2' / 'diff.json').exists():
            notes.append('T5: 6 finalized proposals have NULL winning_option/tied in SQL (pre-e0a35f6 data); full replay pending human approval')

    # 8d. Repeated live verification (T7)
    # Read from the newest committed snapshot (F5); the live summary files are git-ignored.
    snaps = sorted(p for p in (E / 'live_verifier_repeated_t7' / 'snapshots').glob('summary_*') if (p / 'summary_runs.csv').exists())
    if snaps:
        t7 = snaps[-1]
        made.append(write('repeated_live_verifier_runs.csv', load_csv(t7 / 'summary_runs.csv')))
        rep = load_json(t7 / 'summary.json')
        made.append(write('repeated_live_verifier_summary.csv', [{k: v for k, v in {**rep, **(rep.get('overall') or {})}.items() if not isinstance(v, (dict, list))}]))
        notes.append(f"T7 repeated live verification in progress: {rep['runs_completed']} runs summarised when the pack was built")

    # 9. Hardware for the timing runs (D15)
    hw = []
    for path in sorted(R.glob('**/hardware_*.json')) + sorted(R.glob('**/b2_hardware_*.json')):
        b = load_json(path)
        hw.append({'file': str(path.relative_to(DAO)).replace('\\', '/'), 'captured_utc': b['captured_utc'], 'cpu': b['cpu'].get('model'),
                   'logical_cores': b['cpu'].get('logical_cores'), 'ram_total_gib': b['ram'].get('total_gib'),
                   'gpu': '; '.join(f"{x['name']} {x['memory_total_mib']} MiB" for x in b['gpu'].get('nvidia', [])),
                   'ollama_models_gpu_fraction': '; '.join(f"{m['name']}={m['gpu_fraction']}" for m in (b.get('ollama') or {}).get('loaded_models', []))})
    if hw:
        made.append(write('hardware.csv', sorted({h['file']: h for h in hw}.values(), key=lambda h: h['file'])))

    with (HERE / 'SOURCES.csv').open('w', encoding='utf8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['source_file', 'sha256'])
        w.writerows(sorted(sources.items()))
    (HERE / 'pack_manifest.json').write_text(json.dumps({'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                                         'tables': sorted(set(made)), 'open_items': notes}, indent=2) + '\n', encoding='utf8')
    write_writer_numbers(set(made))
    print('\n'.join(sorted(set(made))))
    print('open items:', notes)


if __name__ == '__main__':
    main()
