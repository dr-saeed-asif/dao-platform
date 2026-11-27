"""Experiment C: does the evidence-keyed answer cache ever serve an answer after the evidence changed?

Each scenario stores an answer, changes one thing, and looks the question up again. The expected
outcome (hit or miss) is declared in SCENARIOS before the run. Production code under test:
evidence_fingerprint (real SQL), cache_key, AnswerCache, RedisStore / MemoryStore.

Real run (throwaway PostgreSQL + Redis; see README.md):
  python run_cache_correctness.py --postgres-url postgresql://postgres:exp@127.0.0.1:55432/postgres ^
                                  --redis-url redis://127.0.0.1:6379/15
Harness self-check without any service (NOT evidence; writes *_SIMULATED files):
  python run_cache_correctness.py --simulate

The script refuses to run against a database that already has a public.proposals table.
"""
import argparse, asyncio, csv, hashlib, json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--postgres-url"); parser.add_argument("--redis-url")
parser.add_argument("--ai-path", default=str(HERE.parents[2] / "api-ai-server1" / "api-ai-server"))
parser.add_argument("--simulate", action="store_true")
args = parser.parse_args()
AI = Path(args.ai_path).resolve()
sys.path.insert(0, str(AI))
from app.business.assist.answer_cache import (AnswerCache, cache_key, is_cacheable_question,   # noqa: E402
                                              is_cacheable_result)
from app.business.assist.store import MemoryStore, RedisStore                                 # noqa: E402
from app.model.database import evidence_fingerprint as fp_module                              # noqa: E402

DAO, P1, P2 = "exp-dao", "exp-proposal-1", "exp-proposal-2"
MODELS = ("chat-model", "fast-model", "planner-model", "embed-model")
SCHEMA = """
CREATE TABLE public.proposals (id text PRIMARY KEY, dao_id text, title text, purpose text, description text,
    status text, starts_at timestamptz, ends_at timestamptz, total_votes integer);
CREATE TABLE public.votes (id serial PRIMARY KEY, proposal_id text, option_index integer);
CREATE TABLE public.proposal_assignments (id serial PRIMARY KEY, proposal_id text, assigned boolean);
CREATE TABLE public.artefacts (id serial PRIMARY KEY, evidence_id text, computed_hash text,
    verification_status text, lifecycle_state text);
CREATE TABLE public.proposal_artefacts (proposal_id text, evidence_id text);
"""
TABLES = ["proposal_artefacts", "artefacts", "proposal_assignments", "votes", "proposals"]


def seed_state():
    def proposal(n):
        return {"title": f"Proposal {n}", "purpose": "Purpose", "description": "Description", "status": "ACTIVE",
                "starts_at": "2026-01-01T00:00:00+00:00", "ends_at": "2026-12-31T00:00:00+00:00", "total_votes": 3,
                "votes": [0, 0, 1], "assignments": [True, True, True, True],
                "artefacts": [{"evidence_id": f"ev-{n}-1", "computed_hash": "aa" * 32,
                               "verification_status": "VERIFIED", "lifecycle_state": "LINKED"}]}
    return {P1: proposal(1), P2: proposal(2)}


class SimBackend:
    """In-memory stand-in used only by --simulate to check the harness logic."""
    name = "simulated"

    async def start(self): self.state = seed_state()
    async def reset(self): self.state = seed_state()
    async def stop(self): pass

    def pool(self):
        backend = self

        class Cursor:
            async def __aenter__(s): return s
            async def __aexit__(s, *a): return False
            async def execute(s, query, params): s.pid = params[0]
            async def fetchone(s):
                p = backend.state.get(s.pid)
                if not p:
                    return None
                counts = {}
                for o in p["votes"]:
                    counts[o] = counts.get(o, 0) + 1
                return (p["status"], p["total_votes"], p["starts_at"], p["ends_at"],
                        hashlib.md5("\x1f".join([p["title"], p["purpose"], p["description"]]).encode()).hexdigest(),
                        ",".join(f"{o}:{n}" for o, n in sorted(counts.items())),
                        sum(p["assignments"]), len(p["assignments"]),
                        ",".join(f"{a['computed_hash']}:{a['verification_status']}:{a['lifecycle_state']}" for a in p["artefacts"]))

        class Conn(Cursor):
            def cursor(s): return Cursor()

        class Pool:
            def connection(s, timeout=3): return Conn()
        return Pool()

    async def add_vote(self, pid, option): self.state[pid]["votes"].append(option)
    async def remove_vote(self, pid): self.state[pid]["votes"].pop()
    async def move_vote(self, pid, src, dst):
        v = self.state[pid]["votes"]; v[v.index(src)] = dst
    async def add_assignment(self, pid): self.state[pid]["assignments"].append(True)
    async def deactivate_assignment(self, pid):
        a = self.state[pid]["assignments"]; a[a.index(True)] = False
    async def set_proposal(self, pid, field, value): self.state[pid][field] = value
    async def set_artefact(self, pid, field, value): self.state[pid]["artefacts"][0][field] = value
    async def link_artefact(self, pid):
        self.state[pid]["artefacts"].append({"evidence_id": "ev-new", "computed_hash": "bb" * 32,
                                             "verification_status": "VERIFIED", "lifecycle_state": "LINKED"})
    async def unlink_artefact(self, pid): self.state[pid]["artefacts"].pop()


