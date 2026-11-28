# What the contract does when a proposal has no votes

This note describes the contract's current behaviour. It does not change the contract, and it does not decide whether the behaviour is intended; that decision is in `../PENDING_HUMAN.md`.

**Source:** `packages/contracts/contracts/CyberDAOGovernance.sol` at commit `d38d20d5a7e3d8fadaaa2d4cc1c68e786e56e0c2`, the last commit that touched the file.

## Behaviour

A proposal that ends with no votes can still be finalized. It finalizes with `winningOption = 0` and `tied = true`, and the `ProposalFinalized` event carries the same values with `voteCount = 0`.

## The code (lines 212–243)

```solidity
function finalizeProposal(uint256 proposalId) external {                 // 212  no access modifier: any address may call it
    Proposal storage proposal = _getProposal(proposalId);
    if (proposal.cancelled) revert ProposalAlreadyCancelled(proposalId);
    if (proposal.finalized) revert ProposalAlreadyFinalized(proposalId);
    if (block.timestamp < proposal.endsAt) {                             // 216  only the end time is checked; there is no quorum
        revert VotingPeriodNotEnded(proposalId);
    }

    uint32 highestVoteCount;                                              // 220  starts at 0
    uint16 winningOption;                                                 // 221  starts at 0
    bool tied;                                                            // 222  starts at false
    for (uint16 optionIndex = 0; optionIndex < proposal.optionCount; ++optionIndex) {
        uint32 count = _voteCounts[proposalId][optionIndex];
        if (count > highestVoteCount) {                                   // 225
            highestVoteCount = count;
            winningOption = optionIndex;
            tied = false;
        } else if (count == highestVoteCount && optionIndex > 0) {        // 229
            tied = true;
        }
    }

    proposal.finalized = true;
    proposal.winningOption = winningOption;
    proposal.tied = tied;
    emit ProposalFinalized(proposalId, winningOption, tied, proposal.voteCount);
}
```

With zero votes, every option count is 0:
- Option 0 does not change any value. Line 225 is false because 0 is not greater than 0, and line 229 is skipped for index 0.
- Option 1 makes line 229 true, because 0 equals 0 and the index is above 0, so `tied` becomes `true`.
- No later option has a count above 0, so `tied` stays `true` and `winningOption` stays at its default of 0.

`optionCount` is always at least 2, so an option 1 always exists and a zero-vote proposal always ends tied.

Nothing in the stored result separates "no votes" from "a real tie at the top" except `voteCount`. Both have `tied = true`, and a real tie also reports winner 0 when option 0 is among the tied options.

## Related Slither findings

The report is `packages/contracts/reports/slither/slither-report.txt` (lines 2–6), from Slither 0.11.6 with solc 0.8.36.

| Detector | Impact | Location |
|---|---|---|
| `uninitialized-local` | Medium | `finalizeProposal` `highestVoteCount` (line 220) |
| `uninitialized-local` | Medium | `finalizeProposal` `winningOption` (line 221) |
| `uninitialized-local` | Medium | `finalizeProposal` `tied` (line 222) |

Solidity zero-initialises these locals, so the code is well defined. The finding matters only because the zero defaults *are* the zero-vote result above: the winner defaults to 0, and a zero count compares equal to the 0 starting value. The same report has a Low `timestamp` finding for this function (line 20 of the report), for the `block.timestamp < endsAt` check.

## Tests that pin it

In `packages/contracts/test/CyberDAOGovernance.test.mjs`:
- The test "marks a proposal with zero votes as tied with winning option 0 (current contract behaviour)" asserts `voteCount = 0`, `winningOption = 0` and `tied = true`.
- The test "reports a tie when the top options have equal votes, and not otherwise" covers ties with votes and clear winners.

Both pass; the contract suite is 10/10 at paper-v3 and again in this session (`SESSION_REPORT_2.md`).

## On the live chain

In the third live verifier run (`research_evaluation/live_verifier_v1/run_20261127T124757Z_depth12/verifier_reports.json`, field `proposal`), 3 of the 6 finalized proposals have zero votes and are finalized as tied:

| on-chain id | voteCount | option counts | winningOption | tied |
|---:|---:|---|---:|---|
| 5 | 0 | 0, 0, 0 | 0 | true |
| 6 | 0 | 0, 0 | 0 | true |
| 14 | 0 | 0, 0, 0 | 0 | true |
| 7 | 1 | 1, 0, 0 | 0 | false |
| 23 | 3 | 0, 1, 2 | 2 | false |
| 39 | 2 | 2, 0, 0 | 0 | false |

Anything that reads `tied` alone, such as a UI, a report or the AI assistant, will describe proposals 5, 6 and 14 as ties. Telling them apart needs `voteCount` (or the option counts) as well.
