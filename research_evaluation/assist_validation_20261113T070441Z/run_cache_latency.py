"""Experiment L: response time with the answer cache off, on (first ask) and on (repeat).

Runs in-process against the real database, Ollama and DAO backend, like the earlier campaign: the
HTTP identity check is bypassed (trusted operator context), everything else is the production path
(assist layer -> planner -> workflow -> output guard -> cache).

Run from the AI server folder so that its .env is loaded, with the server's virtual environment:
  cd E:\\DAO\\cyber-chain-work\\api-ai-server1\\api-ai-server
  python ..\\..\\dao-platform\\research_evaluation\\assist_layer_v1\\run_cache_latency.py --dao <DAO_ID> --proposal <PROPOSAL_ID>

Options: --limit N (questions, default all 10)  --wallets W (default 3)  --flush-redis-db (empties the
Redis database named in REDIS_URL first; use a dedicated database index such as .../14).
Writes latency_raw_v1.jsonl and latency_summary_v1.json next to this file. It creates temporary
conversations in ai.conversations and deletes them at the end.
"""
import argparse, asyncio, hashlib, json, os, platform, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--dao", required=True); parser.add_argument("--proposal", required=True)
parser.add_argument("--questions", default=str(HERE / "questions_latency_v1.json"))
parser.add_argument("--limit", type=int, default=0); parser.add_argument("--wallets", type=int, default=3)
parser.add_argument("--flush-redis-db", action="store_true")
args = parser.parse_args()
sys.path.insert(0, os.getcwd())

from app.model.config.settings import settings                                   # noqa: E402
from app.model.database.pool import create_pool                                   # noqa: E402
from app.model.database.conversations import create_conversation, delete_conversation   # noqa: E402
from app.business.rag.service import RagService                                   # noqa: E402
from app.business.mcp.context import ExecutionContext                             # noqa: E402
from app.business.agents.workflow import MultiAgentWorkflow                       # noqa: E402
from app.business.agents.question_planner import plan_question_batch              # noqa: E402
from app.business.assist.store import get_store, reset_store                      # noqa: E402
from app.presentation.api import assist                                           # noqa: E402
from app.presentation.schemas.rag import AgentAskRequest                          # noqa: E402

RAW = HERE / "latency_raw_v1.jsonl"


def wallet(i):
    return "0x" + f"{0xe0 + i:02x}" * 20                    # synthetic experiment identities, not real wallets


async def ask(pool, rag, phase, wallet_id, conversation_id, question):
    body = AgentAskRequest(question=question, dao_id=args.dao, proposal_id=args.proposal)
    record = {"phase": phase, "wallet": wallet_id, "question": question, "cache_enabled": settings.answer_cache_enabled}
    started = time.perf_counter()
    try:
        context = await assist.before_workflow(pool, body, conversation_id)
        if context.response is not None:
            metrics = context.response.get("metrics", {}) if isinstance(context.response, dict) else {}
            record.update(source="cache" if (metrics.get("cache") or {}).get("hit") else "assist_reply",
                          status=context.response.get("status") if isinstance(context.response, dict) else "completed")
        else:
            plan = await plan_question_batch(rag.ollama, body.question, context=[])
            if plan.needs_clarification:
                record.update(source="planner", status="needs_clarification")
            else:
                result = await MultiAgentWorkflow(ExecutionContext(pool, rag, operator_verified=True)).run(
                    [p.question for p in plan.questions], dao_id=args.dao, proposal_id=args.proposal, top_k=body.top_k,
                    conversation_history=[], question_plan=plan.questions, original_request=question)
                await context.finish(result)
                record.update(source="workflow", status=result.status, stored_key=bool(context.key),
                              answer_chars=len((result.final_response.answer or "") if result.final_response else ""))
    except Exception as exc:                                # noqa: BLE001 - failures stay in the record
        record.update(source="error", status="failed", error=type(exc).__name__)
    record["wall_ms"] = round((time.perf_counter() - started) * 1000, 2)
    with RAW.open("a", encoding="utf8") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{phase:<22} {wallet_id[:8]} {record['source']:<9} {record['status']:<18} {record['wall_ms']:>10.1f} ms  {question[:50]}")
    return record


