"""D7 baseline B2+SQL: plain document RAG plus the governance read-model records, one generation call.

Documents: identical to frozen B2 - the same archived page chunks, cached query and chunk
embeddings, cosine ranking and top 4, labelled [D1]-[D4].
Read model: the outputs of the workflow's governance read tools (get_proposal,
get_proposal_voting_facts, count_dao_proposals, list_dao_proposals) frozen per scope in
evidence/source_records.json by the live campaign preflight, normalised by the same
evidence_rows()/CitationRegistry path the tool baselines use, labelled [G#]. A tool frozen
as failed contributes its error object, as the workflow would see it.
No chain access, no tools, no planning: exactly one /api/chat call per case, with the same
model options, per-case deadline and chat HTTP timeout as every other condition.

Run from the AI repository root (like the other runners):
    python <dao>/CYBERDAO_FINAL_Q1_RESULTS/scripts/b2_sql_rag.py
Resumes from raw/responses.jsonl in the output directory; failures are kept as rows.
"""
import asyncio, datetime, hashlib, json, logging, math, os, random, selectors, sys, time
from pathlib import Path
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapters
import hardware
from run import ROOT, MODELS, OPTIONS, DEADLINE, CONCURRENCY, safe, sha
from app.business.agents.synthesis import CitationRegistry
from app.model.config.settings import settings

RESULTS = Path(__file__).resolve().parents[1]
OUT = RESULTS / 'b2_sql_d7'
READ_MODEL_TOOLS = ['get_proposal', 'get_proposal_voting_facts', 'count_dao_proposals', 'list_dao_proposals']
PROMPT = adapters.single.PROMPT + ('Answer from the retrieved document excerpts [D#] and governance database records [G#] only. '
          'You have no chain access and no tools. If they do not establish the answer, abstain.')


def save(name, value):
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf8')


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b)))


def read_model_evidence(records):
    registry, evidence, statuses = CitationRegistry(), [], {}
    for name in READ_MODEL_TOOLS:
        reply, status = adapters.single.tool_reply(name, records[name], registry)
        statuses[name] = status
        evidence.extend(reply['evidence'] if status == 'completed' else [{'tool': name, 'error': reply['error']}])
    return evidence, statuses


