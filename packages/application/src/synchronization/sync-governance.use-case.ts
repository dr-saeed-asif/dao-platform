import { Proposal, ProposalStatus, ProposalType } from "@dao-platform/domain";
import { AssignmentRepository } from "../ports/assignment-repository.js";
import { ChainTransactionRepository, RecordChainTransactionInput } from "../ports/chain-transaction-repository.js";
import { GovernanceChainEvent, GovernanceChainGateway } from "../ports/governance-chain.gateway.js";
import { GovernanceEventRepository } from "../ports/governance-event-repository.js";
import { ProposalRepository } from "../ports/proposal-repository.js";
import { SyncStateRepository } from "../ports/sync-state-repository.js";
import { TransactionManager } from "../ports/transaction-manager.js";
import { VoteRepository } from "../ports/vote-repository.js";

const INDEXER = "governance-full";
export interface SyncCounts { proposals: number; assignments: number; unassignments: number; votes: number; cancellations: number; finalizations: number }

export class SyncGovernanceUseCase {
  private queue: Promise<unknown> = Promise.resolve();
  constructor(
    private readonly proposals: ProposalRepository,
    private readonly assignments: AssignmentRepository,
    private readonly votes: VoteRepository,
    private readonly transactions: ChainTransactionRepository,
    private readonly state: SyncStateRepository,
    private readonly chain: GovernanceChainGateway,
    private readonly governanceEvents: GovernanceEventRepository,
    private readonly transactionManager: TransactionManager,
    private readonly deploymentBlock: bigint,
    private readonly maxBlockRange: bigint,
    // Index only blocks at least this far below the head. Matching the verifier's
    // finality depth keeps the checkpoint at or below its pin, so SQL and chain
    // describe the same block.
    private readonly confirmations = 0n,
  ) {}

  execute(full = false) {
    const work = this.queue.then(() => this.synchronize(full));
    this.queue = work.catch(() => undefined);
    return work;
  }

  private async synchronize(full: boolean) {
    const head = await this.chain.latestBlockNumber();
    const cursor = full ? null : await this.state.getLastProcessedBlock(INDEXER);
    const fromBlock = cursor === null ? this.deploymentBlock : cursor + 1n;
    if (cursor !== null && cursor > head) throw new Error("Indexer checkpoint is ahead of the chain target.");
    if (this.maxBlockRange < 1n) throw new Error("Indexer range size must be positive.");
    if (this.confirmations < 0n) throw new Error("Indexer confirmations must not be negative.");
    // A cursor between the confirmed target and the head (e.g. written before
    // confirmations were configured) simply waits; the loop below is then empty.
    const latest = head - this.confirmations;
    const counts: SyncCounts = { proposals: 0, assignments: 0, unassignments: 0, votes: 0, cancellations: 0, finalizations: 0 };
    let batches = 0;
    for (let start = fromBlock; start <= latest; start += this.maxBlockRange) {
      const end = min(start + this.maxBlockRange - 1n, latest);
      const endHash = await this.chain.blockHashAt(end);
      const page = await this.chain.findGovernanceEvents(start, end);
      if (!Array.isArray(page)) throw new Error("Invalid governance event page.");
      const unique = new Map<string, GovernanceChainEvent>();
      for (const event of page) {
        const height = BigInt(event.blockNumber);
        if (height < start || height > end) throw new Error("Governance event outside requested range.");
        const previous = unique.get(event.evidenceId);
        if (previous && (previous.blockHash !== event.blockHash ||
            previous.kind !== event.kind || JSON.stringify(previous.eventArgs) !== JSON.stringify(event.eventArgs))) {
          throw new Error("Conflicting duplicate governance event.");
        }
        unique.set(event.evidenceId, event);
      }
      const events = [...unique.values()].sort((a, b) =>
        Number(BigInt(a.blockNumber) - BigInt(b.blockNumber)) || a.logIndex - b.logIndex);
      for (const event of events) {
        await this.governanceEvents.saveGovernanceEvent(event);
      }
      for (const event of events) await this.apply(event, counts);
      await this.state.setLastProcessedBlock(INDEXER, end, await this.confirmedHash(end, endHash));
      batches += 1;
    }
    return { mode: full ? "FULL" : "INCREMENTAL", fromBlock: fromBlock.toString(), toBlock: latest.toString(), batches, indexed: counts, coverage: "scan_progress" as const };
  }

