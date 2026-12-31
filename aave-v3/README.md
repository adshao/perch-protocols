# Aave v3's pool in Rattle

This follows the pool of [Aave v3](https://github.com/aave/aave-v3-core), where people lend and borrow against collateral, as a project of [the perch tool](https://github.com/adshao/perch/blob/main/evm/tool/README.md). It isn't deployed anywhere, and isn't for production. The original is under the MIT license since January 2023, so this folder is too. The original here is commit `782f519`, the last one of that repository: version 1.19.4 of its npm package.

The pool is all of the logic that moves money: deposits, loans at both kinds of rate, liquidations, flash loans, categories of assets with like prices, isolation mode, bridges and fees. The contracts around it are the original's: tokens, rates, prices, roles and the configurator.

| | Bytes in Rattle |
|---|---|
| [Pool](src/contract.rt) | 11,313 |
| [Supplying](src/supplying.rt) | 16,110 |
| [Borrowing](src/borrowing.rt) | 17,654 |
| [Flash loans](src/flashing.rt) | 17,692 |
| [Liquidating](src/liquidating.rt) | 16,613 |

Ethereum allows 24,576 for each contract. The original has 21,673 in the pool and 89,977 in seven libraries, compiled for speed. This has [parts](https://github.com/adshao/perch/blob/main/evm/tool/README.md#contracts-in-parts) in place of libraries. Functions, events, reasons and storage are the original's, so a proxy could change from one to the other.

```sh
export AAVE=path/to/aave-v3-core
bash aave-v3/check.sh         # a minute
python3 aave-v3/plant.py      # six minutes
python3 aave-v3/plant_rules.py  # seven minutes

python3 aave-v3/original.py          # 40 seconds: proofs about the original's tokens
python3 aave-v3/original.py plant    # three minutes

python3 aave-v3/pool/rising.py original   # an hour: a proof about the original's pool and its libraries
python3 aave-v3/pool/rising.py ours       # an hour and a half: the same about this pool and its parts
python3 aave-v3/pool/rising.py plant      # ten minutes

export NODE_MODULES=path/to/node_modules    # with what Aave's package-lock.json asks for
bash aave-v3/suite.sh         # four minutes, with what check.sh left in out
```

* `check.sh` compiles both, and puts each behind the same proxy, one after the other. [Twin.t.sol](test/Twin.t.sol) runs the same random histories on each: four users and a contract, some in isolation mode and some with a category, four assets with a fifth that comes and goes, prices that fall until somebody can be liquidated, terms that change, years that pass, amounts that just reach a limit, tokens that answer nothing, `false` or nonsense, and calls back from inside of a flash loan. It compares every answer, reason and log, a user's totals after each call, and every slot that was written, in the pool and in all tokens.
* `suite.sh` runs all of Aave's own tests with each pool, on Foundry's chain, since the one in Aave's version of Hardhat is older than some of today's instructions. This runs code by others, and hundreds of npm packages, so do it only in a sandbox. `make` doesn't. Both pass all 813. In 18 of them the test puts a pool of its own in place, which inherits from the original's Solidity: all 15 of `pool-l2` and three of `pool-edge`. These say nothing about this version. Others are about the contracts around the pool, which are the same in both. [local.ts](suite/local.ts) and [prepare.py](suite/prepare.py) say what differs from Aave's own set-up.
* `plant.py` plants 60 mistakes in the Rattle source. The comparison finds all but one, which changes nothing. Which calls it makes is random, so a run can miss a few of the rare ones. The last one missed three, which were found when tried again.

The gas of usual calls is within about 3% of the original's. `getUserAccountData` takes 14% more.

## Where it differs

Both of these need a call that no tool would make:

* The original stops with a panic if a list in a call says that it is longer than any memory. This refuses with an empty answer.
* The original ignores surplus bits of the addresses that `flashLoan` lists. This refuses them.

## What has to hold of money

[Rules.t.sol](test/Rules.t.sol), a part of `check.sh`, measures the pool before and after each call of a random history, and works out these rules anew. It does so for the original and for this version.

| Rule | |
|---|---|
| What a deposit or a debt has grown to never falls | holds |
| Nobody loses by what others do, but for a sale of their collateral or a loan that they allowed | holds |
| Nobody gains by their own call, but who buys collateral at the bonus or gets a loan that someone else owes | holds |
| No call makes the pool owe its lenders more than it has or is owed itself | holds at once, but **not** later, see 3 and 5 |
| Nobody comes to have too little collateral by their own call | not claimed: random histories show no case, and nothing is proved of it. Who has too little already can make it worse by paying with it, as with any sale that deep in debt |
| Only the collateral of who has too little is sold: no more of it than the rules allow, and no cheaper than the bonus | holds |
| A sale leaves the borrower better off, where the bonus allows that at all | holds |
| Whoever owes something is marked as a borrower, and nobody else is | holds |
| Whoever is marked as having collateral has some | **no**, see 2 |
| All that is owed in isolation mode is counted against its ceiling | **no**, see 1 |
| The totals of debts are what everybody owes | **no** for stable rates, see 6 |

"Holds" says that both versions kept to it in 600 random histories, which have about 15,000 calls that move money and went through, up to a few of the smallest units for rounding. That isn't a proof. For the main part of the first rule there [is one](#a-share-never-loses-worth). `check.sh` runs 40 of these histories. For others, set `HISTORIES`, how many each test runs, and `SEED`, where they begin. `plant_rules.py` plants 19 mistakes about money in this version, and this test finds each.

### What doesn't hold

[Findings.t.sol](test/Findings.t.sol) has the shortest history that we know for each. All six are in the original at this commit, and this version does the same as the original.

1. **The ceiling on debt in isolation mode can be passed.** Somebody whose collateral was all sold still owes a rest. If they then deposit an asset with a ceiling, they are in isolation mode with a debt that was never counted. When they pay it, it is taken off the count. In the test, 40,000.00 is owed in this mode and 8,619.05 is counted.
2. **A mark without collateral.** Whoever pays a debt with all of their deposit (`repayWithATokens`) stays marked as having it as collateral. So is who buys so little collateral that they get no share of it. No money is lost by it, but such a mark can keep them from using another asset as collateral.
3. **A new part for the treasury counts from the past.** If the treasury's part of the interest is changed while nobody has brought the asset up to now, the new part is also taken of the interest that lenders already have. In an extreme case, from none to half after a year, the pool owes 1.62 and has 1.48. Only who runs the pool can do that.
4. **An almost empty asset can be robbed.** With one share left, flash loans drive up what it is worth, until rounding takes most of what the next one deposits. In the test somebody puts in 1,044,688 and 134,402 is left, while the other one gains 910,286.
5. **After a sale in one asset, lenders earn too much.** If the collateral and the debt are the same asset, the rates are worked out when the collateral has gone and the payment isn't there yet. So lenders earn as if the asset were scarcer than it is, until the next call. If nobody comes for a year, the pool owes 216.8 and has 215.0. On a busy asset it is a matter of seconds.
6. **A total forgets a debt.** The total of all debts at stable rates is worked out from their average rate, so it grows by less than the debts do. When somebody with a high rate pays, the total can become nothing while somebody else still owes 2.1. The debt is still there, but lenders' rate is worked out without it. A comment in the original's code says why, for the last borrower.

We found 5 and 6 only by random histories, and then looked for the shortest.

What others have said of these, by what we found on public pages in December 2026. That is a short search, and we didn't read the audits in full:

| | Known before | In later versions of Aave |
|---|---|---|
| 1 | We found no description of it. An audit of 2021 has other mistakes of this count | 3.3 writes off debts without collateral, which seems to close this way, and 3.7 drops the mode |
| 2 | Only in general terms | The code was changed in 3.1 |
| 3 | [Yes](https://mixbytes.io/blog/investigating-balance-integrity-in-aave-markets) | Changed in 3.1 |
| 4 | [Yes](https://mixbytes.io/blog/aave-and-compound-forking-empty-pool-attacks): copies of Aave lost money this way in 2023 and 2024 | Premiums don't raise the worth of a share since 3.4, and rounding has a fixed direction since 3.5 |
| 5 | We found no description of it | [Today's code](https://github.com/aave-dao/aave-v3-origin/blob/main/src/contracts/protocol/libraries/logic/LiquidationLogic.sol) counts the payment at once, since [3.1](https://github.com/aave-dao/aave-v3-origin/blob/main/docs/3.1/Aave-v3.1-features.md) keeps its own count of what is there |
| 6 | In that comment. We didn't look further | Loans at stable rates were [removed in 3.2](https://github.com/aave-dao/aave-v3-origin/blob/main/docs/3.2/Aave-v3.2-features.md) |

So we know of nothing here that endangers today's Aave. It matters for copies of this commit.

## What is proved

### The original's tokens

They keep who has how much. [These proofs](tokens/proofs) are about the bytecode that Solidity makes of them with Aave's own settings, 13,742 bytes for `AToken` and 9,362 for `VariableDebtToken`. Two kernels check them. They hold for any call, by anybody, in any state, and whatever all other contracts do.

| Rule | Theorem |
|---|---|
| Only the pool makes shares of a deposit or a debt and takes them away. They are what the amount is worth at the pool's index to the nearest whole share, and at least one | [`mint-holds`, `burn-holds`, `mintToTreasury-holds`](tokens/proofs/AToken/Deposits.antt), and [for debts](tokens/proofs/VariableDebtToken/Debts.antt) |
| What a burn pays out is that amount, once, to the one that the pool named. So nobody gets more than their shares are worth, but for half a share | `burn-holds`, [`worth_it`](tokens/proofs/shared/Shares.antt) |
| In a transfer the one gets what the other loses, also if they are the same. It is what the amount is worth at the index that the pool gave when asked | [`transfer-holds`, `transferFrom-holds`, `transferOnLiquidation-holds`](tokens/proofs/AToken/Transfers.antt) |
| The caller sends their own shares, or what they were allowed to, and then may send that much less. Only the pool can do without, when it sells collateral | the same |
| Whoever borrows for someone else was allowed to, and then may borrow that much less | `mint-holds` for debts |
| The total changes by just as much as the user's shares, and a transfer leaves it as it is | all of these |
| These write no other word, and nothing after the first call that could call back. So whoever calls back finds the change complete | all of these |
| No other function changes the total, but the one that sets the token up | `only_these` in [original.py](original.py) |

`original.py plant` plants 25 mistakes in the original's Solidity source, such as shares that are rounded the wrong way, an amount that is paid for no share, or a transfer to oneself that doubles what one has. The proofs refuse each.

These rules found no mistake in the tokens. Rounding to the nearest is what they prove, and it is also what makes the fourth history above possible: up to half a share is given away each time, and that is a lot once a share is worth much.

What is assumed:

* The EVM does what [the lifter's model](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says) says. A call has enough gas, or it's undone.
* The words that a call uses, whose places are hashes, aren't within 65,536 of each other or of the first ones.
* The pool's address is the one on Ethereum. But this isn't what runs there: Aave has replaced these tokens by later versions since.

### A share never loses worth

A deposit is a number of shares, and so is a debt. The pool keeps for each asset what a share of a deposit is worth and what a share of a debt at the variable rate is, as two indexes. The tokens above give and take shares at these. So if an index could fall, everybody's deposit in that asset would lose, or everybody's debt.

**No call makes either index less, of any asset, once the call has ended.** This is proved of the whole bytecode that Solidity makes of the original's pool and of each of its seven libraries, 111,322 bytes in all, for every call but those named below. It holds in any state, for any rates that the contract for rates gives, for any time that has passed, for any amounts, and whatever is called in between. Both kernels accept it. **The same is proved of the pool in Rattle and its four parts**, 79,382 bytes in all.

Behind it are the formulas of the interest: an index only changes by being multiplied by one plus something, rounded to the nearest, and neither the sum nor the product goes over. The proof finds in the bytecode that this is so, wherever an index is written. It also finds that nothing else writes there, through all loops and lists, in a liquidation, and in a flash loan that calls its borrower. The rule is the same for both versions, though Solidity and Rattle keep their values in quite different places.

The [rule](pool/rule/src/Rising.antt) is stated for any contract that keeps such numbers. [rising.py](pool/rising.py) finds what has to be known at each place in the bytecode for it, and nobody has to trust that script. `rising.py plant` plants ten mistakes in the original's source, such as interest that is taken away, a sum that may go over, a loss that all lenders share, or another function that sets an index anew. The proof fails for each, and the script names the functions where it does.

What is assumed, besides what is said of the tokens below:

* At the address of each library is that library. The pool is proved to give each of them the storage that it needs, and each is proved to keep to the rule if it's given that. Likewise for the parts of the pool in Rattle, which keep to it whatever they are given.
* Calls that others make to the pool in between keep to the rule too, which is what is proved of each call but those left out below. In between, nobody lists an asset or takes one off.
* Keccak has no collisions among a few inputs. The theorem says: or two different inputs of `inputs` have the same or almost the same hash, or one has a hash that is almost zero. `inputs` are the entry of the asset that is asked about, the data listed in the proof, with the values that they have where this very run comes, and the entries that the words of its input point at. These are few, so the exception isn't always true: `rises0` in [Rising.antt](pool/rule/src/Rising.antt) proves of an example that it is false there.
* Each library has a proof of its own, about a run of its own code, and so has each call to the pool. What is assumed of those that this run calls has the same form, `Keeps_rising`: they keep to the rule, or there are such hashes among what they hash, which `Theirs` says and which then is in `inputs` too. For a library, that is what its own proof says of its run. That these proofs are joined so isn't proved.
* Gas is counted in 64 bits, so nobody can pay for memory 2^43 bytes away.

What is left out: `initReserve` and `dropReserve`, with which the configurator puts an asset on the list and takes it off, so its indexes begin and end there. And `configureEModeCategory`, which writes a name of any length. These three are for the configurator alone, but that isn't part of the proof.

## What is not proved

* Of the other rules about the pool's money, none is proved, in either version. They are tested, as above. This one says nothing of whether the pool has what it owes, whose shares are changed, or whether somebody has enough collateral. Nor does it say that an index grows by the right amount, only that it doesn't fall.
* That the total is the sum of everybody's shares follows only if no other function changes a user's shares. The proof about other functions is only for the word with the total.
* Nothing is proved of `StableDebtToken`, nor of what is said in answers and events.
* `L2Pool`, which packs arguments for cheaper calls on other chains, isn't part of this.
