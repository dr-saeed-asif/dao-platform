import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { Proposal } from "@dao-platform/domain";
import {
  GovernanceChainEvent,
  GovernanceEventRepository,
  ProposalRepository,
  StoredGovernanceEvent,
  SyncGovernanceUseCase,
} from "../src/index.js";

const proposalCreated: GovernanceChainEvent = {
  evidenceId: `event:1212:0x${"11".repeat(20)}:0x${"22".repeat(32)}:0`,
  chainId: "1212",
  contractAddress: `0x${"11".repeat(20)}`,
  eventName: "ProposalCreated",
  transactionHash: `0x${"22".repeat(32)}`,
  transactionIndex: 2,
  logIndex: 0,
  blockNumber: "100",
  blockHash: `0x${"33".repeat(32)}`,
  blockTimestamp: "1785542400",
  transactionSender: `0x${"44".repeat(20)}`,
  eventArgs: {
    proposalId: "7",
    creator: `0x${"44".repeat(20)}`,
    proposalType: "0",
    metadataHash: `0x${"55".repeat(32)}`,
    metadataURI: "",
    optionCount: "2",
    startsAt: "1785542400",
    endsAt: "1786147200",
  },
  rawTopics: [`0x${"66".repeat(32)}`],
  rawData: "0x",
  ingestionTimestamp: "2026-09-30T00:00:00.000Z",
  gasUsed: "100000",
  status: "CONFIRMED",
  kind: "PROPOSAL_CREATED",
  onChainProposalId: "7",
  creatorAddress: `0x${"44".repeat(20)}`,
  proposalType: 0,
  metadataHash: `0x${"55".repeat(32)}`,
  metadataURI: "",
  optionCount: 2,
  startsAt: 1785542400,
  endsAt: 1786147200,
};

function createSubject(persistenceError?: Error, scenario?: {
  latest: bigint;
  range: bigint;
  read: (start: bigint, end: bigint) => Promise<GovernanceChainEvent[]>;
  hashAt?: (block: bigint, readCount: number) => string;
  confirmations?: bigint;
}) {
  const calls: string[] = [];
  const saved: GovernanceChainEvent[] = [];
  const proposalsByChainId = new Map<string, Proposal>();
  const chainEvent = { ...proposalCreated } as Extract<GovernanceChainEvent, { kind: "PROPOSAL_CREATED" }>;
  let draft: Proposal | null = null;
  let checkpoint: bigint | null = null;
  let checkpointHash: string | null | undefined;
  const hashReads: bigint[] = [];
  const hashOf = (block: bigint) => `0x${block.toString(16).padStart(64, "0")}`;
  let recordedTransactions = 0;
  const finalizations: unknown[][] = [];
  const statusUpdates: unknown[][] = [];
  const assignmentsAdded: unknown[] = [];
  const assignmentsRemoved: unknown[][] = [];
  const votesUpserted: { confirmedAt: Date }[] = [];

  const proposals: ProposalRepository = {
    async findById() { return null; },
    async findByOnChainId(id) { return proposalsByChainId.get(id) ?? null; },
    async findDraftByMetadataHash() { return draft; },
    async findByIdempotencyKey() { return null; },
    async list() { return []; },
    async insert(proposal) {
      calls.push("project");
      proposalsByChainId.set(proposal.onChainId!, proposal);
    },
    async markPublished(_id, onChainId) {
      calls.push("reconcile");
      if (draft) proposalsByChainId.set(onChainId, draft);
    },
    async updateStatus(...args) { statusUpdates.push(args); },
    async recordFinalization(...args) { finalizations.push(args); },
  };
  const governanceEvents: GovernanceEventRepository = {
    async saveGovernanceEvent(event) {
      calls.push("persist");
      if (persistenceError) throw persistenceError;
      saved.push(event as GovernanceChainEvent);
    },
    async findGovernanceEventByEvidenceId(): Promise<StoredGovernanceEvent | null> {
      return null;
    },
    async listGovernanceEvents(): Promise<readonly StoredGovernanceEvent[]> {
      return [];
    },
    async eventExists() { return false; },
  };
  const subject = new SyncGovernanceUseCase(
    proposals,
    {
      async addMany(records) { assignmentsAdded.push(...records); },
      async remove(...args) { assignmentsRemoved.push(args); },
      async list() { return []; },
    },
    {
      async findByProposalAndVoter() { return null; },
      async upsert(vote) { votesUpserted.push(vote); },
      async list() { return []; },
    },
    {
      async record() { recordedTransactions += 1; },
      async listForProposal() { return []; },
    },
    {
      async getLastProcessedBlock() { return checkpoint; },
      async setLastProcessedBlock(_name, block, hash) {
        calls.push("checkpoint");
        checkpoint = block;
        checkpointHash = hash;
      },
    },
    {
      async latestBlockNumber() { return scenario?.latest ?? 100n; },
      async blockHashAt(block) {
        hashReads.push(block);
        return scenario?.hashAt ? scenario.hashAt(block, hashReads.filter((b) => b === block).length) : hashOf(block);
      },
      async findGovernanceEvents(start, end) { return scenario ? scenario.read(start, end) : [chainEvent]; },
      async prepareCreateProposal() { throw new Error("Not used."); },
      async publishProposal() { throw new Error("Not used."); },
      async assignMembers() { throw new Error("Not used."); },
      async unassignMember() { throw new Error("Not used."); },
      async prepareVote() { throw new Error("Not used."); },
      async getConfirmedVote() { throw new Error("Not used."); },
      async findConfirmedVotes() { throw new Error("Not used."); },
      async cancelProposal() { throw new Error("Not used."); },
      async finalizeProposal() { throw new Error("Not used."); },
    },
    governanceEvents,
    { async runInTransaction<T>(work: () => Promise<T>) { return work(); } },
    100n,
    scenario?.range ?? 1000n,
    scenario?.confirmations ?? 0n,
  );

  return {
    subject,
    calls,
    saved,
    finalizations,
    statusUpdates,
    assignmentsAdded,
    assignmentsRemoved,
    votesUpserted,
    checkpoint: () => checkpoint,
    checkpointHash: () => checkpointHash,
    hashReads,
    hashOf,
    proposal: () => proposalsByChainId.get("7"),
    chainEvent,
    useProjectionAsDraft() {
      draft = proposalsByChainId.get("7") ?? null;
      proposalsByChainId.clear();
    },
    recordedTransactions: () => recordedTransactions,
  };
}

