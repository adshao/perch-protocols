# Uniswap v4 in Rattle

This follows [Uniswap v4 core](https://github.com/Uniswap/v4-core) closely, to test Perch's compiler on a real protocol. It isn't deployed anywhere, and isn't for production.

| Files | After | License |
|---|---|---|
| `src/{pool,position,debts,state,manager}.rt` | `Pool`, `Position`, `Lock`, `CurrencyDelta`, `CurrencyReserves`, `NonzeroDeltaCount`, `PoolManager`, `ProtocolFees`, `Extsload`, `Exttload` | BUSL-1.1 |
| `src/{hooks,currency,claims,bitmap,slot0,delta,input,fail}.rt` | `Hooks`, `Currency`, `ERC6909Claims`, `TickBitmap`, `Slot0`, `BalanceDelta`, what Solidity does with arguments, `CustomRevert` | MIT |
| `src/{fees,full,liquidity,price,step,tick}.rt` | The math libraries | MIT |
| `src/probe.rt` | A contract for tests, which calls the math | MIT |

The original is Copyright 2023 Universal Navigation Inc.

The Business Source License 1.1 of the first row becomes MIT on 15 June 2027 at the latest. Until then it may not be used in production without a grant. So this folder is for reading and testing.

The manager has 21,848 bytes, or 18,820 without the compiler's checks of what no proof covers yet, and the limit for a contract is 24,576. It has the original's storage layout, errors and events, so Uniswap's periphery and its `StateLibrary` work with it.

## Checks

```sh
export V4_CORE=path/to/v4-core SOLMATE=path/to/solmate
bash uniswap-v4/check.sh                  # half a minute
bash uniswap-v4/suite.sh build/v4.X   # with what check.sh left. The first build takes minutes
python3 uniswap-v4/plant.py build/v4.X
```

* `check.sh` compiles the math with and without the compiler's improvements, and compares both with the original on random inputs. [Twin.t.sol](test/Twin.t.sol) then runs the same random transactions on both managers, with hooks that answer anything, tokens that lie, calls through `delegatecall` and damaged input. It compares every result, error, event and written slot.
* `suite.sh` runs Uniswap's own tests on both managers, and compares which pass.
* `plant.py` plants 24 mistakes in the Rattle source, to see that the comparison finds them. The first version of Twin.t.sol found only ten of 22.

Each needs Rattle's compiler: see [Perch's guide](https://getperch.org/docs/install.html).

## What is proved

### All debts are settled once the manager is locked

Whoever unlocks the manager may take tokens, swap and come back to it as often as they like, and pay later. The manager writes down what each account owes or is owed in each currency, and counts how many of these debts aren't zero. At the end of `unlock` it only looks at the counter. So all the money in it depends on that counter.

**Once a call has ended, the counter is right, the lock is as it was before the call, and if the manager is locked then no debt is open, in any currency, of any account.** This is proved of every call, in any state in which that was so before, as when a transaction begins. It holds whatever hooks, tokens and callers do in between, and however often they call the manager again.

Both kernels accept it for the whole bytecode that Solidity makes of the original, all 24,009 bytes, with none of its 33 functions left out. **That is byte for byte the code at [`0x000000000004444c5dc75cB358380D2e3dE08A90`](https://etherscan.io/address/0x000000000004444c5dc75cB358380D2e3dE08A90) on Ethereum**, as read on 24 December 2026. The proof takes about a minute and a half on a busy computer.

The same is proved of the manager in Rattle, all 21,880 bytes, with the same rule. That takes about two minutes.

The rule isn't new. [Certora's draft report](https://github.com/Uniswap/v4-core/blob/main/docs/security/audits/DRAFT_Certora_audit_core.pdf) on the same project has it as its first property, P-01, verified with an SMT solver. There it is assumed that every loop runs at most once, that the manager doesn't call itself, that accesses with `extsload` are right, and that there are fewer than 2^256 open debts. The proof here needs none of these four, and a small kernel checks it, not a solver.

The [rule](rule/src/Settling.antt) is stated for any contract that counts its open debts in transient storage. It counts words and not who owes what: each word of transient storage is a debt, but for the counter, the lock and the two of `sync`. So it doesn't matter whether two debts are kept at the same hash, and since there are fewer than 2^256 such words, the counter can't come back to zero by going over. `nobody-owes` says what follows for the debt of an address in a currency, unless the hash where this debt is kept is itself near one of the four words.

[settling.py](settling.py) finds what has to be known at each place in the bytecode, and nobody has to trust it. `settling.py plant` plants 15 mistakes in the original's source, such as an `unlock` that doesn't look at the counter or looks before it calls back, a `take` that works while the manager is locked, or a debt that isn't counted. The check of the rule fails for each, in the function where the mistake is, and doesn't without a mistake.

```sh
python3 uniswap-v4/settling.py original   # the original's bytecode
python3 uniswap-v4/settling.py ours       # the manager in Rattle, which needs Rattle's compiler
python3 uniswap-v4/settling.py plant      # mistakes
python3 uniswap-v4/attack.py              # calls that make use of the mistakes, which needs z3 and forge
```

[attack.py](attack.py) [looks for calls that break the rule](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#calls-that-break-a-rule). It finds some for 14 of the 15 mistakes, and Foundry replays them. The same calls don't break the rule of the original. For five of the 14 the rule is only shown to be broken in the middle of a transaction. With the last mistake `unlock` seems never to return, so no debt can be left, but the proof fails all the same. In the original itself nothing is found, which proves nothing.

What is assumed of this rule:

* Calls that others make to the manager in between keep to the rule too. That is what is proved of each call, but for the exception in the next point: here they are asked to keep to it outright.
* No hash that this run makes is the number of one of the four words, or less than 2^64 before it. The theorem says: or an input of `inputs` has such a hash. `inputs` are the data listed in `hashable`, with the values that they have where this very run comes, so they are few. That some hash somewhere is such a number would say nothing, as it is almost surely so. `settled0` in [Settling.antt](rule/src/Settling.antt) proves of an example that the exception is false there, so that the rule is what is left, and `unsettled0` that a run can't end there with an open debt.
* The call may write. One made with `STATICCALL` can't change anything anyway. And nobody sends or gives back 4 GiB of data.
* The model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says). It doesn't count gas. So the proof is about calls that end, and doesn't say that any does.
* The original is the source in `V4_CORE`, compiled with its own settings, with the manager's address on Ethereum filled in. On other chains the address may differ, and that code wasn't compared.

### What the manager owes, it has

The rule above doesn't say that a debt is the right one. A second rule does, where money moves: **whatever a call does, in any currency, what the manager has less what it owes to accounts and to holders of claims, and less what the pools need, doesn't become smaller.** What the pools need is a number that the rule takes as given. So `take` can't pay more than it writes down, `settle` can't count what didn't come or count it twice, and `mint` and `burn` can't make claims from nothing.

Both kernels accept it for the same 24,009 bytes, **but it leaves out `swap`, `modifyLiquidity`, `donate`, `collectProtocolFees` and `initialize`**, which change what the pools need. It is only proved of the original, not of the manager in Rattle. All 15 planted mistakes are refused. [amounts](amounts/README.md) has the rule, what it asks of tokens, and what it leaves open.

## What is not proved

* **That swaps and liquidity cost what they should.** The second rule leaves these functions out. While another contract is called back it may call them too, and there it is assumed, not proved, that they keep the rule.
* That the right account is charged. A `take` that wrote the debt down for somebody else would keep both rules.
* Nothing is proved of the pools, positions, claims, fees and hooks, nor of what is said in answers and events.
* The Rattle source has no contracts, and nor does the library in `../library`. The compiler in `../compiler` is only tested. The proof above leaves them out, as it starts from the bytecode.

## Where it differs

* A list of slots for `extsload` with more than 2^24 items is refused at once. The original runs out of gas.
* An answer to `unlockCallback` whose length lies partly outside of it is refused with no data. No Solidity contract answers so.