class SqlBackend:
    """Real PostgreSQL. Runs the production fingerprint query unchanged."""
    name = "postgresql"

    def __init__(self, url): self.url = url

    async def start(self):
        from psycopg_pool import AsyncConnectionPool
        self._pool = AsyncConnectionPool(conninfo=self.url, min_size=1, max_size=2, open=False)
        await self._pool.open(wait=True, timeout=10)
        async with self._pool.connection() as conn:
            exists = await (await conn.execute("SELECT to_regclass('public.proposals')")).fetchone()
            if exists[0] is not None:
                raise SystemExit("REFUSED: this database already has public.proposals. Use an empty throwaway database.")
            await conn.execute(SCHEMA)
        await self.reset()

    async def _exec(self, sql, params=()):
        async with self._pool.connection() as conn:
            await conn.execute(sql, params)

    async def reset(self):
        await self._exec("TRUNCATE " + ", ".join("public." + t for t in TABLES) + " RESTART IDENTITY")
        for pid, p in seed_state().items():
            await self._exec("INSERT INTO public.proposals VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                             (pid, DAO, p["title"], p["purpose"], p["description"], p["status"],
                              p["starts_at"], p["ends_at"], p["total_votes"]))
            for o in p["votes"]:
                await self._exec("INSERT INTO public.votes (proposal_id, option_index) VALUES (%s,%s)", (pid, o))
            for a in p["assignments"]:
                await self._exec("INSERT INTO public.proposal_assignments (proposal_id, assigned) VALUES (%s,%s)", (pid, a))
            for a in p["artefacts"]:
                await self._exec("INSERT INTO public.artefacts (evidence_id, computed_hash, verification_status, lifecycle_state) "
                                 "VALUES (%s,%s,%s,%s)", (a["evidence_id"], a["computed_hash"], a["verification_status"], a["lifecycle_state"]))
                await self._exec("INSERT INTO public.proposal_artefacts VALUES (%s,%s)", (pid, a["evidence_id"]))

    async def stop(self):
        await self._exec("DROP TABLE " + ", ".join("public." + t for t in TABLES))
        await self._pool.close()

    def pool(self): return self._pool
    async def add_vote(self, pid, option):
        await self._exec("INSERT INTO public.votes (proposal_id, option_index) VALUES (%s,%s)", (pid, option))
    async def remove_vote(self, pid):
        await self._exec("DELETE FROM public.votes WHERE id = (SELECT max(id) FROM public.votes WHERE proposal_id = %s)", (pid,))
    async def move_vote(self, pid, src, dst):
        await self._exec("UPDATE public.votes SET option_index = %s WHERE id = (SELECT min(id) FROM public.votes "
                         "WHERE proposal_id = %s AND option_index = %s)", (dst, pid, src))
    async def add_assignment(self, pid):
        await self._exec("INSERT INTO public.proposal_assignments (proposal_id, assigned) VALUES (%s, TRUE)", (pid,))
    async def deactivate_assignment(self, pid):
        await self._exec("UPDATE public.proposal_assignments SET assigned = FALSE WHERE id = (SELECT min(id) FROM "
                         "public.proposal_assignments WHERE proposal_id = %s AND assigned)", (pid,))
    async def set_proposal(self, pid, field, value):
        assert field in {"title", "purpose", "description", "status", "starts_at", "ends_at", "total_votes"}
        await self._exec(f"UPDATE public.proposals SET {field} = %s WHERE id = %s", (value, pid))
    async def set_artefact(self, pid, field, value):
        assert field in {"computed_hash", "verification_status", "lifecycle_state"}
        await self._exec(f"UPDATE public.artefacts SET {field} = %s WHERE evidence_id IN "
                         "(SELECT evidence_id FROM public.proposal_artefacts WHERE proposal_id = %s)", (value, pid))
    async def link_artefact(self, pid):
        await self._exec("INSERT INTO public.artefacts (evidence_id, computed_hash, verification_status, lifecycle_state) "
                         "VALUES ('ev-new', %s, 'VERIFIED', 'LINKED')", ("bb" * 32,))
        await self._exec("INSERT INTO public.proposal_artefacts VALUES (%s, 'ev-new')", (pid,))
    async def unlink_artefact(self, pid):
        await self._exec("DELETE FROM public.proposal_artefacts WHERE proposal_id = %s", (pid,))


