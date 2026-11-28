import { Test } from '@nestjs/testing';
import {
  FastifyAdapter,
  type NestFastifyApplication,
} from '@nestjs/platform-fastify';
import { ConfigService } from '@nestjs/config';
import { Interface, type JsonFragment } from 'ethers';
import {
  CYBER_DAO_GOVERNANCE_READ_ABI,
  CYBER_DAO_GOVERNANCE_WRITE_ABI,
} from '@dao-platform/blockchain-cyberchain';
import { BlockchainVerificationService } from '../blockchain-verification.service';
import { BlockchainVerificationController } from '../blockchain-verification.controller';

const contract = '0x' + '11'.repeat(20),
  creator = '0x' + '22'.repeat(20),
  hash = '0x' + '33'.repeat(32),
  blockHash = '0x' + '44'.repeat(32),
  metadata = '0x' + '55'.repeat(32);
const abi = new Interface([
  ...(CYBER_DAO_GOVERNANCE_WRITE_ABI as unknown as JsonFragment[]),
  ...CYBER_DAO_GOVERNANCE_READ_ABI,
]);
const p = {
  id: 'p',
  dao_id: 'dao',
  on_chain_id: '28',
  chain_id: '1212',
  contract_address: contract,
  starts_at: new Date(1000 * 1000),
  ends_at: new Date(2000 * 1000),
  status: 'VOTING_CLOSED',
  metadata_hash: metadata,
  metadata_uri: 'ipfs://verified',
  finalized_at: null,
  total_votes: '0',
};
const config = new ConfigService({
  CYBERCHAIN_CHAIN_ID: '1212',
  GOVERNANCE_CONTRACT_ADDRESS: contract,
  GOVERNANCE_DEPLOYMENT_BLOCK: '1',
  AI_SERVER_TOKEN: 'test-operator-token',
});
function fixture(
  overrides: Record<string, unknown> = {},
  hasStoredEvent = true,
  checkpoint: unknown = {
    processed_block_number: '100',
    processed_block_hash: blockHash,
  },
  cfg: ConfigService = config,
) {
  const encoded = abi.encodeEventLog(abi.getEvent('ProposalCreated')!, [
    '28',
    creator,
    0,
    metadata,
    'ipfs://verified',
    2,
    1000,
    2000,
  ]);
  const args = {
    proposalId: '28',
    creator,
    proposalType: '0',
    metadataHash: metadata,
    metadataURI: 'ipfs://verified',
    optionCount: '2',
    startsAt: '1000',
    endsAt: '2000',
  };
  const stored = {
    event_name: 'ProposalCreated',
    evidence_id: 'e1',
    transaction_hash: hash,
    log_index: '0',
    block_number: '1',
    block_hash: blockHash,
    event_args: args,
  };
  const db: any = {
    transaction: jest.fn(() => {
      const builder: any = {
        setIsolationLevel: jest.fn(() => builder),
        setAccessMode: jest.fn(() => builder),
        execute: (fn: (trx: any) => unknown) => fn(db),
      };
      return builder;
    }),
    selectFrom: jest.fn((table: string) => {
      const q: any = {
        selectAll: () => q,
        where: jest.fn(() => q),
        executeTakeFirst: async () =>
          table === 'indexer_checkpoints' ? checkpoint : { ...p, ...overrides },
        execute: async () =>
          table === 'votes' ||
          (table === 'governance_events' && !hasStoredEvent)
            ? []
            : [stored],
      };
      return q;
    }),
  };
  const service = new BlockchainVerificationService(
    { database: db } as any,
    cfg,
  );
  const rpc = jest
    .spyOn(service as any, 'rpc')
    .mockImplementation(async (...a: any[]) => {
      const [method, params] = a;
      if (method === 'eth_chainId') return '0x4bc';
      if (method === 'eth_blockNumber') return '0x64';
      if (method === 'eth_getBlockByNumber')
        return { hash: blockHash, number: '0x64', timestamp: '0xbb8' };
      if (method === 'eth_getLogs')
        return [
          {
            ...encoded,
            transactionHash: hash,
            logIndex: '0x0',
            blockNumber: '0x1',
            blockHash,
          },
        ];
      if (method === 'eth_getTransactionReceipt')
        return { status: '0x1', to: contract, blockNumber: '0x1', blockHash };
      if (method === 'eth_getTransactionByHash')
        return { to: contract, from: creator };
      if (method === 'eth_call') {
        const parsed = abi.parseTransaction({ data: params[0].data })!;
        const values =
          parsed.name === 'getProposal'
            ? [
                [
                  metadata,
                  'ipfs://verified',
                  1000,
                  2000,
                  2,
                  0,
                  1,
                  0,
                  0,
                  false,
                  false,
                  false,
                ],
              ]
            : parsed.name === 'proposalState'
              ? [2]
              : [0];
        return abi.encodeFunctionResult(parsed.name, values);
      }
      throw new Error('Unexpected RPC method ' + method);
    });
  return { service, rpc, db };
}
describe('Read-only blockchain verification', () => {
  it('leaves an unknown SQL status unverified rather than inventing a mismatch', async () => {
    const { service } = fixture({ status: 'UNKNOWN' });
    const result = await service.verify('p');
    expect(
      result.comparisons.find((c) => c.field === 'voting_status'),
    ).toMatchObject({ status: 'unverified', database: 'UNKNOWN' });
    expect(result.status).toBe('unverified');
  });
  it('does not compare missing event totals beyond a lagging checkpoint', async () => {
    const { service } = fixture({}, false, {
      processed_block_number: '0',
      processed_block_hash: null,
    });
    const result = await service.verify('p');
    expect(result.status).toBe('unverified');
    expect(
      result.comparisons.some(
        (c) =>
          c.field === 'governance_events.count' && c.status === 'mismatched',
      ),
    ).toBe(false);
  });

  it.each([
    ['DRAFT', 'unverified'],
    ['PENDING', 'unverified'],
    ['PENDING_ON_CHAIN', 'unverified'],
    ['ACTIVE', 'verified'],
    ['VOTING_OPEN', 'verified'],
    ['VOTING_CLOSED', 'verified'],
    ['CLOSED', 'verified'],
    ['FINALIZED', 'verified'],
    ['CANCELLED', 'verified'],
    ['FAILED', 'unverified'],
    ['EXECUTED', 'unverified'],
    ['toString', 'unverified'],
  ])('handles database status %s explicitly', async (status, expected) => {
    const { service, rpc } = fixture({ status });
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) => {
      if (
        status === 'CANCELLED' &&
        args[0] === 'eth_call' &&
        abi.parseTransaction({ data: args[1][0].data })?.name ===
          'proposalState'
      )
        return abi.encodeFunctionResult('proposalState', [3]);
      return original(...args);
    });
    expect(
      (await service.verify('p')).comparisons.find(
        (c) => c.field === 'voting_status',
      )?.status,
    ).toBe(expected);
  });
  it.each([
    [999, 0],
    [1000, 1],
    [1999, 1],
    [2000, 2],
  ])('uses pinned clock %s for stored ACTIVE', async (clock, state) => {
    const { service, rpc } = fixture({ status: 'ACTIVE' });
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) => {
      if (args[0] === 'eth_getBlockByNumber')
        return {
          hash: blockHash,
          number: '0x64',
          timestamp: '0x' + clock.toString(16),
        };
      if (
        args[0] === 'eth_call' &&
        abi.parseTransaction({ data: args[1][0].data })?.name ===
          'proposalState'
      )
        return abi.encodeFunctionResult('proposalState', [state]);
      return original(...args);
    });
    expect(
      (await service.verify('p')).comparisons.find(
        (c) => c.field === 'voting_status',
      )?.status,
    ).toBe('verified');
  });
  it('retains a genuine state mismatch', async () => {
    const { service } = fixture({ status: 'CANCELLED' });
    const result = await service.verify('p');
    expect(result.status).toBe('mismatched');
    expect(
      result.comparisons.find((c) => c.field === 'voting_status')?.status,
    ).toBe('mismatched');
  });
  it.each([
    [null, 'missing'],
    [{ processed_block_number: '99', processed_block_hash: null }, 'lagging'],
    [
      { processed_block_number: '100', processed_block_hash: blockHash },
      'current',
    ],
    [{ processed_block_number: '101', processed_block_hash: null }, 'ahead'],
    [{ processed_block_number: '-1', processed_block_hash: null }, 'invalid'],
    [{ processed_block_number: '1.5', processed_block_hash: null }, 'invalid'],
    [
      { processed_block_number: 'garbage', processed_block_hash: null },
      'invalid',
    ],
    [
      {
        processed_block_number: '100',
        processed_block_hash: '0x' + '99'.repeat(32),
      },
      'invalid',
    ],
  ])('reports checkpoint %j as %s', async (checkpoint, expected) => {
    const { service, db } = fixture({}, true, checkpoint);
    const result = await service.verify('p');
    expect(result.indexer_checkpoint?.status).toBe(expected);
    expect(result.status).toBe(
      expected === 'current' ? 'verified' : 'unverified',
    );
    const query = db.selectFrom.mock.results[1].value;
    expect(query.where).toHaveBeenCalledWith('chain_id', '=', '1212');
    expect(query.where).toHaveBeenCalledWith('contract_address', '=', contract);
    expect(query.where).toHaveBeenCalledWith(
      'indexer_name',
      '=',
      'governance-full',
    );
    expect(query.where).toHaveBeenCalledWith('indexer_version', '=', 'v1');
  });
  it('does not suppress genuine excess SQL assignments when checkpoint lags', async () => {
    const { service, rpc } = fixture({}, true, {
      processed_block_number: '99',
      processed_block_hash: null,
    });
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) => {
      const response = await original(...args);
      if (
        args[0] !== 'eth_call' ||
        abi.parseTransaction({ data: args[1][0].data })?.name !== 'getProposal'
      )
        return response;
      const data = abi
        .decodeFunctionResult('getProposal', response)[0]
        .toArray();
      data[6] = 0;
      return abi.encodeFunctionResult('getProposal', [data]);
    });
    expect((await service.verify('p')).status).toBe('mismatched');
  });
  it('labels only an exactly event-explained count deficit as indexing lag', async () => {
    const { service, rpc } = fixture({}, true, {
      processed_block_number: '99',
      processed_block_hash: null,
    });
    const original = rpc.getMockImplementation()!;
    const vote = abi.encodeEventLog(abi.getEvent('VoteCast')!, [
      '28',
      creator,
      0,
    ]);
    rpc.mockImplementation(async (...args: any[]) => {
      const response = await original(...args);
      if (args[0] === 'eth_getLogs')
        return [
          ...response,
          {
            ...vote,
            transactionHash: hash,
            logIndex: '0x1',
            blockNumber: '0x64',
            blockHash,
          },
        ];
      if (args[0] !== 'eth_call') return response;
      const name = abi.parseTransaction({ data: args[1][0].data })?.name;
      if (name === 'getProposal') {
        const data = abi.decodeFunctionResult(name, response)[0].toArray();
        data[7] = 1;
        return abi.encodeFunctionResult(name, [data]);
      }
      if (name === 'optionVoteCount')
        return abi.encodeFunctionResult(name, [
          Number(abi.parseTransaction({ data: args[1][0].data })!.args[1]) === 0
            ? 1
            : 0,
        ]);
      return response;
    });
    const result = await service.verify('p');
    expect(result.status).toBe('unverified');
    for (const field of [
      'public.votes.count',
      'public.proposals.total_votes',
      'option_0_vote_count',
    ]) {
      expect(result.comparisons.find((c) => c.field === field)).toMatchObject({
        status: 'unverified',
        reason: expect.stringContaining('Exact count difference'),
      });
    }
  });
  it('marks a missing indexed event mismatched within current checkpoint coverage', async () => {
    const { service } = fixture({}, false);
    expect((await service.verify('p')).status).toBe('mismatched');
  });
  it.each(['timeout', 'missing', 'partial', 'wrong-height', 'checkpoint-rpc'])(
    'handles %s RPC failure without claiming verification',
    async (mode) => {
      const { service, rpc } = fixture(
        {},
        true,
        mode === 'checkpoint-rpc'
          ? { processed_block_number: '99', processed_block_hash: blockHash }
          : undefined,
      );
      const original = rpc.getMockImplementation()!;
      rpc.mockImplementation(async (...args: any[]) => {
        if (mode === 'timeout') throw new Error('RPC timeout');
        if (
          mode === 'checkpoint-rpc' &&
          args[0] === 'eth_getBlockByNumber' &&
          args[1][0] !== '0x64'
        )
          throw new Error('RPC timeout');
        if (mode === 'wrong-height' && args[0] === 'eth_getBlockByNumber')
          return { hash: blockHash, number: '0x63' };
        if (
          args[0] === 'eth_call' &&
          (mode === 'missing' || mode === 'partial')
        )
          return mode === 'missing' ? null : '0x00';
        return original(...args);
      });
      const result = await service.verify('p');
      expect(result.status).toBe(
        mode === 'checkpoint-rpc' ? 'unverified' : 'unavailable',
      );
      if (mode === 'checkpoint-rpc')
        expect(result.indexer_checkpoint?.status).toBe('unavailable');
    },
  );
  it('rejects a reverted transaction receipt as mismatched', async () => {
    const { service, rpc } = fixture();
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) =>
      args[0] === 'eth_getTransactionReceipt'
        ? { status: '0x0', to: contract, blockNumber: '0x1', blockHash }
        : original(...args),
    );
    const result = await service.verify('p');
    expect(result.status).toBe('mismatched');
    expect(result.transactions[0].status).toBe('mismatched');
  });
  it('shows a chain-only event with its evidence without assuming why it is missing from the database', async () => {
    const { service } = fixture({}, false, null);
    const result = await service.verify('p', 'dao');
    expect(result.comparisons).toContainEqual(
      expect.objectContaining({
        field: `governance_event:${hash}:0`,
        database: null,
        blockchain: expect.objectContaining({
          name: 'ProposalCreated',
          transaction_hash: hash,
        }),
        status: 'unverified',
      }),
    );
  });

  it('pins a block, reuses the deployed ABI and verifies proposal, votes, events and receipts', async () => {
    const { service, rpc } = fixture(),
      result = await service.verify('p', 'dao');
    expect(result.status).toBe('verified');
    expect(result.block_number).toBe('100');
    expect(result.events).toHaveLength(1);
    expect(result.transactions[0].status).toBe('verified');
    expect(result.comparisons.every((c) => c.status === 'verified')).toBe(true);
    expect(
      rpc.mock.calls
        .filter((c) => c[0] === 'eth_call')
        .every((c) => (c[1] as any[])[1] === '0x64'),
    ).toBe(true);
    expect(rpc.mock.calls.every((c) => !String(c[0]).includes('send'))).toBe(
      true,
    );
  });
  it('reports database mismatches rather than altering data', async () => {
    const { service } = fixture({ metadata_hash: '0x' + '66'.repeat(32) });
    const result = await service.verify('p');
    expect(result.status).toBe('mismatched');
    expect(
      result.comparisons.find((c) => c.field === 'metadata_hash')?.status,
    ).toBe('mismatched');
  });
  it('maps finalized records to closed while independently checking finalization', async () => {
    const { service, rpc } = fixture({
      status: 'FINALIZED',
      finalized_at: new Date(2000 * 1000),
      winning_option: '0',
      tied: false,
    });
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) => {
      const [method, params] = args;
      const response = await original(...args);
      if (method !== 'eth_call') return response;
      const call = abi.parseTransaction({ data: params[0].data });
      if (call?.name !== 'getProposal') return response;
      const proposal = abi
        .decodeFunctionResult('getProposal', response)[0]
        .toArray();
      proposal[10] = true;
      return abi.encodeFunctionResult('getProposal', [proposal]);
    });
    const result = await service.verify('p');
    expect(result.status).toBe('verified');
    expect(
      result.comparisons.find((c) => c.field === 'voting_status'),
    ).toMatchObject({
      database: 'Closed',
      blockchain: 'Closed',
      status: 'verified',
    });
    expect(
      result.comparisons.find((c) => c.field === 'finalized'),
    ).toMatchObject({
      database: true,
      blockchain: true,
      status: 'verified',
    });
  });
  it('reports RPC failure without fabricated blockchain facts', async () => {
    const { service, rpc } = fixture();
    rpc.mockRejectedValue(new Error('RPC down'));
    const result = await service.verify('p');
    expect(result.status).toBe('unavailable');
    expect(result.proposal).toBeUndefined();
  });
  it('does not verify unpublished proposals', async () => {
    const { service, rpc } = fixture({ on_chain_id: null });
    expect((await service.verify('p')).status).toBe('unverified');
    expect(rpc).not.toHaveBeenCalled();
  });
  it('rejects an unauthorized DAO before any RPC access', async () => {
    const { service, rpc } = fixture();
    await expect(service.verify('p', 'other-dao')).rejects.toThrow('outside');
    expect(rpc).not.toHaveBeenCalled();
  });
  it('detects chain reorganization and withdraws verification', async () => {
    const { service, rpc } = fixture();
    const original = rpc.getMockImplementation()!;
    let blocks = 0;
    rpc.mockImplementation(async (...args: any[]) =>
      args[0] === 'eth_getBlockByNumber' && ++blocks > 1
        ? { hash: '0x' + '77'.repeat(32) }
        : original(...args),
    );
    const result = await service.verify('p');
    expect(result.status).toBe('unverified');
    expect(result.errors.join(' ')).toContain('reorganization');
  });
  it('marks a missing receipt unavailable rather than mismatched', async () => {
    const { service, rpc } = fixture();
    const original = rpc.getMockImplementation()!;
    rpc.mockImplementation(async (...args: any[]) =>
      args[0] === 'eth_getTransactionReceipt' ? null : original(...args),
    );
    const result = await service.verify('p');
    expect(result.status).toBe('unavailable');
    expect(result.transactions[0].status).toBe('unavailable');
  });
  it('does not infer a missing stored vote total', async () => {
    const { service } = fixture({ total_votes: null });
    expect((await service.verify('p')).status).toBe('unverified');
  });
  it('protects the internal endpoint with the server token', async () => {
    const { service } = fixture();
    const controller = new BlockchainVerificationController(service, config);
    expect(() => controller.verify('p', 'dao', 'Bearer attacker')).toThrow(
      'authentication',
    );
    await expect(
      controller.verify('p', 'dao', 'Bearer test-operator-token'),
    ).resolves.toHaveProperty('status', 'verified');
  });
});

