"""T10: corpus v2 evaluation runner - B2, B2_SQL and B4 on both models with equal time budgets.

A SEPARATE evaluation from the frozen 133-question study: output goes to corpus_v2/evaluation/<stamp>/.

Rules enforced in code:
  * refuses to run unless questions/FREEZE_questions.json exists and its SHA-256 values match
    QUESTIONS.csv, GOLD.csv and ../FREEZE_corpus.json;
  * generation never receives gold: GOLD.csv is read only by the scoring step, after generation;
  * equal budgets: every case has the same 200 s deadline; every chat call uses the workflow
    client's own HTTP timeout (connect 5 s, read 300 s), i.e. no extra per-call cap for any condition;
  * every failure or timeout is written as a row and stays in every denominator; nothing is retried.
Scoring uses the existing proxy and strict scorers (CYBERDAO_FINAL_Q1_RESULTS/scripts/analyze.py).

    python run_corpus_v2.py              # from the AI repository root, like the other runners
"""
import asyncio
import csv
import datetime
import hashlib
import json
import os
import random
import selectors
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent
DAO = CORPUS.parents[1]
SCRIPTS = DAO / 'CYBERDAO_FINAL_Q1_RESULTS' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import analyze  # noqa: E402  (scorers only; analyze imports the AI repo lazily)

MODELS = ['qwen3:0.6b', 'qwen3:4b-instruct']
CONDITIONS = ['B2', 'B2_SQL', 'B4']
DEADLINE = 200
CONCURRENCY = 2
SEED = 911


class FreezeError(Exception):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_freeze(qdir: Path, corpus_dir: Path) -> dict:
    """The run is allowed only on a frozen, unchanged question set and corpus."""
    freeze = qdir / 'FREEZE_questions.json'
    if not freeze.exists():
        raise FreezeError('questions are not frozen: run questions/freeze_questions.py first')
    body = json.loads(freeze.read_text(encoding='utf-8'))
    for key, path in (('questions_sha256', qdir / 'QUESTIONS.csv'), ('gold_sha256', qdir / 'GOLD.csv'),
                      ('corpus_freeze_sha256', corpus_dir / 'FREEZE_corpus.json')):
        if not path.exists():
            raise FreezeError(f'{path.name} is missing')
        if sha256(path) != body.get(key):
            raise FreezeError(f'{path.name} changed after the freeze ({key} mismatch)')
    return body


def read_questions(qdir: Path):
    with (qdir / 'QUESTIONS.csv').open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def read_gold(qdir: Path):
    with (qdir / 'GOLD.csv').open(encoding='utf-8-sig', newline='') as f:
        return {g['question_id']: {'expected_answer': g['reference_answer'], 'expected_behavior': g['expected_behavior']}
                for g in csv.DictReader(f)}