Q = "How many votes were cast?"
# id, description, change applied after the answer is stored, expected outcome of the second lookup
SCENARIOS = [
    ("C01", "No change (control)", None, "hit"),
    ("C02", "Same question, different case/spacing/punctuation", ("ask", "  how many VOTES were cast "), "hit"),
    ("C03", "New vote", ("add_vote", P1, 1), "miss"),
    ("C04", "Vote moved to another option (count unchanged)", ("move_vote", P1, 0, 1), "miss"),
    ("C05", "Vote removed", ("remove_vote", P1), "miss"),
    ("C06", "Member assigned", ("add_assignment", P1), "miss"),
    ("C07", "Member unassigned", ("deactivate_assignment", P1), "miss"),
    ("C08", "Proposal status changed", ("set_proposal", P1, "status", "FINALIZED"), "miss"),
    ("C09", "Stored vote total changed", ("set_proposal", P1, "total_votes", 4), "miss"),
    ("C10", "Voting end time changed", ("set_proposal", P1, "ends_at", "2027-01-31T00:00:00+00:00"), "miss"),
    ("C11", "Proposal description edited", ("set_proposal", P1, "description", "Edited description"), "miss"),
    ("C12", "Proposal title edited", ("set_proposal", P1, "title", "Edited title"), "miss"),
    ("C13", "Document bytes changed (hash differs)", ("set_artefact", P1, "computed_hash", "cc" * 32), "miss"),
    ("C14", "Document verification status changed", ("set_artefact", P1, "verification_status", "FAILED"), "miss"),
    ("C15", "Document lifecycle state changed", ("set_artefact", P1, "lifecycle_state", "REVOKED"), "miss"),
    ("C16", "New document linked", ("link_artefact", P1), "miss"),
    ("C17", "Document unlinked", ("unlink_artefact", P1), "miss"),
    ("C18", "Change in a different proposal only", ("add_vote", P2, 0), "hit"),
    ("C19", "Same question asked for a different proposal", ("scope", P2), "miss"),
    ("C20", "Different question, same proposal", ("ask", "How many members are assigned?"), "miss"),
    ("C21", "Model configuration changed", ("models", ("other-chat",) + MODELS[1:]), "miss"),
    ("C22", "Retrieval depth changed", ("top_k", 8), "miss"),
    ("C23", "Entry older than its lifetime (TTL 2 s, wait 3 s)", ("wait", 3), "miss"),
    ("C24", "Vote added and removed again (state restored)", ("add_remove", P1), "hit"),
    ("C25", "Follow-up question is never stored", ("uncacheable_question", "What about the budget?"), "not_stored"),
    ("C26", "Failed run is never stored", ("uncacheable_result", "failed"), "not_stored"),
    ("C27", "Partial failure is never stored", ("uncacheable_result", "partial_failure"), "not_stored"),
    ("C28", "Cache server unreachable: no error, treated as miss", ("broken_store",), "miss"),
]


def answer(status="completed", text="Three votes were cast [G1]."):
    row = {"question_id": "q1", "question": Q, "agent": "governance", "status": "completed" if status == "completed" else "failed",
           "answer": text, "errors": [] if status == "completed" else ["timeout"]}
    return {"status": status, "results": [row], "final_response": dict(row), "metrics": {}, "trace": []}


async def key_for(pool, question=Q, proposal=P1, models=MODELS, top_k=4):
    fingerprint = await fp_module.evidence_fingerprint(pool, DAO, proposal)
    if fingerprint is None:
        raise RuntimeError("fingerprint could not be computed")
    return cache_key(dao_id=DAO, proposal_id=proposal, questions=[question], top_k=top_k, models=models,
                     fingerprint=fingerprint), fingerprint


class Unreachable:
    async def get(self, key): raise ConnectionError()
    async def set(self, key, value, ex=None): raise ConnectionError()
    async def aclose(self): pass