describe('Verification HTTP integration with isolated SQL/RPC fixtures', () => {
  let app: NestFastifyApplication;
  beforeAll(async () => {
    const { service } = fixture();
    const module = await Test.createTestingModule({
      controllers: [BlockchainVerificationController],
      providers: [
        { provide: BlockchainVerificationService, useValue: service },
        { provide: ConfigService, useValue: config },
      ],
    }).compile();
    app = module.createNestApplication<NestFastifyApplication>(
      new FastifyAdapter(),
      { logger: false },
    );
    await app.init();
    await app.getHttpAdapter().getInstance().ready();
  });
  afterAll(async () => {
    await app.close();
  });
  it.each([
    [undefined, 'dao', 401],
    ['Bearer test-operator-token', 'other', 403],
    ['Bearer test-operator-token', 'dao', 200],
  ])(
    'enforces server token and DAO scope',
    async (authorization, dao, status) => {
      const result = await app.inject({
        method: 'GET',
        url: `/ai/internal/proposals/p/verification?dao_id=${dao}`,
        headers: authorization ? { authorization } : {},
      });
      expect(result.statusCode).toBe(status);
      if (status === 200)
        expect(JSON.parse(result.body)).toMatchObject({
          status: 'verified',
          indexer_checkpoint: { status: 'current' },
        });
    },
  );
});

