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


def main():
    made, notes = [], []

    # 1. Live verifier (D5, D9)
    runs = sorted(p for p in (E / 'live_verifier_v1').glob('run_*') if p.is_dir())
    rows = []
    for run in runs:
        s, m = load_json(run / 'summary.json'), load_json(run / 'RUN_MANIFEST.json')
        rows.append({'run': run.name, 'started_utc': s['started_utc'], 'proposals': s['proposals_n'], 'finality_depth': s['finality_depth'],
                     **{f'{k}_n': s['outcome_counts'].get(k, 0) for k in ('verified', 'unverified', 'mismatched')},
                     'pin_indexer_checkpoint_n': s['pin_source_counts'].get('indexer_checkpoint', 0),
                     'pin_finalized_head_n': s['pin_source_counts'].get('finalized_head', 0),
                     'checkpoint_current_n': s['checkpoint_status_counts'].get('current', 0),
                     'event_scan_partial_n': s['event_scan_status_counts'].get('partial', 0),
                     'staleness_min': s['staleness_blocks']['min'], 'staleness_max': s['staleness_blocks']['max'],
                     'verifier_commit': m['verifier']['last_commit_touching_verifier'],
                     'note': 'before D9 (no checkpoint hashes)' if run == runs[0] else 'after D9 (hashes + indexer confirmations)',
                     'loaded_verifier_sha256': m['verifier'].get('compiled_sha256') or ''})
        per = load_csv(run / 'verifier_results.csv')
        made.append(write(f'live_verifier_{run.name}_per_proposal.csv', per))
    made.append(write('live_verifier_runs.csv', rows))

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
            'repaired': 'no (see PENDING_HUMAN.md T4)'}]))

    # 8c. Unverified live proposals (T5)
    t5 = E / 'live_unverified_t5'
    if t5.exists():
        notes.append('T5: 6 finalized proposals have NULL winning_option/tied in SQL (pre-e0a35f6 data); full replay pending human approval')

    # 8d. Repeated live verification (T7)
    t7 = E / 'live_verifier_repeated_t7'
    if (t7 / 'summary_runs.csv').exists():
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
    print('\n'.join(sorted(set(made))))
    print('open items:', notes)


if __name__ == '__main__':
    main()