  // The checkpoint hash anchors the cursor for the verifier. It must be the hash the
  // batch was read against: a different hash afterwards means a reorganization.
  private async confirmedHash(block: bigint, before: string) {
    const after = await this.chain.blockHashAt(block);
    if (after.toLowerCase() !== before.toLowerCase()) throw new Error("Chain reorganized while indexing; checkpoint not advanced.");
    return after;
  }

  private async apply(event: GovernanceChainEvent, counts: SyncCounts) {
    if (event.kind === "PROPOSAL_CREATED") {
      let proposal = await this.proposals.findByOnChainId(event.onChainProposalId);
      if (proposal) {
        await this.transactionManager.runInTransaction(async () => {
          const status = proposal!.status === ProposalStatus.Draft || proposal!.status === ProposalStatus.PendingOnChain ? ProposalStatus.Active : proposal!.status;
          await this.proposals.markPublished(proposal!.id, event.onChainProposalId, status, new Date(Math.max(Number(event.blockTimestamp) * 1000, proposal!.updatedAt.getTime())));
          await this.record(event, proposal!.id, 'CREATE_PROPOSAL', event.creatorAddress);
        });
        return;
      }
      proposal = await this.proposals.findDraftByMetadataHash?.(event.metadataHash, event.creatorAddress) ?? null;
      if (proposal) {
        if (proposal.startsAt.getTime() !== event.startsAt * 1000 || proposal.endsAt.getTime() !== event.endsAt * 1000 || proposal.options.length !== event.optionCount || proposal.type !== proposalType(event.proposalType, undefined) || proposal.metadata.metadataURI !== event.metadataURI || String(proposal.metadata.metadataHash).toLowerCase() !== event.metadataHash.toLowerCase()) throw new Error('ProposalCreated does not match the local draft.');
        await this.transactionManager.runInTransaction(async () => {
          const status = proposal!.status === ProposalStatus.Draft || proposal!.status === ProposalStatus.PendingOnChain ? ProposalStatus.Active : proposal!.status;
          await this.proposals.markPublished(proposal!.id, event.onChainProposalId, status, new Date(Math.max(Number(event.blockTimestamp) * 1000, proposal!.updatedAt.getTime())));
          await this.record(event, proposal!.id, 'CREATE_PROPOSAL', event.creatorAddress);
        });
      }
      if (!proposal) {
        const document = decodeMetadata(event.metadataURI);
        const optionLabels = stringArray(document.options, event.optionCount);
        const now = new Date(Number(event.blockTimestamp) * 1000);
        proposal = Proposal.rehydrate({
          id: `onchain-${event.onChainProposalId}`,
          daoId: text(document.daoId, "recovered-dao"),
          creatorAddress: event.creatorAddress,
          title: text(document.title, `On-chain proposal #${event.onChainProposalId}`),
          purpose: text(document.purpose, "Recovered on-chain governance proposal"),
          description: text(document.description, "Recovered from CyberChain governance events."),
          type: proposalType(event.proposalType, document.type),
          optionLabels,
          startsAt: new Date(event.startsAt * 1000),
          endsAt: new Date(event.endsAt * 1000),
          metadata: { ...document, metadataURI: event.metadataURI, metadataHash: event.metadataHash, recoveredFromChain: true },
          status: ProposalStatus.Active,
          onChainId: event.onChainProposalId,
          createdAt: now,
          updatedAt: now,
        });
        await this.transactionManager.runInTransaction(async () => {
          await this.proposals.insert(proposal!, { idempotencyKey: `onchain-${event.onChainProposalId}` });
          await this.record(event, proposal!.id, "CREATE_PROPOSAL", event.creatorAddress);
        });
        counts.proposals += 1;
      }
      return;
    }

    const proposal = await this.proposals.findByOnChainId(event.onChainProposalId);
    if (!proposal) return;
    // Event-derived times come from the event's block, never from the indexing clock, so a
    // full replay reproduces the same timestamps instead of stamping the replay time (D29a).
    const occurredAt = event.kind === "PROPOSAL_FINALIZED" ? null : blockTime(event.blockTimestamp);
    await this.transactionManager.runInTransaction(async () => {
      if (event.kind === "MEMBER_ASSIGNED") {
        await this.assignments.addMany([{ proposalId: proposal.id, walletAddress: event.memberAddress, transactionHash: event.transactionHash, assignedAt: occurredAt! }]);
        await this.record(event, proposal.id, "ASSIGN_MEMBERS", event.memberAddress);
        counts.assignments += 1;
      } else if (event.kind === "MEMBER_UNASSIGNED") {
        await this.assignments.remove(proposal.id, event.memberAddress, occurredAt!);
        await this.record(event, proposal.id, "UNASSIGN_MEMBER", event.memberAddress);
        counts.unassignments += 1;
      } else if (event.kind === "VOTE_CAST") {
        await this.votes.upsert({ proposalId: proposal.id, onChainProposalId: event.onChainProposalId, voterAddress: event.voterAddress, optionIndex: event.optionIndex, transactionHash: event.transactionHash, blockNumber: event.blockNumber, blockHash: event.blockHash, gasUsed: event.gasUsed, confirmedAt: occurredAt! });
        await this.record(event, proposal.id, "CAST_VOTE", event.voterAddress);
        counts.votes += 1;
      } else if (event.kind === "PROPOSAL_CANCELLED") {
        await this.proposals.updateStatus(proposal.id, ProposalStatus.Cancelled, occurredAt!);
        await this.record(event, proposal.id, "CANCEL_PROPOSAL", proposal.creatorAddress.value);
        counts.cancellations += 1;
      } else if (event.kind === "PROPOSAL_FINALIZED") {
        if (!Number.isSafeInteger(event.winningOption) || event.winningOption < 0 ||
            typeof event.tied !== "boolean" ||
            !Number.isSafeInteger(event.totalVotes) || event.totalVotes < 0) {
          throw new Error("Incomplete or invalid proposal finalization event.");
        }
        const finalizedAt = new Date(Number(event.blockTimestamp) * 1000);
        if (!Number.isFinite(finalizedAt.getTime())) throw new Error("Invalid finalization block timestamp.");
        if (this.proposals.recordFinalization) {
          await this.proposals.recordFinalization(proposal.id, event.winningOption,
            event.tied, String(event.totalVotes), finalizedAt);
        } else {
          await this.proposals.updateStatus(proposal.id, ProposalStatus.Closed, finalizedAt);
        }
        await this.record(event, proposal.id, "FINALIZE_PROPOSAL", proposal.creatorAddress.value);
        counts.finalizations += 1;
      }
    });
  }