describe('Bounded historical scan', () => {
  function scan(
    failed?: 'timeout' | 'missing' | 'wrong-range',
    target = 2_001_001,
  ) {
    const { service, rpc } = fixture({}, true, {
      processed_block_number: String(target),
      processed_block_hash: blockHash,
    });
    const original = rpc.getMockImplementation()!;
    const pin = '0x' + target.toString(16);
    rpc.mockImplementation(async (...args: any[]) => {
      const [method, params] = args;
      if (method === 'eth_blockNumber') return pin;
      if (method === 'eth_getBlockByNumber')
        return { hash: blockHash, number: pin, timestamp: '0xbb8' };
      if (method === 'eth_getLogs') {
        const first = BigInt(params[0].fromBlock) === 1n;
        if (first) {
          const batch = await original(...args);
          return [...batch, ...batch];
        }
        if (BigInt(params[0].fromBlock) === 1001n) {
          if (failed === 'timeout') throw new Error('timeout');
          if (failed === 'missing') return undefined;
          if (failed === 'wrong-range') return original(...args);
        }
        return [];
      }
      return original(...args);
    });
    return service.verify('p');
  }

  it('verifies a history beyond the former cap and deduplicates returned logs', async () => {
    const result = await scan();
    expect(result.status).toBe('verified');
    expect(result.events).toHaveLength(1);
    expect(result.event_scan).toMatchObject({
      status: 'complete',
      completed_ranges: 2002,
      scanned_through: '2001001',
    });
  });

  it.each(['timeout', 'missing', 'wrong-range'] as const)(
    'retains only contiguous progress when a page is %s',
    async (failure) => {
      const result = await scan(failure, 3000);
      expect(result.status).toBe('unavailable');
      expect(result.event_scan).toMatchObject({
        status: 'unavailable',
        completed_ranges: 1,
        scanned_through: '1000',
        next_block: '1001',
      });
      expect(
        result.comparisons.find((c) => c.field === 'governance_events.count'),
      ).toBeUndefined();
    },
  );

  it('reports a bounded partial scan beyond the page budget', async () => {
    const result = await scan(undefined, 5_000_001);
    expect(result.status).toBe('unverified');
    expect(result.event_scan).toMatchObject({
      status: 'partial',
      completed_ranges: 5000,
      scanned_through: '5000000',
      next_block: '5000001',
    });
  });
});