describe("SyncGovernanceUseCase", () => {
  it("persists evidence before retaining the existing SQLite projection", async () => {
    const fixture = createSubject();

    const result = await fixture.subject.execute();

    assert.deepEqual(fixture.calls, ["persist", "project", "checkpoint"]);
    assert.deepEqual(fixture.saved[0], proposalCreated);
    assert.equal(fixture.proposal()?.onChainId, "7");
    assert.equal(fixture.recordedTransactions(), 1);
    assert.equal(fixture.checkpoint(), 100n);
    assert.equal(result.indexed.proposals, 1);
  });

  it("surfaces persistence failure without projection or checkpoint", async () => {
    const failure = new Error("PostgreSQL unavailable");
    const fixture = createSubject(failure);

    await assert.rejects(fixture.subject.execute(), failure);

    assert.deepEqual(fixture.calls, ["persist"]);
    assert.equal(fixture.proposal(), undefined);
    assert.equal(fixture.recordedTransactions(), 0);
    assert.equal(fixture.checkpoint(), null);
  });

  it("treats an existing on-chain projection as idempotent during full replay", async () => {
    const fixture = createSubject();
    await fixture.subject.execute();
    Object.assign(fixture.chainEvent, { startsAt: fixture.chainEvent.startsAt + 60 });

    const result = await fixture.subject.execute(true);

    assert.equal(result.mode, "FULL");
    assert.equal(result.indexed.proposals, 0);
    assert.equal(fixture.proposal()?.onChainId, "7");
    assert.equal(fixture.calls.filter((call) => call === "reconcile").length, 1);
    assert.equal(fixture.recordedTransactions(), 2);
  });

  it("links a manifest-matched draft when the backend signer is the chain creator", async () => {
    const fixture = createSubject();
    await fixture.subject.execute();
    fixture.useProjectionAsDraft();
    Object.assign(fixture.chainEvent, { creatorAddress: `0x${"77".repeat(20)}` });

    const result = await fixture.subject.execute(true);

    assert.equal(result.mode, "FULL");
    assert.equal(fixture.proposal()?.id, "onchain-7");
  });
});


const finalized: GovernanceChainEvent = {
  ...proposalCreated, evidenceId: "final", eventName: "ProposalFinalized",
  kind: "PROPOSAL_FINALIZED", onChainProposalId: "7", logIndex: 1,
  winningOption: 0, tied: false, totalVotes: 0,
};

