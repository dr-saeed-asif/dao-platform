import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, describe, it } from "node:test";
import { resolve } from "node:path";
import {
  BrowserProvider,
  ContractFactory,
  keccak256,
  toUtf8Bytes,
} from "ethers";
import ganache from "ganache";

const artifact = JSON.parse(
  readFileSync(resolve("artifacts/CyberDAOGovernance.json"), "utf8"),
);

describe("CyberDAOGovernance", () => {
  let chain;
  let provider;
  let owner;
  let member;
  let outsider;
  let contract;
  let start;
  let end;

  before(async () => {
    chain = ganache.provider({
      chain: { hardfork: "london" },
      logging: { quiet: true },
      wallet: { totalAccounts: 4 },
    });
    provider = new BrowserProvider(chain);
    owner = await provider.getSigner(0);
    member = await provider.getSigner(1);
    outsider = await provider.getSigner(2);

    const factory = new ContractFactory(artifact.abi, artifact.bytecode, owner);
    contract = await factory.deploy(await owner.getAddress());
    await contract.waitForDeployment();

    const latestBlock = await provider.getBlock("latest");
    start = Number(latestBlock.timestamp) + 60;
    end = start + 3600;
    await (
      await contract.createProposal(
        "ipfs://proposal-metadata",
        keccak256(toUtf8Bytes("proposal-metadata")),
        1,
        3,
        start,
        end,
      )
    ).wait();
  });

  after(async () => {
    await chain.disconnect();
  });

  it("creates proposals only through the owner", async () => {
    assert.equal(await contract.proposalCount(), 1n);
    const proposal = await contract.getProposal(1);
    assert.equal(proposal.optionCount, 3n);

    await assert.rejects(
      contract
        .connect(outsider)
        .createProposal(
          "ipfs://unauthorized",
          keccak256(toUtf8Bytes("unauthorized")),
          0,
          2,
          start + 1,
          end + 1,
        ),
    );
  });

  it("assigns proposal-specific members before voting starts", async () => {
    const memberAddress = await member.getAddress();
    await (await contract.assignMembers(1, [memberAddress])).wait();
    assert.equal(await contract.isAssigned(1, memberAddress), true);
  });

  it("enforces assignment and prevents duplicate voting", async () => {
    await provider.send("evm_increaseTime", [61]);
    await provider.send("evm_mine", []);

    await assert.rejects(contract.connect(outsider).vote(1, 0));
    await (await contract.connect(member).vote(1, 0)).wait();
    assert.equal(await contract.hasVoted(1, await member.getAddress()), true);
    assert.equal(await contract.optionVoteCount(1, 0), 1n);
    await assert.rejects(contract.connect(member).vote(1, 1));
  });

  it("finalizes the winning option after voting ends", async () => {
    await provider.send("evm_increaseTime", [3601]);
    await provider.send("evm_mine", []);

    await (await contract.connect(outsider).finalizeProposal(1)).wait();
    const proposal = await contract.getProposal(1);
    assert.equal(proposal.finalized, true);
    assert.equal(proposal.winningOption, 0n);
    assert.equal(proposal.tied, false);
  });
});