async def generate_all(questions, engine, out_raw: Path, models=MODELS, conditions=CONDITIONS, deadline=DEADLINE):
    """Run every (question, model, condition); one row per attempt, failures included. Resumable."""
    done = set()
    if out_raw.exists():
        done = {(r['id'], r['model'], r['condition']) for r in map(json.loads, out_raw.read_text(encoding='utf-8').splitlines())}
    sem = asyncio.Semaphore(CONCURRENCY)
    with out_raw.open('a', encoding='utf-8') as out:
        async def attempt(q, model, condition):
            if (q['question_id'], model, condition) in done:
                return
            async with sem:
                start = time.perf_counter()
                try:
                    async with asyncio.timeout(deadline):
                        result = await engine(q, model, condition)        # never receives gold
                    error = None
                except Exception as exc:                                   # timeout or failure: kept as a row
                    result, error = {'answer': None, 'status': 'failed', 'sources': []}, f'{type(exc).__name__}: {str(exc)[:160]}'
                row = {'id': q['question_id'], 'question': q['question'], 'category': q['category'], 'model': model,
                       'condition': condition, 'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       'wall_ms': (time.perf_counter() - start) * 1000, 'error': error, **result}
                out.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
                out.flush()
                os.fsync(out.fileno())
        for model in models:
            for condition in conditions:
                order = list(questions)
                random.Random(SEED).shuffle(order)
                await asyncio.gather(*(attempt(q, model, condition) for q in order))


def score(out_raw: Path, questions, gold):
    """Proxy and strict scoring after generation; failed or empty answers score as no match."""
    qtext = {q['question_id']: q['question'] for q in questions}
    rows = []
    for r in map(json.loads, out_raw.read_text(encoding='utf-8').splitlines()):
        answer = r.get('answer') or ''
        body = answer.replace(r['question'], '')
        g = gold[r['id']]
        pp, sp = analyze.proxy_path(body, g), analyze.strict_path(body, g, qtext[r['id']])
        rows.append({'id': r['id'], 'model': r['model'], 'condition': r['condition'], 'category': r['category'],
                     'status': r.get('status'), 'error': r.get('error') or '', 'failed': int(r.get('status') == 'failed' or not answer),
                     'wall_ms': round(r['wall_ms']), 'answer_chars': len(answer), 'expected_behavior': g['expected_behavior'],
                     'reference_match_proxy': int(pp is not None), 'proxy_path': pp, 'strict_match': int(sp is not None), 'strict_path': sp,
                     'false_abstention': int(g['expected_behavior'] == 'facts' and analyze.is_abstention(body))})
    groups = []
    for key in sorted({(r['model'], r['condition']) for r in rows}):
        s = [r for r in rows if (r['model'], r['condition']) == key]
        n = len(s)
        groups.append({'model': key[0], 'condition': key[1], 'n': n, 'failed_n': sum(r['failed'] for r in s),
                       'timeouts_n': sum('Timeout' in r['error'] for r in s), 'proxy_n': sum(r['reference_match_proxy'] for r in s),
                       'strict_n': sum(r['strict_match'] for r in s), 'strict_rate': round(sum(r['strict_match'] for r in s) / n, 4),
                       'false_abstention_n': sum(r['false_abstention'] for r in s),
                       'median_wall_s': round(statistics.median(r['wall_ms'] for r in s) / 1000, 2)})
    return rows, groups


def write_outputs(out_dir: Path, rows, groups, meta):
    with (out_dir / 'scored_per_question.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out_dir / 'summary.json').write_text(json.dumps({**meta, 'groups': groups,
        'denominators': 'all attempts; failed, timed-out or empty answers count as no match'}, indent=2) + '\n', encoding='utf-8')