describe('Freshness observability boundary', () => {
  it('cannot distinguish a coherently stale view from identical healthy RPC inputs', async () => {
    const healthy = fixture();
    const staleScenario = fixture();
    const first = await healthy.service.verify('p');
    const second = await staleScenario.service.verify('p');
    expect(first.status).toBe('verified');
    expect(second.status).toBe(first.status);
    expect(second.block_number).toBe(first.block_number);
    expect(second.block_hash).toBe(first.block_hash);
    expect(staleScenario.rpc.mock.calls).toEqual(healthy.rpc.mock.calls);
  });
});

describe('Finality depth, checkpoint pin and operator pin', () => {
  const hashAt = (n: bigint | number) =>
    '0x' + BigInt(n).toString(16).padStart(64, '0');
  function pinned({
    head,
    depth = 0,
    checkpoint,
    anchored = true,
  }: {
    head: number;
    depth?: number;
    checkpoint: number | null;
    anchored?: boolean;
  }) {
    const cfg = new ConfigService({
      CYBERCHAIN_CHAIN_ID: '1212',
      GOVERNANCE_CONTRACT_ADDRESS: contract,
      GOVERNANCE_DEPLOYMENT_BLOCK: '1',
      VERIFIER_FINALITY_DEPTH: String(depth),
    });
    const f = fixture(
      {},
      true,
      checkpoint == null
        ? null
        : {
            processed_block_number: String(checkpoint),
            processed_block_hash: anchored ? hashAt(checkpoint) : null,
          },
      cfg,
    );
    const original = f.rpc.getMockImplementation()!;
    f.rpc.mockImplementation(async (...args: any[]) => {
      const [method, params] = args;
      if (method === 'eth_blockNumber') return '0x' + head.toString(16);
      if (method === 'eth_getBlockByNumber') {
        const n = BigInt(params[0]);
        if (n > BigInt(head)) return null;
        return { hash: hashAt(n), number: params[0], timestamp: '0xbb8' };
      }
      return original(...args);
    });
    const callBlocks = () =>
      f.rpc.mock.calls
        .filter((c) => c[0] === 'eth_call')
        .map((c) => BigInt((c[1] as any[])[1]));
    const logTargets = () =>
      f.rpc.mock.calls
        .filter((c) => c[0] === 'eth_getLogs')
        .map((c) => Number(BigInt((c[1] as any[])[0].toBlock)));
    return { ...f, callBlocks, logTargets };
  }

  it('pins head - depth when finality depth > 0 and never reads state at head', async () => {
    const { service, callBlocks, logTargets } = pinned({
      head: 112,
      depth: 12,
      checkpoint: 100,
    });
    const result = await service.verify('p');
    expect(result).toMatchObject({
      status: 'verified',
      block_number: '100',
      block_hash: hashAt(100),
      head_block_number: '112',
      finality_depth: 12,
      pin_source: 'finalized_head',
      staleness_blocks: '12',
      indexer_checkpoint: { status: 'current', lag_blocks: '0' },
    });
    expect(callBlocks().length).toBeGreaterThan(0);
    expect(callBlocks().every((b) => b === 100n)).toBe(true);
    expect(Math.max(...logTargets())).toBe(100);
  });

  it('pins to an anchored checkpoint that is behind head - depth', async () => {
    const { service, callBlocks, logTargets } = pinned({
      head: 150,
      depth: 5,
      checkpoint: 100,
    });
    const result = await service.verify('p');
    expect(result).toMatchObject({
      status: 'verified',
      block_number: '100',
      pin_source: 'indexer_checkpoint',
      staleness_blocks: '50',
      indexer_checkpoint: { status: 'current', processed_block_number: '100' },
    });
    expect(callBlocks().every((b) => b === 100n)).toBe(true);
    expect(Math.max(...logTargets())).toBe(100);
  });

  it('does not let an unanchored checkpoint choose the pin', async () => {
    const { service } = pinned({
      head: 150,
      checkpoint: 100,
      anchored: false,
    });
    const result = await service.verify('p');
    expect(result).toMatchObject({
      block_number: '150',
      pin_source: 'finalized_head',
      staleness_blocks: '0',
      indexer_checkpoint: { status: 'lagging', lag_blocks: '50' },
    });
    expect(result.status).not.toBe('verified');
  });

  it('pins head - depth and reports SQL ahead when the checkpoint is past it', async () => {
    const { service, callBlocks } = pinned({
      head: 150,
      depth: 30,
      checkpoint: 140,
    });
    const result = await service.verify('p');
    expect(result).toMatchObject({
      status: 'unverified',
      block_number: '120',
      pin_source: 'finalized_head',
      staleness_blocks: '30',
      indexer_checkpoint: { status: 'ahead', lag_blocks: '-20' },
    });
    expect(callBlocks().every((b) => b === 120n)).toBe(true);
  });

  it('honours a fixed operator pin', async () => {
    const { service, callBlocks } = pinned({
      head: 150,
      depth: 10,
      checkpoint: 100,
    });
    const result = await service.verify('p', 'dao', { pinBlock: '100' });
    expect(result).toMatchObject({
      status: 'verified',
      block_number: '100',
      block_hash: hashAt(100),
      pin_source: 'operator',
      staleness_blocks: '50',
      indexer_checkpoint: { status: 'current' },
    });
    expect(callBlocks().every((b) => b === 100n)).toBe(true);
  });

  it('refuses an operator pin beyond head - depth without reading state', async () => {
    const { service, callBlocks } = pinned({
      head: 150,
      depth: 10,
      checkpoint: 100,
    });
    const result = await service.verify('p', 'dao', { pinBlock: '141' });
    expect(result.status).toBe('unverified');
    expect(result.block_number).toBeUndefined();
    expect(result.errors.join(' ')).toContain('beyond the finalized head');
    expect(callBlocks()).toHaveLength(0);
  });

  it('rejects a malformed operator pin before any SQL or RPC access', async () => {
    const { service, rpc, db } = pinned({ head: 150, checkpoint: 100 });
    await expect(
      service.verify('p', 'dao', { pinBlock: '0x10' }),
    ).rejects.toThrow('pin_block');
    expect(db.transaction).not.toHaveBeenCalled();
    expect(rpc).not.toHaveBeenCalled();
  });

  it('reads checkpoint, proposal, assignments and votes in one REPEATABLE READ transaction before RPC', async () => {
    const { service, rpc, db } = pinned({ head: 150, checkpoint: 100 });
    await service.verify('p');
    expect(db.transaction).toHaveBeenCalledTimes(1);
    const builder = db.transaction.mock.results[0].value;
    expect(builder.setIsolationLevel).toHaveBeenCalledWith('repeatable read');
    expect(builder.setAccessMode).toHaveBeenCalledWith('read only');
    const tables = db.selectFrom.mock.calls.map((c: any[]) => c[0]);
    expect(tables).toEqual(
      expect.arrayContaining([
        'proposals',
        'indexer_checkpoints',
        'votes',
        'proposal_assignments',
      ]),
    );
    const lastSql = Math.max(...db.selectFrom.mock.invocationCallOrder);
    expect(lastSql).toBeLessThan(Math.min(...rpc.mock.invocationCallOrder));
  });

  it('passes pin_block from the internal endpoint to the verifier', async () => {
    const { service } = pinned({ head: 150, depth: 10, checkpoint: 100 });
    const spy = jest.spyOn(service, 'verify');
    const controller = new BlockchainVerificationController(service, config);
    await expect(
      controller.verify('p', 'dao', 'Bearer test-operator-token', '100'),
    ).resolves.toMatchObject({ pin_source: 'operator', block_number: '100' });
    expect(spy).toHaveBeenCalledWith('p', 'dao', { pinBlock: '100' });
  });
});

