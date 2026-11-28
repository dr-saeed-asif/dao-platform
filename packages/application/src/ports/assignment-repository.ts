export interface ProposalAssignmentRecord {
  readonly proposalId: string;
  readonly walletAddress: string;
  readonly transactionHash: string;
  readonly assignedAt: Date;
}

export interface AssignmentRepository {
  addMany(records: readonly ProposalAssignmentRecord[]): Promise<void>;
  /** removedAt defaults to the current time; replays pass the event's block time. */
  remove(proposalId: string, walletAddress: string, removedAt?: Date): Promise<void>;
  list(proposalId: string): Promise<readonly ProposalAssignmentRecord[]>;
}