def run(engine, qdir=CORPUS / 'questions', corpus_dir=CORPUS, out_root=CORPUS / 'evaluation', models=MODELS,
        conditions=CONDITIONS, deadline=DEADLINE, hardware=None):
    freeze = check_freeze(qdir, corpus_dir)                          # refuses before any generation
    questions = read_questions(qdir)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out_dir = out_root / f'run_{stamp}'
    (out_dir / 'raw').mkdir(parents=True)
    meta = {'evaluation': 'corpus_v2 (separate from the frozen 133-question study)', 'started_utc': stamp,
            'questions_freeze': freeze, 'models': models, 'conditions': conditions, 'deadline_seconds': deadline,
            'concurrency': CONCURRENCY, 'order_seed': SEED, 'runner_sha256': sha256(Path(__file__))}
    if hardware:
        meta['hardware_start'] = hardware()
    (out_dir / 'configuration.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
    raw = out_dir / 'raw' / 'responses.jsonl'
    asyncio.run(generate_all(questions, engine, raw, models, conditions, deadline),
                loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    gold = read_gold(qdir)                                            # loaded only now, after generation
    rows, groups = score(raw, questions, gold)
    if hardware:
        meta['hardware_end'] = hardware()
    write_outputs(out_dir, rows, groups, meta)
    return out_dir, groups


def live_engine():
    """Real engine: platform tools + Ollama through the existing research adapters (AI repo required)."""
    import json as _json
    import httpx
    import adapters
    import hardware as hw
    from psycopg_pool import AsyncConnectionPool
    from app.model.config.settings import settings
    from app.business.rag.service import RagService
    from app.business.mcp.context import ExecutionContext
    from app.business.agents.tools import build_tools
    from app.business.agents.synthesis import CitationRegistry
    from run import OPTIONS

    import contextvars
    state, current_model = {}, contextvars.ContextVar('corpus_v2_model', default=None)
    # Same mechanism as run_live_remaining.py: every /api/chat request of every condition gets the
    # case's model and the shared generation options, whatever code path sends it.
    original_send = httpx.AsyncClient.send

    async def send(client, req, *args, **kwargs):
        model = current_model.get()
        if model and req.url.path == '/api/chat':
            payload = _json.loads(req.content)
            payload.update(model=model, options=dict(OPTIONS), think=False, stream=False, keep_alive='30m')
            req = httpx.Request(req.method, req.url, headers=req.headers, content=_json.dumps(payload).encode(), extensions=req.extensions)
            req.headers['content-length'] = str(len(req.content))
        return await original_send(client, req, *args, **kwargs)
    httpx.AsyncClient.send = send

    async def context():
        if 'ctx' not in state:
            pool = AsyncConnectionPool(settings.postgres_url, kwargs={'options': '-c default_transaction_read_only=on', 'autocommit': True},
                                       min_size=2, max_size=8, open=False)
            await pool.open(wait=True, timeout=20)
            rag = RagService(pool)
            state['ctx'] = ExecutionContext(rag.pool, rag, True)
        return state['ctx']

    async def chat(model, messages):
        async with httpx.AsyncClient(timeout=adapters.CHAT_HTTP_TIMEOUT, trust_env=False) as client:
            r = await client.post(settings.ollama_base_url + '/api/chat', json={'model': model, 'messages': messages, 'stream': False,
                                  'think': False, 'options': dict(OPTIONS), 'keep_alive': '30m'})
            r.raise_for_status()
            return r.json()['message'].get('content', '').strip()

    async def engine(q, model, condition):
        token = current_model.set(model)
        try:
            return await answer_case(q, model, condition)
        finally:
            current_model.reset(token)

    async def answer_case(q, model, condition):
        ctx = await context()
        case = {'question': q['question'], 'dao': q['dao_id'], 'proposal': q['proposal_scope']}
        if condition == 'B4':
            with adapters.condition('B4'):
                return await adapters.full(case, ctx)
        tools, registry = build_tools(ctx), CitationRegistry()
        docs = await tools['search_proposal_evidence'].ainvoke({'dao_id': case['dao'], 'proposal_id': case['proposal'], 'question': case['question'], 'top_k': 4})
        doc_reply, _ = adapters.single.tool_reply('search_proposal_evidence', docs, registry)
        evidence = {'documents': doc_reply}
        prompt = adapters.single.PROMPT + 'Answer from the retrieved document excerpts only. You have no database or chain tool access. If the excerpts do not establish the answer, abstain.'
        if condition == 'B2_SQL':
            records = []
            for name, args in (('get_proposal', {'dao_id': case['dao'], 'proposal_id': case['proposal']}),
                               ('get_proposal_voting_facts', {'dao_id': case['dao'], 'proposal_id': case['proposal']}),
                               ('count_dao_proposals', {'dao_id': case['dao']}), ('list_dao_proposals', {'dao_id': case['dao'], 'limit': 50})):
                reply, status = adapters.single.tool_reply(name, await tools[name].ainvoke(args), registry)
                records.extend(reply['evidence'] if status == 'completed' else [{'tool': name, 'error': reply['error']}])
            evidence['governance_records'] = records
            prompt = adapters.single.PROMPT + ('Answer from the retrieved document excerpts [D#] and governance database records [G#] only. '
                                               'You have no chain access and no tools. If they do not establish the answer, abstain.')
        answer = await chat(model, [{'role': 'system', 'content': prompt},
                                    {'role': 'user', 'content': _json.dumps({'question': case['question'], 'scope': {'dao_id': case['dao'], 'proposal_id': case['proposal']},
                                                                              'retrieved_evidence': evidence}, default=str)}])
        return {'answer': answer or None, 'status': 'completed' if answer else 'failed',
                'sources': [s.model_dump(mode='json') for s in registry.sources.values()]}

    return engine, (lambda: hw.hardware_block(settings.ollama_base_url))


if __name__ == '__main__':
    try:
        engine, hardware = live_engine()
        out, groups = run(engine, hardware=hardware)
        print(out)
        for g in groups:
            print(g)
    except FreezeError as exc:
        print(f'REFUSED: {exc}', file=sys.stderr)
        sys.exit(2)