describe('Provider freshness against a reference RPC (D8)', () => {
  const withReference = (extra: Record<string, string> = {}) =>
    new ConfigService({
      CYBERCHAIN_CHAIN_ID: '1212',
      GOVERNANCE_CONTRACT_ADDRESS: contract,
      GOVERNANCE_DEPLOYMENT_BLOCK: '1',
      CYBERCHAIN_REFERENCE_RPC_URL: 'http://reference.invalid',
      ...extra,
    });
  function referenced(
    reference: (method: string, params: any[]) => Promise<any>,
    extra?: Record<string, string>,
  ) {
    const f = fixture({}, true, undefined, withReference(extra));
    const spy = jest
      .spyOn(f.service as any, 'referenceRpc')
      .mockImplementation(async (...a: any[]) => reference(a[0], a[1]));
    return { ...f, reference: spy };
  }
  const honest = async (method: string) => {
    if (method === 'eth_chainId') return '0x4bc';
    if (method === 'eth_blockNumber') return '0x64';
    if (method === 'eth_getBlockByNumber')
      return { hash: blockHash, number: '0x64', timestamp: '0xbb8' };
    throw new Error('Unexpected reference method ' + method);
  };

  it('changes nothing when no reference provider is configured', async () => {
    const { service } = fixture();
    const result = await service.verify('p');
    expect(result.status).toBe('verified');
    expect(result.provider_freshness?.status).toBe('not_configured');
    expect(
      result.comparisons.some((c) => c.field === 'provider_freshness'),
    ).toBe(false);
  });

  it('verifies when the reference agrees on head and pinned hash', async () => {
    const { service, reference } = referenced(honest);
    const result = await service.verify('p');
    expect(result.status).toBe('verified');
    expect(result.provider_freshness).toMatchObject({
      status: 'fresh',
      lag_blocks: '0',
      pinned_hash_matches: true,
    });
    expect(reference.mock.calls.map((c) => c[0])).toEqual([
      'eth_chainId',
      'eth_blockNumber',
      'eth_getBlockByNumber',
    ]);
  });

  it('returns unverified for a coherently stale primary (reference head 10 blocks ahead)', async () => {
    const { service } = referenced(async (method, params) =>
      method === 'eth_blockNumber' ? '0x6e' : honest(method),
    );
    const result = await service.verify('p');
    expect(result.status).toBe('unverified');
    expect(result.provider_freshness).toMatchObject({
      status: 'stale',
      primary_head: '100',
      reference_head: '110',
      lag_blocks: '10',
      max_lag_blocks: 3,
    });
    expect(
      result.comparisons.find((c) => c.field === 'provider_freshness'),
    ).toMatchObject({ status: 'unverified' });
  });

  it('tolerates lag within the configured threshold', async () => {
    const { service } = referenced(
      async (method) =>
        method === 'eth_blockNumber' ? '0x6e' : honest(method),
      { VERIFIER_MAX_PROVIDER_LAG_BLOCKS: '10' },
    );
    expect((await service.verify('p')).provider_freshness?.status).toBe(
      'fresh',
    );
  });

  it.each([
    [
      'hash_mismatch',
      async (method: string) =>
        method === 'eth_getBlockByNumber'
          ? { hash: '0x' + '99'.repeat(32), number: '0x64' }
          : honest(method),
    ],
    [
      'chain_mismatch',
      async (method: string) =>
        method === 'eth_chainId' ? '0x1' : honest(method),
    ],
    [
      'unavailable',
      async () => {
        throw new Error('reference down');
      },
    ],
  ])('blocks a verified outcome on %s', async (status, reference) => {
    const { service } = referenced(reference);
    const result = await service.verify('p');
    expect(result.provider_freshness?.status).toBe(status);
    expect(result.status).toBe('unverified');
  });
});

