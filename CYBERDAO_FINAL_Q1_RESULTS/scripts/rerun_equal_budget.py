"""D6 equal time budgets: rerun B2 and B3 with qwen3:4b-instruct.

Every condition now uses the workflow Ollama client's HTTP timeout (connect 5 s, read 300 s)
via adapters.CHAT_HTTP_TIMEOUT, so the shared 200 s per-case deadline is the only binding
limit. Previously B1-B3 had an extra 100 s per-call cap that B4/A* did not.

The existing runners are reused unchanged; this driver only points them at a fresh output
directory and the 4B model. Run from the AI repository root, like the other runners:

    python <dao>/CYBERDAO_FINAL_Q1_RESULTS/scripts/rerun_equal_budget.py B2
    python <dao>/CYBERDAO_FINAL_Q1_RESULTS/scripts/rerun_equal_budget.py B3

B2 reuses the frozen corpus (evidence/source_records.json) and the cached query embeddings,
so retrieval is identical to the original B2 run and only generation can differ.
B3 takes a new exported read-only SQL snapshot and replays the same archived chain snapshot.
"""
import asyncio
import logging
import selectors
import shutil
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
RESULTS = SCRIPTS.parent
OUT = RESULTS / 'equal_budget_d6'
MODEL = 'qwen3:4b-instruct'


async def readable_fingerprints(c):
    """Table fingerprints for the snapshot, limited to tables the AI runtime role may read.

    Since the C5 hardening the AI server connects as a restricted role without SELECT on some
    tables (e.g. answers); one denied query would abort the snapshot transaction. Skipped
    tables are listed, not silently dropped.
    """
    from psycopg import sql
    names = await (await c.execute(
        "SELECT tablename, has_table_privilege(current_user, format('public.%I', tablename), 'SELECT') "
        "FROM pg_tables WHERE schemaname='public' ORDER BY tablename")).fetchall()
    result = {'_not_readable_by_runtime_role': [name for name, ok in names if not ok]}
    for name, ok in names:
        if not ok:
            continue
        query = sql.SQL("SELECT count(*),md5(COALESCE(string_agg(md5(to_jsonb(t)::text),'' ORDER BY md5(to_jsonb(t)::text)),'')) FROM {} t").format(sql.Identifier('public', name))
        n, h = await (await c.execute(query)).fetchone()
        result[name] = {'rows': n, 'aggregate_digest': h}
    return result


def loop():
    return asyncio.SelectorEventLoop(selectors.SelectSelector())


def main(which):
    sys.path.insert(0, str(SCRIPTS))
    logging.basicConfig(level=logging.ERROR)
    if which == 'B2':
        import run
        import frozen_corpus_rag as rag
        out = OUT / 'b2'
        (out / 'evidence').mkdir(parents=True, exist_ok=True)
        (out / 'raw').mkdir(exist_ok=True)
        for name in ('evidence/source_records.json', 'raw/retrieval_cache.json'):
            if not (out / name).exists():
                shutil.copy2(RESULTS / name, out / name)
        run.HERE = rag.HERE = out          # run.save writes configuration/completion under run.HERE
        rag.MODELS = [MODEL]
        asyncio.run(rag.main(), loop_factory=loop)
    elif which == 'B3':
        import run_live_remaining as live
        out = OUT / 'b3'
        (out / 'raw').mkdir(parents=True, exist_ok=True)   # the live runner appends to raw/responses.jsonl
        shutil.copy2(RESULTS / 'static_checks.json', out / 'static_checks.json')
        live.HERE = out
        live.MODELS = [MODEL]
        live.CONDITIONS = ['B3']
        live.fingerprints = readable_fingerprints
        asyncio.run(live.main(), loop_factory=loop)
    else:
        sys.exit('usage: rerun_equal_budget.py B2|B3')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '')