it("orders out-of-order events, deduplicates them, and preserves a zero winner and false tie", async () => {
  const fixture = createSubject(undefined, { latest: 100n, range: 1n,
    read: async () => [finalized, proposalCreated, finalized] });
  const result = await fixture.subject.execute(true);
  assert.equal(result.indexed.finalizations, 1);
  assert.equal(result.coverage, "scan_progress");
  assert.deepEqual(fixture.saved.map(e => e.kind), ["PROPOSAL_CREATED", "PROPOSAL_FINALIZED"]);
  assert.deepEqual(fixture.finalizations, [["onchain-7", 0, false, "0", new Date(1785542400000)]]);
  assert.equal(fixture.checkpoint(), 100n);
});

it("rejects incomplete finalization without advancing the checkpoint or inventing a result", async () => {
  const fixture = createSubject(undefined, { latest: 101n, range: 1n, read: async start =>
    start === 100n ? [proposalCreated] : [{ ...finalized, blockNumber: "101", tied: undefined } as unknown as GovernanceChainEvent] });
  await assert.rejects(fixture.subject.execute(true), /Incomplete or invalid proposal finalization/);
  assert.equal(fixture.checkpoint(), 100n);
  assert.deepEqual(fixture.finalizations, []);
});

it("resumes at the first failed page and reports only scan progress for an empty page", async () => {
  let interrupted = true;
  const requests: bigint[] = [];
  const fixture = createSubject(undefined, { latest: 102n, range: 1n, read: async start => {
    requests.push(start);
    if (start === 101n && interrupted) throw new Error("timeout");
    return start === 100n ? [proposalCreated] : [];
  }});
  await assert.rejects(fixture.subject.execute(true), /timeout/);
  assert.equal(fixture.checkpoint(), 100n);
  interrupted = false;
  const result = await fixture.subject.execute(false);
  assert.deepEqual(requests, [100n, 101n, 101n, 102n]);
  assert.equal(fixture.checkpoint(), 102n);
  assert.equal(result.coverage, "scan_progress");
});

it("rejects an event outside its requested page and does not skip the range", async () => {
  const fixture = createSubject(undefined, { latest: 100n, range: 1n,
    read: async () => [{ ...proposalCreated, blockNumber: "101" }] });
  await assert.rejects(fixture.subject.execute(true), /outside requested range/);
  assert.equal(fixture.checkpoint(), null);
});

it("an omitted event in a successful empty page is classified only as scan progress", async () => {
  const fixture = createSubject(undefined, { latest: 100n, range: 1n, read: async () => [] });
  const result = await fixture.subject.execute(true);
  assert.equal(result.indexed.proposals, 0);
  assert.equal(result.coverage, "scan_progress");
  assert.equal(fixture.checkpoint(), 100n);
});

it("stores the canonical hash of the checkpointed block with every checkpoint", async () => {
  const fixture = createSubject(undefined, { latest: 102n, range: 2n, read: async () => [] });
  await fixture.subject.execute(true);
  assert.equal(fixture.checkpoint(), 102n);
  assert.equal(fixture.checkpointHash(), fixture.hashOf(102n));
  // Each batch end is read before and after its scan: batches end at 101 and 102.
  assert.deepEqual(fixture.hashReads, [101n, 101n, 102n, 102n]);
});

it("does not advance the checkpoint when the batch-end hash changes during the scan", async () => {
  const fixture = createSubject(undefined, { latest: 101n, range: 1n, read: async () => [],
    hashAt: (block, readCount) => block === 101n && readCount > 1 ? `0x${"ee".repeat(32)}` : `0x${block.toString(16).padStart(64, "0")}` });
  await assert.rejects(fixture.subject.execute(true), /reorganized/);
  assert.equal(fixture.checkpoint(), 100n);
  assert.equal(fixture.checkpointHash(), fixture.hashOf(100n));
});

it("indexes only up to head - confirmations and checkpoints that block with its hash", async () => {
  const reads: [bigint, bigint][] = [];
  const fixture = createSubject(undefined, { latest: 112n, range: 1000n, confirmations: 12n,
    read: async (start, end) => { reads.push([start, end]); return []; } });
  const result = await fixture.subject.execute(true);
  assert.deepEqual(reads, [[100n, 100n]]);
  assert.equal(result.toBlock, "100");
  assert.equal(fixture.checkpoint(), 100n);
  assert.equal(fixture.checkpointHash(), fixture.hashOf(100n));
});

it("waits without error while the cursor sits between head - confirmations and the head", async () => {
  const scenario = { latest: 122n, range: 1000n, confirmations: 12n, read: async () => [] as GovernanceChainEvent[] };
  const fixture = createSubject(undefined, scenario);
  await fixture.subject.execute(true);
  assert.equal(fixture.checkpoint(), 110n);
  scenario.latest = 115n;                           // head 115 -> target 103, cursor 110 is inside the window
  const result = await fixture.subject.execute(false);
  assert.equal(result.batches, 0);
  assert.equal(fixture.checkpoint(), 110n);
  scenario.latest = 100n;                           // cursor beyond the chain head itself is still an error
  await assert.rejects(fixture.subject.execute(false), /ahead of the chain/);
});