async def main():
    cases = json.loads((ROOT / 'exploratory_frozen_v2/remaining_unexposed_questions.json').read_text(encoding='utf8'))
    assert len(cases) == len({c['id'] for c in cases}) == 133
    sourcefile, cachefile = RESULTS / 'evidence/source_records.json', RESULTS / 'raw/retrieval_cache.json'
    source = json.loads(sourcefile.read_text(encoding='utf8'))
    cache = json.loads(cachefile.read_text(encoding='utf8'))
    corpus = {label: rows['search_proposal_evidence'].get('data', {}).get('evidence', []) for label, rows in source.items()}
    corpus = {label: list({s.get('chunk_key', s['content']): s for s in rows}.values()) for label, rows in corpus.items()}
    governance = {label: read_model_evidence(rows) for label, rows in source.items()}
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        tags = (await client.get(settings.ollama_base_url + '/api/tags')).raise_for_status().json()
    inventory = {m['name']: m['digest'] for m in tags['models']}
    assert all(m in inventory for m in MODELS)
    timeout = adapters.CHAT_HTTP_TIMEOUT
    configuration = {
        'condition': 'B2_SQL', 'classification': 'Exploratory baseline; AI-assisted reference labels; no human adjudication',
        'definition': 'Frozen B2 document retrieval plus frozen governance read-model records as [G#] evidence; one generation call; no chain, tools or planning',
        'models': {m: inventory[m] for m in MODELS}, 'options': OPTIONS, 'deadline_seconds': DEADLINE,
        'chat_http_timeout': {'connect': timeout.connect, 'read': timeout.read, 'write': timeout.write, 'pool': timeout.pool},
        'concurrency': CONCURRENCY, 'order_seed': 911, 'top_k_documents': 4, 'read_model_tools': READ_MODEL_TOOLS,
        'read_model_tool_status_by_scope': {label: statuses for label, (_, statuses) in governance.items()},
        'source_file_sha256': sha(sourcefile), 'retrieval_cache_sha256': sha(cachefile),
        'questions_sha256': sha(ROOT / 'exploratory_frozen_v2/remaining_unexposed_questions.json'),
        'prompt': PROMPT, 'runner_sha256': sha(__file__), 'adapters_sha256': sha(Path(adapters.__file__)),
        'gold_loaded': False, 'human_reviewed': False,
    }
    if (OUT / 'configuration.json').exists():
        assert json.loads((OUT / 'configuration.json').read_text(encoding='utf8')) == json.loads(json.dumps(configuration, default=str)), 'Resume configuration mismatch'
    else:
        save('configuration.json', configuration)

    save('hardware_start.json', hardware.hardware_block(settings.ollama_base_url))
    raw = OUT / 'raw' / 'responses.jsonl'
    raw.parent.mkdir(parents=True, exist_ok=True)
    done = {(r['id'], r['model']) for r in map(json.loads, raw.read_text(encoding='utf8').splitlines())} if raw.exists() else set()
    sem, count = asyncio.Semaphore(CONCURRENCY), len(done)

    async def attempt(c, model, out):
        nonlocal count
        if (c['id'], model) in done:
            return
        async with sem:
            start, stamp, calls, sources = time.perf_counter(), datetime.datetime.now(datetime.timezone.utc).isoformat(), [], []
            q = cache['queries'][c['id']]
            try:
                async with asyncio.timeout(DEADLINE):
                    if q.get('error'):
                        raise RuntimeError('Query embedding failed: ' + q['error'])
                    ranked = sorted(((cosine(q['vector'], cache['chunks'][hashlib.sha256(ch['content'].encode()).hexdigest()]['vector']), ch)
                                     for ch in corpus[c['scope_label']]), key=lambda x: -x[0])[:4]
                    sources = [{**ch, 'source_id': f'D{i}', 'score': score} for i, (score, ch) in enumerate(ranked, 1)]
                    records = governance[c['scope_label']][0]
                    messages = [{'role': 'system', 'content': PROMPT},
                                {'role': 'user', 'content': json.dumps({'question': c['question'], 'scope': {'dao_id': c['dao'], 'proposal_id': c['proposal']},
                                    'retrieved_evidence': {'documents': sources, 'governance_records': records}}, default=str)}]
                    payload = {'model': model, 'messages': messages, 'stream': False, 'think': False, 'options': dict(OPTIONS), 'keep_alive': '30m'}
                    record = {'path': '/api/chat', 'request_sha256': hashlib.sha256(json.dumps(payload).encode()).hexdigest(), 'request': payload}
                    calls.append(record)
                    t = time.perf_counter()
                    try:
                        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                            response = await client.post(settings.ollama_base_url + '/api/chat', json=payload)
                        record.update(http=response.status_code, response=response.json())
                        response.raise_for_status()
                    except BaseException as exc:
                        record['error'] = type(exc).__name__
                        raise
                    finally:
                        record['ms'] = (time.perf_counter() - t) * 1000
                    answer = response.json()['message'].get('content', '').strip()
                    sources = sources + [r for r in records if 'source_id' in r]
                    result, error = {'answer': answer or None, 'status': 'completed' if answer else 'failed', 'output_origin': 'real_model'}, None
            except Exception as exc:
                result, error = {'answer': None, 'status': 'failed', 'output_origin': 'no_final_answer'}, type(exc).__name__ + ': ' + str(exc)[:120]
            row = {'id': c['id'], 'question': c['question'], 'category': c['category'], 'scope_label': c['scope_label'], 'model': model,
                   'condition': 'B2_SQL', 'started_utc': stamp, 'wall_ms': (time.perf_counter() - start) * 1000,
                   'retrieval_embedding_ms': q.get('ms'), 'retrieval_embedding_tokens': q.get('tokens'), 'error': error, **result,
                   'sources': sources, 'provider_calls': calls, 'extractions': [], 'tool_metrics': []}
            out.write(json.dumps(safe(row), default=str, ensure_ascii=False) + '\n')
            out.flush()
            os.fsync(out.fileno())
            count += 1
            if count % 10 == 0:
                print(json.dumps({'completed': count, 'model': model, 'id': c['id'], 'status': row['status']}), flush=True)

    with raw.open('a', encoding='utf8') as out:
        for model in MODELS:
            order = list(cases)
            random.Random(911).shuffle(order)
            await asyncio.gather(*(attempt(c, model, out) for c in order))
    save('hardware_end.json', hardware.hardware_block(settings.ollama_base_url))
    save('completion.json', {'records': count, 'planned_records': len(cases) * len(MODELS), 'models': MODELS,
                             'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})


if __name__ == '__main__':
    logging.basicConfig(level=logging.ERROR)
    asyncio.run(main(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