// D13: edge cases on a chain with deterministic timestamps (each mined block = previous + 1 s),
// so a transaction can be placed exactly at startsAt or endsAt.
describe("CyberDAOGovernance edge cases", () => {
  let chain, provider, owner, members, outsider, contract;

  // Ask ganache directly: ethers caches the latest block number for a short time, so
  // provider.getBlock("latest") right after another test's blocks can return a stale block,
  // and a startsAt derived from it is already in the past (InvalidVotingPeriod).
  const now = async () =>
    Number(BigInt((await chain.request({ method: "eth_getBlockByNumber", params: ["latest", false] })).timestamp));
  // Mine an empty block at `timestamp`; the next transaction is mined at timestamp + 1.
  const mineAt = (timestamp) => provider.send("evm_mine", [{ timestamp }]);
  // Revert checks ask ganache directly for a gas estimate (evaluated at the latest block's
  // timestamp) and decode the custom error from the raw revert data.
  // ethers drops ganache's nested revert data, so its own errors cannot be decoded reliably.
  async function reverts(signer, method, args, name, label = name) {
    const tx = { from: await signer.getAddress(), to: await contract.getAddress(),
                 data: contract.interface.encodeFunctionData(method, args) };
    let decoded;
    try {
      await chain.request({ method: "eth_estimateGas", params: [tx] });
    } catch (error) {
      const data = typeof error?.data === "string" ? error.data : error?.data?.result;
      decoded = data && data !== "0x" ? contract.interface.parseError(data)?.name : `revert without data (${error?.message})`;
    }
    assert.equal(decoded, name, `${label}: expected ${name}, got ${decoded ?? "no revert"}`);
  }
  // Boundary checks send a real transaction with a fixed gas limit (no estimate), so it is
  // mined in the next block at latest + 1 s; returns that block's timestamp.
  const GAS = { gasLimit: 400000 };
  const minedAt = async (receipt) => Number((await provider.getBlock(receipt.blockNumber)).timestamp);
  async function sendReverts(signer, method, args, name) {
    const tx = { from: await signer.getAddress(), to: await contract.getAddress(), gas: "0x61a80",
                 data: contract.interface.encodeFunctionData(method, args) };
    let hash;
    try {
      hash = await chain.request({ method: "eth_sendTransaction", params: [tx] });
    } catch (error) {
      hash = error?.data?.hash;          // some ganache settings report the mined failure as an error
    }
    const receipt = await chain.request({ method: "eth_getTransactionReceipt", params: [hash] });
    assert.equal(receipt?.status, "0x0", `${method}: transaction should have been mined and reverted`);
    const block = await provider.getBlock(Number(receipt.blockNumber));
    // The failed transaction's block is now the latest block: decode the reason at its timestamp.
    await reverts(signer, method, args, name, `${method} at ${block.timestamp}`);
    return Number(block.timestamp);
  }
  async function proposal(optionCount, assigned = []) {
    const startsAt = (await now()) + 20;
    const endsAt = startsAt + 100;
    const receipt = await (
      await contract.createProposal(`ipfs://edge-${startsAt}`, keccak256(toUtf8Bytes(`edge-${startsAt}`)), 0, optionCount, startsAt, endsAt)
    ).wait();
    const id = contract.interface.parseLog(receipt.logs[0]).args.proposalId;
    if (assigned.length) await (await contract.assignMembers(id, await Promise.all(assigned.map((m) => m.getAddress())))).wait();
    return { id, startsAt, endsAt };
  }

  before(async () => {
    chain = ganache.provider({
      logging: { quiet: true },
      wallet: { totalAccounts: 6 },
      miner: { timestampIncrement: 1 },
      chain: { hardfork: "london", vmErrorsOnRPCResponse: true },
    });
    provider = new BrowserProvider(chain);
    owner = await provider.getSigner(0);
    members = await Promise.all([1, 2, 3].map((i) => provider.getSigner(i)));
    outsider = await provider.getSigner(5);
    const factory = new ContractFactory(artifact.abi, artifact.bytecode, owner);
    contract = await factory.deploy(await owner.getAddress());
    await contract.waitForDeployment();
  });

  after(async () => {
    await chain.disconnect();
  });

  it("reports a tie when the top options have equal votes, and not otherwise", async () => {
    // `votes` lists each member's chosen option. Counts: [1,1] tie; [2,1,0] clear winner;
    // [1,1,1] three-way tie; [0,2,1] later option wins outright.
    const cases = [
      { options: 2, votes: [0, 1], winner: 0n, tied: true },
      { options: 3, votes: [0, 0, 1], winner: 0n, tied: false },
      { options: 3, votes: [1, 2, 0], winner: 0n, tied: true },
      { options: 3, votes: [1, 1, 2], winner: 1n, tied: false },
    ];
    for (const c of cases) {
      const { id, startsAt, endsAt } = await proposal(c.options, members);
      await mineAt(startsAt);
      for (const [i, option] of c.votes.entries()) await (await contract.connect(members[i]).vote(id, option)).wait();
      await mineAt(endsAt);
      await (await contract.finalizeProposal(id)).wait();
      const result = await contract.getProposal(id);
      assert.equal(result.voteCount, BigInt(c.votes.length));
      assert.equal(result.winningOption, c.winner, `votes ${c.votes}`);
      assert.equal(result.tied, c.tied, `votes ${c.votes}`);
    }
  });

  it("marks a proposal with zero votes as tied with winning option 0 (current contract behaviour)", async () => {
    const { id, endsAt } = await proposal(2);
    await mineAt(endsAt);
    await (await contract.finalizeProposal(id)).wait();
    const result = await contract.getProposal(id);
    assert.equal(result.voteCount, 0n);
    assert.equal(result.winningOption, 0n);
    assert.equal(result.tied, true);
  });

  it("lets the owner cancel after voting has started, which then blocks votes and finalization", async () => {
    const { id, startsAt, endsAt } = await proposal(2, [members[0], members[1]]);
    await mineAt(startsAt);
    await (await contract.connect(members[0]).vote(id, 1)).wait();
    await reverts(outsider, "cancelProposal", [id], "OwnableUnauthorizedAccount");
    await (await contract.cancelProposal(id)).wait();
    assert.equal(await contract.proposalState(id), 3n); // Cancelled
    await reverts(members[1], "vote", [id, 0], "VotingNotActive");
    await reverts(owner, "cancelProposal", [id], "ProposalAlreadyCancelled");
    await mineAt(endsAt);
    await reverts(owner, "finalizeProposal", [id], "ProposalAlreadyCancelled");
    assert.equal((await contract.getProposal(id)).voteCount, 1n); // the earlier vote stays recorded
  });

  it("unassigns only before voting starts, updates the count and removes voting rights", async () => {
    const [a, b] = members;
    const { id, startsAt } = await proposal(2, [a, b]);
    assert.equal((await contract.getProposal(id)).assignedMemberCount, 2n);
    const receipt = await (await contract.unassignMember(id, await b.getAddress())).wait();
    assert.equal(contract.interface.parseLog(receipt.logs[0]).name, "MemberUnassigned");
    assert.equal(await contract.isAssigned(id, await b.getAddress()), false);
    assert.equal((await contract.getProposal(id)).assignedMemberCount, 1n);
    await reverts(owner, "unassignMember", [id, await b.getAddress()], "MemberNotAssigned", "unassign twice");
    await reverts(outsider, "unassignMember", [id, await a.getAddress()], "OwnableUnauthorizedAccount", "outsider unassign");
    await mineAt(startsAt);
    await reverts(owner, "unassignMember", [id, await a.getAddress()], "AssignmentLocked", "unassign after start");
    await reverts(b, "vote", [id, 0], "MemberNotAssigned", "unassigned member votes");
    await (await contract.connect(a).vote(id, 0)).wait();
  });

  it("accepts a vote at startsAt and endsAt - 1, rejects one exactly at endsAt", async () => {
    const [a, b, c] = members;
    const { id, startsAt, endsAt } = await proposal(2, [a, b, c]);
    await mineAt(startsAt - 1);
    assert.equal(await minedAt(await (await contract.connect(a).vote(id, 0, GAS)).wait()), startsAt);
    await mineAt(endsAt - 2);
    assert.equal(await minedAt(await (await contract.connect(b).vote(id, 1, GAS)).wait()), endsAt - 1);
    assert.equal(await sendReverts(c, "vote", [id, 0], "VotingNotActive"), endsAt);
    assert.equal((await contract.getProposal(id)).voteCount, 2n);
  });

  it("finalizes from endsAt onwards, exactly once", async () => {
    const { id, endsAt } = await proposal(2, [members[0]]);
    await mineAt(endsAt - 2);
    assert.equal(await sendReverts(owner, "finalizeProposal", [id], "VotingPeriodNotEnded"), endsAt - 1);
    const receipt = await (await contract.finalizeProposal(id, GAS)).wait();
    assert.equal(await minedAt(receipt), endsAt);
    assert.equal(contract.interface.parseLog(receipt.logs[0]).name, "ProposalFinalized");
    await reverts(owner, "finalizeProposal", [id], "ProposalAlreadyFinalized");
    await reverts(owner, "cancelProposal", [id], "ProposalAlreadyFinalized");
  });
});
