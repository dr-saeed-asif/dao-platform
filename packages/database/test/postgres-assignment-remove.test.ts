// D29a: PostgresAssignmentRepository.remove takes the unassignment time from the caller.
// Runs without a database: Kysely's DummyDriver compiles the SQL and the log captures it.
import assert from "node:assert/strict";
import test from "node:test";
import {
  DummyDriver,
  Kysely,
  PostgresAdapter,
  PostgresIntrospector,
  PostgresQueryCompiler,
} from "kysely";
import { PostgresAssignmentRepository } from "../src/postgres-assignment.repository.js";
import { PostgresOperationalDatabase } from "../src/postgres-operational-database.js";

function subject() {
  const queries: { sql: string; parameters: readonly unknown[] }[] = [];
  const db = new Kysely<any>({
    dialect: {
      createAdapter: () => new PostgresAdapter(),
      createDriver: () => new DummyDriver(),
      createIntrospector: (k) => new PostgresIntrospector(k),
      createQueryCompiler: () => new PostgresQueryCompiler(),
    },
    log: (event) => {
      if (event.level === "query") queries.push({ sql: event.query.sql, parameters: event.query.parameters });
    },
  });
  const repository = new PostgresAssignmentRepository(new PostgresOperationalDatabase(db as never));
  return { repository, queries };
}

const member = `0x${"ab".repeat(20)}`;

test("remove uses the given removedAt for effective_from and updated_at", async () => {
  const { repository, queries } = subject();
  const at = new Date("2026-07-17T10:02:51.000Z");
  await repository.remove("onchain-7", member, at);
  assert.equal(queries.length, 1);
  assert.match(queries[0]!.sql, /^update "proposal_assignments" set "assigned" = \$1, "latest_evidence_id" = \$2, "effective_from" = \$3, "updated_at" = \$4/);
  assert.deepEqual(queries[0]!.parameters.slice(0, 4), [false, null, at, at]);
});

test("remove without removedAt keeps the current-time behaviour for live unassignments", async () => {
  const { repository, queries } = subject();
  const before = Date.now();
  await repository.remove("onchain-7", member);
  const [, , from, updated] = queries[0]!.parameters as [unknown, unknown, Date, Date];
  assert.ok(from instanceof Date && from.getTime() >= before && from.getTime() <= Date.now());
  assert.equal(updated, from);
});