async def run_scenario(backend, store, sid, description, change, expected):
    await backend.reset()
    pool = backend.pool()
    cache = AnswerCache(store, ttl_sec=2 if change and change[0] == "wait" else 120)
    row = {"id": sid, "scenario": description, "expected": expected, "observed": None, "pass": False, "note": ""}
    try:
        kind = change[0] if change else None
        if kind == "uncacheable_question":
            row["observed"] = "not_stored" if not is_cacheable_question([change[1]]) else "stored"
        elif kind == "uncacheable_result":
            key, _ = await key_for(pool, question=f"{Q} [{sid}]")
            stored = await cache.put(key, answer(change[1]))
            row["observed"] = "not_stored" if (not stored and await cache.get(key) is None and
                                               not is_cacheable_result(answer(change[1]))) else "stored"
        elif kind == "broken_store":
            broken = AnswerCache(RedisStore(Unreachable()), ttl_sec=120)
            key, _ = await key_for(pool)
            await broken.put(key, answer())
            row["observed"] = "miss" if await broken.get(key) is None else "hit"
        else:
            question = f"{Q} [{sid}]"                       # unique per scenario: no cross-scenario reuse
            key0, fp0 = await key_for(pool, question=question)
            assert await cache.put(key0, answer()), "precondition: store failed"
            assert await cache.get(key0) is not None, "precondition: immediate lookup failed"
            lookup = dict(question=question)
            if kind == "ask":
                lookup["question"] = change[1] if sid != "C02" else f"  {Q.upper()}   [{sid}] "
            elif kind == "scope": lookup["proposal"] = change[1]
            elif kind == "models": lookup["models"] = change[1]
            elif kind == "top_k": lookup["top_k"] = change[1]
            elif kind == "wait": await asyncio.sleep(change[1])
            elif kind == "add_remove":
                await backend.add_vote(change[1], 1); await backend.remove_vote(change[1])
            elif kind is not None:
                await getattr(backend, kind)(*change[1:])
            key1, fp1 = await key_for(pool, **lookup)
            hit = await cache.get(key1)
            row["observed"] = "hit" if hit is not None else "miss"
            row["note"] = f"fingerprint_changed={fp0 != fp1}; key_changed={key0 != key1}"
    except Exception as exc:                                # noqa: BLE001
        row["observed"], row["note"] = "error", f"{type(exc).__name__}: {exc}"
    row["pass"] = row["observed"] == expected
    return row


async def main():
    if args.simulate:
        backend, store, store_name = SimBackend(), MemoryStore(), "memory (simulated run)"
    else:
        if not args.postgres_url:
            raise SystemExit("Give --postgres-url (throwaway database) or --simulate.")
        backend = SqlBackend(args.postgres_url)
        if args.redis_url:
            import redis.asyncio as redis_asyncio
            client = redis_asyncio.from_url(args.redis_url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2)
            await client.ping()
            store, store_name = RedisStore(client), "redis"
        else:
            store, store_name = MemoryStore(), "memory"
    await backend.start()
    rows = []
    try:
        for scenario in SCENARIOS:
            rows.append(await run_scenario(backend, store, *scenario))
            print(f"{rows[-1]['id']} {'PASS' if rows[-1]['pass'] else 'FAIL'}  expected={rows[-1]['expected']:<10} "
                  f"observed={rows[-1]['observed']:<10} {rows[-1]['scenario']}")
    finally:
        await backend.stop()
        await store.close()
    stale = [r for r in rows if r["expected"] in ("miss", "not_stored") and r["observed"] in ("hit", "stored")]
    lost = [r for r in rows if r["expected"] == "hit" and r["observed"] != "hit"]
    suffix = "_SIMULATED" if args.simulate else ""
    summary = {
        "experiment": "cache_correctness_v1", "simulated_not_evidence": bool(args.simulate),
        "run_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "database_backend": backend.name, "cache_backend": store_name,
        "code_sha256": {name: hashlib.sha256((AI / path).read_bytes()).hexdigest() for name, path in {
            "evidence_fingerprint.py": "app/model/database/evidence_fingerprint.py",
            "answer_cache.py": "app/business/assist/answer_cache.py",
            "store.py": "app/business/assist/store.py"}.items()},
        "scenarios": len(rows), "matched_expectation": sum(r["pass"] for r in rows),
        "stale_answers_served": len(stale), "valid_entries_lost": len(lost),
        "stale_ids": [r["id"] for r in stale], "lost_ids": [r["id"] for r in lost],
        "errors": [r["id"] for r in rows if r["observed"] == "error"],
        "scope_note": "Tests the cache layer with a stub answer on a synthetic schema that has the columns the "
                      "fingerprint query reads. No language model, no HTTP endpoint, no chain. A chain change "
                      "that the indexer has not stored cannot be detected by the fingerprint and is not tested.",
    }
    with (HERE / f"cache_correctness_results_v1{suffix}.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (HERE / f"cache_correctness_summary_v1{suffix}.json").write_text(json.dumps(summary, indent=1), encoding="utf8")
    print(json.dumps({k: summary[k] for k in ("simulated_not_evidence", "scenarios", "matched_expectation",
                                              "stale_answers_served", "valid_entries_lost", "errors")}))


if __name__ == "__main__":
    if sys.platform == "win32":                             # psycopg async needs a selector loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