  private record(event: GovernanceChainEvent, proposalId: string, operation: RecordChainTransactionInput["operation"], walletAddress: string) {
    return this.transactions.record({ transactionHash: event.transactionHash, blockNumber: event.blockNumber, blockHash: event.blockHash, gasUsed: event.gasUsed, status: "CONFIRMED", operation, proposalId, walletAddress, recordedAt: new Date() });
  }
}

/** Block time of an event: lossless decimal Unix seconds, else the event is rejected. */
function blockTime(seconds: string): Date {
  const at = typeof seconds === "string" && /^\d+$/.test(seconds) ? new Date(Number(seconds) * 1000) : new Date(NaN);
  if (!Number.isFinite(at.getTime())) throw new Error("Invalid governance event block timestamp.");
  return at;
}
function decodeMetadata(uri: string): Record<string, unknown> {
  const prefix = "data:application/json;base64,";
  if (!uri.startsWith(prefix)) return {};
  try { const value = JSON.parse(Buffer.from(uri.slice(prefix.length), "base64").toString("utf8")); return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}; } catch { return {}; }
}
function text(value: unknown, fallback: string) { return typeof value === "string" && value.trim() ? value.trim() : fallback; }
function stringArray(value: unknown, count: number) { const items = Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && Boolean(item.trim())).map((item) => item.trim()) : []; return items.length === count ? items : Array.from({ length: count }, (_, index) => `Option ${index + 1}`); }
function proposalType(code: number, metadataType: unknown): ProposalType { const values: Record<number, ProposalType> = { 0: ProposalType.Standard, 1: ProposalType.Treasury, 2: ProposalType.ParameterChange, 3: ProposalType.Membership, 255: ProposalType.Other }; return values[code] ?? (Object.values(ProposalType).includes(metadataType as ProposalType) ? metadataType as ProposalType : ProposalType.Other); }
function min(a: bigint, b: bigint) { return a < b ? a : b; }
