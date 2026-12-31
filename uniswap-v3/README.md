# Uniswap v3 in Rattle

This follows the pool and the factory of [Uniswap v3](https://github.com/Uniswap/v3-core), an exchange where each account chooses the range of prices for its liquidity, as two projects of [the perch tool](https://github.com/adshao/perch/blob/main/evm/tool/README.md). It isn't deployed anywhere, and isn't for production. The original is under the GNU General Public License 2.0 or later since April 2023, so this folder is too, except for `full.rt` and `tick.rt`, which are under the MIT license, and the comparison, which shares a file with [that of v2](../uniswap-v2/README.md) and is under version 3.0 or later.

| | Bytes in Rattle | Bytes of the original |
|---|---|---|
| [Pool](pool/src/contract.rt) | 21,352 | 22,142 |
| [Factory](factory/src/contract.rt), with the pool's code in it | 24,092 | 24,535 |

Ethereum allows 24,576. Functions, events, reasons and storage are the original's. The addresses of pools aren't, since they depend on the code.

```sh
export V3_CORE=path/to/node_modules/@uniswap/v3-core
bash uniswap-v3/check.sh      # a minute and a half
python3 uniswap-v3/plant.py   # three minutes

export V3_SOURCE=path/to/v3-core            # a clone of the repository
export NODE_MODULES=path/to/node_modules    # with what its package.json asks for
bash uniswap-v3/suite.sh                # a minute, with what check.sh left in out
```

* `check.sh` compiles both, and runs the same random histories of calls on each version, at the same address. The original's bytecode is the one in Uniswap's npm package. The hash of the pool's is the `e34f199b…8b54` from which routers compute the addresses of pools. Tokens answer nothing, `false` or nonsense, keep a part of what is sent, or call back. Whoever pays gives too little or too much, times pass 2^32, and some pools have nearly all the liquidity they can hold. [Twin.t.sol](test/Twin.t.sol) compares every result, reason, event, changed slot and call to another contract.
* `suite.sh` runs Uniswap's own tests of the pool, the factory and the router on both, on Foundry's chain. This runs code by others, and hundreds of npm packages, so do it only in a sandbox. `make` doesn't. Both pass all 477. Tests of gas and of the size of the code are left out, and so are those of the original's libraries, which this version doesn't have. The tests set the pool's clock, so they deploy a copy of the pool that has one: [prepare.py](suite/prepare.py) says what differs.
* `plant.py` plants 42 mistakes in the Rattle source. The comparison finds all but one, which changes nothing.

## Where it differs

* Solidity 0.7 burned all of the gas for a division by zero, or for an item that a list doesn't have. This refuses, and gives the rest back.
* The original leaves random bytes after the end of a reason, up to the next word. This leaves zeros.

## What is proved

[The proofs](pool/proofs/src) are about the pool's bytecode, not its source, and two kernels check them. They hold for any call, by anybody, whatever the tokens and all other contracts do.

```sh
perch prove uniswap-v3/pool    # a minute
python3 uniswap-v3/pool/original.py                 # the same for the original, with V3_SOURCE
python3 uniswap-v3/pool/plant.py                    # some minutes
python3 uniswap-v3/pool/original.py plant
```

| Theorem | What it says |
|---|---|
| `every-shut` in `Shut.antt` | While one of the pool's functions runs, no other call changes anything in its storage, except that nothing is said of `observe`. |
| `collect` in `Collect.antt` | A call that isn't undone pays what the pool owes on the caller's own position, to whom the caller names: of each token what they ask for, or all that is owed if that is less. |
| `collect-protocol` in `Owner.antt` | The same for what is owed to the protocol, with one unit left if all is asked for. The caller is whom the factory names as its owner. |
| `mint` in `Mint.antt` | A call that isn't undone asks the pool's own code for a change of just the position that the caller names, by just the liquidity that was asked for, and is told what that code says it is worth of each token. By the end the pool has at least so much more of each. |
| `burn` in `Burn.antt` | The same for the caller's own position, and with less liquidity. What the pool owes on it then grows by just what the caller is told that this is worth. No token moves. |
| `swap` in `Swap.antt` | A call that isn't undone sends the token that goes out to whom the caller names, just as much as the caller is told. By the end the pool has at least as much more of the other token as the caller is told to pay. |
| `flash` in `Flash.antt` | A call that isn't undone lends what was asked for to whom the caller names. By the end the pool has at least what it had of each token, and the fee: this share of a million of the loan, rounded up. The liquidity and the protocol are given just what came in, in the parts that the pool has for them. |
| `set-fee-protocol` in `Owner.antt` | The caller is that owner. Each of the two parts is 0 or from 4 to 10. Nothing else in the storage changes. |

`Settled` in [`Pay.antt`](pool/proofs/src/Pay.antt) says all of what the two that pay do. The slot with what is owed gets less by just what is paid, and before the token is called. Each token gets at most one call, `transfer` with this amount, while the pool is locked, and doesn't fail or answer `false`. The rest of the storage stays, and nothing else is sent to other contracts, except for the question who the owner is.

`Lent` in [`Flash.antt`](pool/proofs/src/Flash.antt) says the same of a loan, step by step: the pool was open and is shut until the end, it asks both tokens what it has, sends at most one `transfer` to each, calls who asked for the loan, and asks both tokens again. What it has is what the tokens say then. If they lie, only those who trust them lose.

The three that trade say the same step by step. `Minted`, `Burned` and `Swapped` name what the pool's own arithmetic leaves, and then all that happens after it: the pool is shut while others are called, sends at most one `transfer`, asks a token what it has just before it calls who asked for the trade, and again after that. `burn` calls nobody.

That arithmetic is [a stretch of the bytecode](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#stretches) for each: the change of a position for `mint` and `burn`, and the loop over the ranges of prices for `swap`. The theorems say that it ran, for the first two also for which position and with which change of the liquidity, that it called nobody, and that the two amounts are those that it gave. They don't say how it comes to these amounts, nor what it writes.

The fee and what each unit of liquidity earns are products of up to 512 bits, divided by a word. [`Full.antt`](pool/proofs/loops/Full.antt) proves the trick by which `FullMath.mulDiv` does that: it gives the floor of a·b/d for all words, or refuses if that has more than 256 bits. It isn't followed on each way but [has a proof of its own](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#parts).

What is assumed:

* The EVM does what [the lifter's model](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says) says. A call has enough gas, or it's undone.
* Other contracts change the pool's storage only by calling it, and not through `observe`. As `every-shut` proves this of each other call, it holds for calls in calls, however deep.
* The pool has a price, so `initialize` was called.
* For `mint`, `burn` and `swap`: the call takes fewer than 2^23 - 1 instructions. A transaction on Ethereum has at most 2^24 gas, so only one whose instructions cost two gas or less on average could take more, and nearly all cost at least three.
* A position isn't stored in the first 65,536 slots. Its slot is a hash, so it is by a chance of 2^-240.

`pool/plant.py` plants 55 mistakes in the source in Rattle, and the proofs refuse each.

## The same rules for the original

The same proofs hold for the bytecode of the original, made by solc 0.7.6. `original.py` compiles the source in `V3_SOURCE`, and stops unless the code that creates a pool has the hash `e34f199b…8b54`, from which routers compute the addresses of pools.

Solidity writes the factory, the tokens and the fee into the code, so each pool has its own. The proofs are about the pool of USDC and WETH that takes 0.05%, at [`0x88e6…5640`](https://etherscan.io/address/0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640). `original.py` computes this address from the code. For another pool, change the constants there and in [`other.antt`](pool/proofs/loops/other.antt).

`plant` plants 57 mistakes in the original's Solidity source, and the proofs refuse each.

## What is not proved

* How `mint`, `burn` and `swap` come to their amounts: that these follow from the price and the liquidity, that a swap gets no more than the price allows, and that liquidity can be taken out for what was paid for it. A mistake in these formulas would not be found here. `check.sh` compares them with the original's, on random calls.
* That the change of a position leaves all other positions alone, and what the loop of a swap writes.
* What the callbacks are told. The theorems only say which function is called, and of whom.
* That `observe` changes nothing. It only reads, but it goes through a list of any length.
* That a call goes through when it should. The theorems are about calls that aren't undone.
* How much a position has earned. What `burn` adds to what is owed is proved, and that it's paid out once, but not the fees that the change of a position adds.
* Anything about the factory.

These proofs found no mistake in Uniswap v3.