describe('Incremental event scan from a stored anchor (D28)', () => {
  const fs = require('node:fs') as typeof import('node:fs');
  const os = require('node:os') as typeof import('node:os');
  const path = require('node:path') as typeof import('node:path');
  const hashAt = (n: bigint | number) =>
    '0x' + BigInt(n).toString(16).padStart(64, '0');
  let dir: string;
  beforeEach(() => {
    dir = fs.mkdtempSync(path.join(os.tmpdir(), 'anchors-'));
  });
  afterEach(() => fs.rmSync(dir, { recursive: true, force: true }));

  function run(
    target: number,
    mode?: 'full' | 'incremental',
    opts: { canonical?: (n: bigint) => string; reorg?: boolean } = {},
  ) {
    const cfg = new ConfigService({
      CYBERCHAIN_CHAIN_ID: '1212',
      GOVERNANCE_CONTRACT_ADDRESS: contract,
      GOVERNANCE_DEPLOYMENT_BLOCK: '1',
      ...(mode ? { VERIFIER_SCAN_MODE: mode } : {}),
      ...(mode === 'incremental' ? { VERIFIER_SCAN_ANCHOR_DIR: dir } : {}),
    });
    const f = fixture(
      {},
      true,
      {
        processed_block_number: String(target),
        processed_block_hash: hashAt(target),
      },
      cfg,
    );
    const original = f.rpc.getMockImplementation()!;
    let pinReads = 0;
    f.rpc.mockImplementation(async (...args: any[]) => {
      const [method, params] = args;
      if (method === 'eth_blockNumber') return '0x' + target.toString(16);
      if (method === 'eth_getBlockByNumber') {
        const n = BigInt(params[0]);
        if (n === BigInt(target) && opts.reorg && ++pinReads > 1)
          return { hash: hashAt(999), number: params[0], timestamp: '0xbb8' };
        return {
          hash: (opts.canonical ?? hashAt)(n),
          number: params[0],
          timestamp: '0xbb8',
        };
      }
      if (method === 'eth_getLogs') {
        const start = BigInt(params[0].fromBlock);
        const end = BigInt(params[0].toBlock);
        return start <= 1n && 1n <= end ? original(...args) : [];
      }
      return original(...args);
    });
    const logStarts = () =>
      f.rpc.mock.calls
        .filter((c) => c[0] === 'eth_getLogs')
        .map((c) => Number(BigInt((c[1] as any[])[0].fromBlock)));
    return { ...f, logStarts, verify: () => f.service.verify('p') };
  }
  const folder = () => path.join(dir, '1212_' + contract + '_28');
  const anchorFiles = () =>
    fs.existsSync(folder()) ? fs.readdirSync(folder()).sort() : [];

  it('keeps the full scan as the default and records mode and start block', async () => {
    const { verify, logStarts } = run(3000);
    const result = await verify();
    expect(result.status).toBe('verified');
    expect(result.event_scan).toMatchObject({
      scan_mode: 'full',
      scan_start_block: '1',
      from_block: '1',
      status: 'complete',
    });
    expect(result.event_scan?.anchor).toBeUndefined();
    expect(result.event_scan?.anchor_written).toBeUndefined();
    expect(Math.min(...logStarts())).toBe(1);
    expect(anchorFiles()).toEqual([]);
  });

  it('runs a full scan when no anchor exists and then writes one at the pin', async () => {
    const result = await run(3000, 'incremental').verify();
    expect(result.status).toBe('verified');
    expect(result.event_scan).toMatchObject({
      scan_mode: 'incremental',
      scan_start_block: '1',
      anchor: { status: 'none' },
      anchor_written: { block: '3000', block_hash: hashAt(3000) },
    });
    expect(anchorFiles()).toEqual(['00000000000000003000.json']);
  });

  it('resumes after a stored anchor, scanning only newer blocks, with the same outcome', async () => {
    await run(3000, 'incremental').verify();
    const second = run(5500, 'incremental');
    const result = await second.verify();
    expect(result.status).toBe('verified');
    expect(result.events).toHaveLength(1);
    expect(result.events[0]).toMatchObject({ name: 'ProposalCreated' });
    expect(result.event_scan).toMatchObject({
      scan_mode: 'incremental',
      from_block: '1',
      scan_start_block: '3001',
      completed_ranges: 3,
      scanned_through: '5500',
      anchor: { status: 'used', block: '3000', events_n: 1 },
      anchor_written: { block: '5500' },
    });
    expect(Math.min(...second.logStarts())).toBe(3001);
    const full = await run(5500, 'full').verify();
    expect(full.status).toBe(result.status);
    expect(full.comparisons.map((c) => [c.field, c.status])).toEqual(
      result.comparisons.map((c) => [c.field, c.status]),
    );
  });

  it('completes a history longer than the 5,000,000-block budget over two runs', async () => {
    const first = await run(5_000_500, 'incremental').verify();
    expect(first.status).toBe('unverified');
    expect(first.event_scan).toMatchObject({
      status: 'partial',
      scanned_through: '5000000',
      anchor_written: { block: '5000000' },
    });
    const second = await run(5_000_500, 'incremental').verify();
    expect(second.status).toBe('verified');
    expect(second.event_scan).toMatchObject({
      status: 'complete',
      scan_start_block: '5000001',
      completed_ranges: 1,
      anchor: { status: 'used', block: '5000000' },
    });
  });

  it('rejects a tampered anchor and falls back to the full scan', async () => {
    await run(3000, 'incremental').verify();
    const file = path.join(folder(), anchorFiles()[0]);
    const anchor = JSON.parse(fs.readFileSync(file, 'utf8'));
    anchor.logs = [];
    fs.writeFileSync(file, JSON.stringify(anchor));
    const second = run(5500, 'incremental');
    const result = await second.verify();
    expect(result.event_scan?.anchor?.status).toBe('rejected');
    expect(result.event_scan?.scan_start_block).toBe('1');
    expect(Math.min(...second.logStarts())).toBe(1);
    expect(result.status).toBe('verified');
  });

  it('rejects an anchor whose block hash is no longer canonical', async () => {
    await run(3000, 'incremental').verify();
    const result = await run(5500, 'incremental', {
      canonical: (n) => (n === 3000n ? hashAt(7) : hashAt(n)),
    }).verify();
    expect(result.event_scan?.anchor).toMatchObject({
      status: 'rejected',
      reason: expect.stringContaining('no longer canonical'),
    });
    expect(result.event_scan?.scan_start_block).toBe('1');
  });

  it('writes no anchor when the pinned block changes during verification', async () => {
    const result = await run(3000, 'incremental', { reorg: true }).verify();
    expect(result.status).toBe('unverified');
    expect(result.event_scan?.anchor_written).toBeUndefined();
    expect(anchorFiles()).toEqual([]);
  });

  it('writes no anchor when a log page fails', async () => {
    const r = run(3000, 'incremental');
    const original = r.rpc.getMockImplementation()!;
    r.rpc.mockImplementation(async (...args: any[]) => {
      if (args[0] === 'eth_getLogs' && BigInt(args[1][0].fromBlock) === 1001n)
        throw new Error('timeout');
      return original(...args);
    });
    const result = await r.verify();
    expect(result.status).toBe('unavailable');
    expect(anchorFiles()).toEqual([]);
  });

  it('never overwrites an existing anchor', async () => {
    await run(3000, 'incremental').verify();
    const file = path.join(folder(), anchorFiles()[0]);
    const before = fs.readFileSync(file, 'utf8');
    const again = await run(3000, 'incremental').verify();
    expect(again.event_scan?.anchor?.status).toBe('used');
    expect(again.event_scan?.anchor_written).toBeUndefined();
    expect(fs.readFileSync(file, 'utf8')).toBe(before);
  });

  it('rejects an unknown scan mode and incremental mode without an anchor folder', async () => {
    const bad = (extra: Record<string, string>) =>
      fixture(
        {},
        true,
        undefined,
        new ConfigService({
          CYBERCHAIN_CHAIN_ID: '1212',
          GOVERNANCE_CONTRACT_ADDRESS: contract,
          ...extra,
        }),
      ).service.verify('p');
    await expect(bad({ VERIFIER_SCAN_MODE: 'fast' })).rejects.toThrow(
      'VERIFIER_SCAN_MODE',
    );
    await expect(bad({ VERIFIER_SCAN_MODE: 'incremental' })).rejects.toThrow(
      'VERIFIER_SCAN_ANCHOR_DIR',
    );
  });
});
