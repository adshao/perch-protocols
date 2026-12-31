# PancakeSwap v3's pool

[PancakeSwap v3](https://github.com/pancakeswap/pancake-v3-contracts) is a changed copy of [Uniswap v3](../uniswap-v3/README.md). This proves rules about money of the deployed bytecode of its pool of USDT and WBNB on BSC that takes 0.05%, [`0x3669…2050`](https://bscscan.com/address/0x36696169c63e42cd08ce11f5deebbcebae652050): 22,962 bytes with the Keccak hash `d7248234…a4d8`, as they were at block 141,300,164. Two kernels check the proofs. They hold for any call, by anybody, whatever the tokens and all other contracts do, but for what is assumed below.

```sh
export PANCAKE=path/to/record.json
python3 pancake-v3/pool.py prove
python3 pancake-v3/pool.py plant
```

`PANCAKE` names the verified source, as [Sourcify](https://sourcify.dev/server/v2/contract/56/0x36696169c63e42cd08ce11f5deebbcebae652050?fields=all) gives it. It needs solc 0.7.6, in `SOLC` or where Foundry keeps it. `pool.py` compiles the source with solc alone, and stops unless this gives all the bytes that are deployed and the address at which PancakeSwap's deployer puts this pool. Nothing of PancakeSwap's is run. Solidity writes the factory, the tokens and the fee into the code, so each pool has its own. For another one, change the constants in `source.py` and in [`other.antt`](proofs/loops/other.antt).

The proof takes about a minute, and all mistakes together two.

The pool's source is under the GNU General Public License 2.0 or later, so this folder is too, as `source.py` quotes lines of it. The proofs that aren't here are those of [Uniswap v3's pool](../uniswap-v3/pool/proofs), under the same license, and `pool.py` takes them from there. So a change there can break these.

## Where it differs from Uniswap's

By reading all of the source beside Uniswap's. Only what touches money, positions, the lock or who may call is here.

| Difference | What it does to Uniswap's rules |
|---|---|
| The protocol's part of the fees is a share of 10,000 in two halves of 16 bits, 0 or from 1,000 to 4,000. It was a quarter to a tenth, in halves of 4 bits | `set-fee-protocol` says the new bounds |
| `initialize` sets both parts, to 32%, 33% or 34% for most fees. Uniswap's sets none | None |
| `flash` multiplies the fee by the part without a check | If the product is more than a word, the protocol gets less. `part-fits` proves that it never gets more than what came in |
| That part, and whether the pool is open, are in slot 1, so the slots behind it have moved | The rules name other slots |
| The factory itself may set the parts and collect them too, not only its owner | `Owner` says so |
| **`setLmPool`** is new. The factory and its owner name a contract that is told of each trade. **It doesn't ask whether the pool is open** | `every-shut` doesn't hold of that slot, 65544. Whoever is called back can bring the factory's owner to change it while a trade runs. It holds of all other slots, and nothing about money is in that one |
| **`swap` calls that contract**, once at the start and at each tick with liquidity that it crosses | The steps of a swap are no longer a loop that calls nobody. The rule is new, see below |
| The callbacks have other names, two events have changed, and the pool may run as the code of another account | None |

If `lmPool` refuses, the swap is undone. So it can stop all swaps, or those that cross some tick, until the factory's owner names another one. The factory, its owner and `lmPool` are outside this proof.

## What is proved

| Theorem | What it says |
|---|---|
| `every-shut`, `others-shut` in [Shut.antt](proofs/src/Shut.antt) | While one of the pool's functions runs, no other call changes anything in its storage but who `lmPool` is, and only `setLmPool` changes that. Nothing is said of `observe` |
| `collect` in [Collect.antt](proofs/src/Collect.antt) | A call that isn't undone pays what the pool owes on the caller's own position, to whom the caller names: of each token what they ask for, or all that is owed if that is less |
| `collect-protocol` in [Owner.antt](proofs/src/Owner.antt) | The same for what is owed to the protocol, with one unit left if all is asked for. The caller is the factory, or whom the factory names as its owner |
| `set-fee-protocol` in Owner.antt | The caller is one of these two. Each part is 0 or from 1,000 to 4,000, and nothing else in the storage changes |
| `set-lm-pool` in Owner.antt | The caller is one of these two, and only the address in slot 65544 changes |
| `mint` in [Mint.antt](proofs/src/Mint.antt) | A call that isn't undone asks the pool's own code for a change of just the position that the caller names, by just the liquidity that was asked for, and is told what that is worth. By the end the pool has at least so much more of each token |
| `burn` in [Burn.antt](proofs/src/Burn.antt) | The same for the caller's own position, with less liquidity. What the pool owes on it grows by just what the caller is told. No token moves |
| `flash` in [Flash.antt](proofs/src/Flash.antt) | A call that isn't undone lends what was asked for to whom the caller names. By the end the pool has what it had of each token, and the fee. The liquidity and the protocol are given just what came in |
| `swap` in [Swap.antt](proofs/src/Swap.antt) | See below |

These say it step by step, as [Uniswap's](../uniswap-v3/README.md#what-is-proved) do: in which order the pool sends, calls and asks, and what is in its storage then.

### `swap`

`Trade` says all of this of a call that isn't undone:

* The pool was open. First it shuts.
* Then it takes its steps, any number of them. In these it calls only `lmPool`, as its storage has it at that time, and only to say `accumulateReward(uint32)` or `crossLmTick(int24,bool)`, without ether. The pool is shut each time, and no such call is refused.
* It is still shut when it starts to pay.
* It sends the token that goes out to whom the caller names, just as much as the caller is told. Then it calls the caller. By the end it has at least as much more of the other token as the caller is told to pay, by what that token says.
* The caller chose which token goes in.
* After that it only opens.

Here a run isn't followed as a whole but in [legs](https://github.com/adshao/perch/blob/main/evm/lifter/README.md): it is cut at 69 places, which [Laps.antt](proofs/src/Laps.antt) lists with what is so there. Each way from one to the next is checked, so a run may be of any length.

## What is assumed

* The EVM does what [the lifter's model](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says) says. A call has enough gas, or it's undone.
* For `collect`, `collect-protocol`, `flash` and `swap`: others change the pool's storage only by calling it, not through `observe`, and only as `every-shut` proves of each such call. That is `Left_alone`.
* For these four and `every-shut`: the pool has a price, so `initialize` was called.
* For `mint` and `burn`: the call takes fewer than 2^23 - 1 instructions.
* **Hashes.** For `collect` the slot with what is owed on the caller's position isn't among the first 2^17, and for `burn` not among the first 2^16. This is asked beforehand, of this one hash. `swap` says instead: or one of a few inputs of this run has a hash that is 0, 1 or 65544, or less than 2^64 before one of these. Which inputs is part of the theorem: `HASHES` in [Laps.antt](proofs/src/Laps.antt) has one entry, the key of a tick in the mapping at slot 6, and `Hashed_any` in the lifter's `Legs.antt` takes it only with the values that it has at the start and where this very run comes to one of the 69 places. For each of them the chance is about 2^-190. `swapped0` in Swap.antt proves of an example that the exception is false there, so that the trade is what is left. The other theorems speak of no hash, and none allows two equal ones.

## What is not proved

* How `mint`, `burn` and `swap` come to their amounts: that these follow from the price and the liquidity, that a swap gets no more than the price allows, and that liquidity can be taken out for what was paid for it.
* What the steps of a swap write, but that the pool is shut and `lmPool` stays. So nothing is said of what a swap gives to the protocol, nor that its price isn't 0 afterwards. While it isn't, no call opens the pool that is shut.
* That a change of a position leaves all others alone, and what the callbacks are told.
* `initialize`, `observe` and `increaseObservationCardinalityNext`, but that the last does nothing while the pool is shut.
* That a call goes through when it should.
* The factory, `lmPool`, and all other pools. Others have the same code but for the values that the constructor writes in.

## Mistakes

`plant` puts 12 mistakes into the source, one at a time, and the proofs refuse each. Seven are in what PancakeSwap changed, such as a part of one half for the protocol, a `setLmPool` for anybody, and a pool that is open while `lmPool` is called. The unchanged source isn't refused, nor is one in which `setLmPool` writes no event, so that the code has only moved.

A refusal only counts if `pool.py` also proves that the check comes out as `false`, so it isn't a limit that was met. For the mistakes in `swap` it proves too that the runs still go from post to post and write to no hash that isn't listed, so it isn't the posts or the list that no longer fit.