def describe(rows):
    times = sorted(r["wall_ms"] for r in rows)
    if not times:
        return {"n": 0}
    p95 = times[max(0, -(-95 * len(times) // 100) - 1)]     # nearest rank
    return {"n": len(times), "median_ms": round(statistics.median(times), 1), "p95_ms": round(p95, 1),
            "mean_ms": round(statistics.fmean(times), 1), "min_ms": times[0], "max_ms": times[-1],
            "sources": {s: sum(r["source"] == s for r in rows) for s in sorted({r["source"] for r in rows})},
            "failed": sum(r["status"] == "failed" for r in rows)}


async def main():
    questions = json.loads(Path(args.questions).read_text(encoding="utf8"))
    questions = questions[:args.limit] if args.limit else questions
    if RAW.exists():
        RAW.rename(RAW.with_name(f"latency_raw_v1.{int(time.time())}.previous.jsonl"))   # never overwrite a run
    settings.assistant_rate_limit_per_minute = 0
    settings.answer_cache_ttl_sec = 3600                    # longer than the run, so repeats cannot expire
    reset_store()
    store = get_store(settings.redis_url)
    if args.flush_redis_db and store.backend == "redis":
        await store._client.flushdb()
    pool = create_pool(settings.postgres_url)
    await pool.open(wait=True, timeout=20)
    rag = RagService(pool)
    conversations, rows = [], []
    try:
        for i in range(args.wallets):
            conversation = await create_conversation(pool, args.dao, args.proposal, "cache latency experiment", owner_id=wallet(i))
            conversations.append((conversation.id, wallet(i)))
        first_id, first_wallet = conversations[0]

        settings.answer_cache_enabled = False               # phase A: no cache
        for q in questions:
            rows.append(await ask(pool, rag, "A_cache_off", first_wallet, first_id, q))
        settings.answer_cache_enabled = True                # phase B: cache on, first time each question is asked
        for q in questions:
            rows.append(await ask(pool, rag, "B_cache_on_first", first_wallet, first_id, q))
        for cid, wid in conversations:                      # phase C: every wallet repeats every question, one at a time
            for q in questions:
                rows.append(await ask(pool, rag, "C_repeat_sequential", wid, cid, q))
        burst = await asyncio.gather(*(ask(pool, rag, "D_repeat_concurrent", wid, cid, q)   # phase D: all at once
                                       for cid, wid in conversations for q in questions))
        rows.extend(burst)
    finally:
        for cid, wid in conversations:
            try:
                await delete_conversation(pool, cid, owner_id=wid)
            except Exception:                               # noqa: BLE001
                print("could not delete conversation", cid)
        await pool.close()
        await store.close()

    phases = sorted({r["phase"] for r in rows})
    stored = sum(1 for r in rows if r["phase"] == "B_cache_on_first" and r.get("stored_key") and r["status"] == "completed")
    summary = {
        "experiment": "cache_latency_v1", "run_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scope": {"dao": args.dao, "proposal": args.proposal, "questions": len(questions), "wallets": args.wallets,
                  "questions_sha256": hashlib.sha256(Path(args.questions).read_bytes()).hexdigest()},
        "configuration": {"cache_backend": store.backend, "chat_model": settings.ollama_chat_model,
                          "fast_model": settings.ollama_fast_model, "planner_model": settings.ollama_planner_model,
                          "embed_model": settings.ollama_embed_model, "agent_concurrency": settings.agent_concurrency,
                          "python": platform.python_version(), "machine": platform.machine(), "processor": platform.processor()},
        "phases": {p: describe([r for r in rows if r["phase"] == p]) for p in phases},
        "phase_B_answers_eligible_for_cache": stored,
        "repeat_hit_rate_sequential": [sum(r["source"] == "cache" for r in rows if r["phase"] == "C_repeat_sequential"),
                                       sum(r["phase"] == "C_repeat_sequential" for r in rows)],
        "repeat_hit_rate_concurrent": [sum(r["source"] == "cache" for r in rows if r["phase"] == "D_repeat_concurrent"),
                                       sum(r["phase"] == "D_repeat_concurrent" for r in rows)],
        "notes": ["In-process run: HTTP transport, identity verification and message persistence on a miss are not included.",
                  "Only complete, error-free answers are cached, so a repeat of a failed or partial answer runs the workflow again.",
                  "One machine, one run, uncontrolled load: timings are indicative.",
                  "Phase A and phase B both run the full workflow; their difference is the overhead of the lookup and store.",
                  "With repeat rate r, expected mean time is (1 - r) * mean(B) + r * mean(C)."],
    }
    (HERE / "latency_summary_v1.json").write_text(json.dumps(summary, indent=1), encoding="utf8")
    print(json.dumps(summary["phases"], indent=1))


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