it("full replay backfills winner and tie for a proposal finalized before recordFinalization was used", async () => {
  // Before commit e0a35f6 finalization only updated the status, leaving winning_option/tied NULL.
  // Incremental sync never revisits those events; a full replay must fill them from the chain.
  const fixture = createSubject(undefined, { latest: 100n, range: 1n, read: async () => [proposalCreated, finalized] });
  await fixture.subject.execute(true);
  assert.deepEqual(fixture.finalizations.at(-1), ["onchain-7", 0, false, "0", new Date(1785542400000)]);
  const before = fixture.finalizations.length;
  await fixture.subject.execute(true);
  assert.equal(fixture.finalizations.length, before + 1);
  assert.deepEqual(fixture.finalizations.at(-1), ["onchain-7", 0, false, "0", new Date(1785542400000)]);
});

// D29a: every event-derived time comes from the event's block, not from the replay clock.
const member = `0x${"88".repeat(20)}`;
const eventAt = (seconds: string, extra: Record<string, unknown>) =>
  ({ ...proposalCreated, blockNumber: "100", blockTimestamp: seconds, ...extra }) as unknown as GovernanceChainEvent;
const assigned = eventAt("1785542500", { evidenceId: "assign", eventName: "MemberAssigned", kind: "MEMBER_ASSIGNED", onChainProposalId: "7", memberAddress: member, logIndex: 1 });
const unassigned = eventAt("1785542600", { evidenceId: "unassign", eventName: "MemberUnassigned", kind: "MEMBER_UNASSIGNED", onChainProposalId: "7", memberAddress: member, logIndex: 2 });
const voted = eventAt("1785542700", { evidenceId: "vote", eventName: "VoteCast", kind: "VOTE_CAST", onChainProposalId: "7", voterAddress: member, optionIndex: 1, logIndex: 3 });
const cancelled = eventAt("1785542800", { evidenceId: "cancel", eventName: "ProposalCancelled", kind: "PROPOSAL_CANCELLED", onChainProposalId: "7", logIndex: 4 });

it("takes assignment, unassignment, vote and cancellation times from each event's block, not the replay clock", async () => {
  const fixture = createSubject(undefined, { latest: 100n, range: 1n, read: async () => [proposalCreated, assigned, unassigned, voted, cancelled] });
  const replayStarted = Date.now();
  await fixture.subject.execute(true);
  assert.deepEqual(fixture.assignmentsAdded.map((r) => (r as { assignedAt: Date }).assignedAt), [new Date(1785542500000)]);
  assert.deepEqual(fixture.assignmentsRemoved, [["onchain-7", member, new Date(1785542600000)]]);
  assert.deepEqual(fixture.votesUpserted.map((v) => v.confirmedAt), [new Date(1785542700000)]);
  assert.deepEqual(fixture.statusUpdates, [["onchain-7", "CANCELLED", new Date(1785542800000)]]);
  for (const at of [...fixture.statusUpdates.map((u) => u[2] as Date), ...fixture.votesUpserted.map((v) => v.confirmedAt)])
    assert.ok(at.getTime() < replayStarted, "no event time may come from the replay clock");
});

it("a second full replay reproduces the same cancellation time", async () => {
  const fixture = createSubject(undefined, { latest: 100n, range: 1n, read: async () => [proposalCreated, cancelled] });
  await fixture.subject.execute(true);
  await new Promise((r) => setTimeout(r, 5));
  await fixture.subject.execute(true);
  assert.equal(fixture.statusUpdates.length, 2);
  assert.deepEqual(fixture.statusUpdates[0], fixture.statusUpdates[1]);
});

it("rejects an event with an invalid block timestamp without advancing the checkpoint", async () => {
  for (const bad of ["", "abc", "1.5", "-1"]) {
    const fixture = createSubject(undefined, { latest: 101n, range: 1n,
      read: async (start) => start === 100n ? [proposalCreated] : [{ ...cancelled, blockNumber: "101", blockTimestamp: bad } as GovernanceChainEvent] });
    await assert.rejects(fixture.subject.execute(true), /Invalid governance event block timestamp/, `blockTimestamp ${JSON.stringify(bad)}`);
    assert.equal(fixture.checkpoint(), 100n);
    assert.deepEqual(fixture.statusUpdates, []);
  }
});
