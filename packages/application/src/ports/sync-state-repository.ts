export interface SyncStateRepository {
  getLastProcessedBlock(indexerName: string): Promise<bigint | null>;
  /**
   * Persist the indexer cursor. `blockHash` is the canonical hash of `blockNumber`
   * when it was processed; the verifier uses it to anchor the checkpoint to the chain.
   */
  setLastProcessedBlock(
    indexerName: string,
    blockNumber: bigint,
    blockHash?: string | null,
  ): Promise<void>;
}
