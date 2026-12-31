# Uniswap v2 in Rattle

This follows the pair and the factory of [Uniswap v2](https://github.com/Uniswap/v2-core), an exchange, as two projects of [the perch tool](https://github.com/adshao/perch/blob/main/evm/tool/README.md). It isn't deployed anywhere, and isn't for production. The original is under the GNU General Public License 3.0 or later, so everything in this folder is too.

| | Bytes in Rattle | Bytes of the original |
|---|---|---|
| [Pair](pair/src/contract.rt) | 9,549 | 11,293 |
| [Factory](factory/src/contract.rt), with the pair's code in it | 11,657 | 13,978 |

Functions, events, reasons and storage are the original's. The addresses of pairs aren't, since they depend on the code.

```sh
export V2_CORE=path/to/v2-core    # with its build folder, and node_modules for suite.sh
bash uniswap-v2/check.sh      # a minute
bash uniswap-v2/suite.sh      # with what check.sh left in out
python3 uniswap-v2/plant.py   # two minutes

perch prove uniswap-v2/pair   # half a minute
python3 uniswap-v2/pair/plant.py                   # a minute and a half
python3 uniswap-v2/pair/original.py                # a minute: the same proofs for the original's bytecode
python3 uniswap-v2/pair/original.py plant          # five minutes
```

* `check.sh` compiles both, and runs the same random histories of about 40 calls on each version, at the same address. The original's bytecode is the one on Ethereum: its hash is the `96e8ac42…845f` that Uniswap's router has. Tokens answer nothing, `false` or nonsense, keep a part of what is sent, or call back. [Twin.t.sol](test/Twin.t.sol) compares every result, reason, event, changed slot and call to another contract.
* `suite.sh` runs Uniswap's own tests on both, on Foundry's chain. Both pass all 30. Two more want an exact amount of gas, and are left out.
* `plant.py` plants 31 mistakes in the Rattle source. The comparison finds all but three, which change nothing.

## Where it differs

* Solidity 0.5 burned all of the gas for a division by zero, or for an item that a list doesn't have. This refuses, and gives the rest back.
* The original leaves random bytes after the end of a reason, up to the next word. This leaves zeros.

## What is proved

[The proofs](pair/proofs/src) are about the pair's bytecode, not its source, and two kernels check them. They hold for any call, by anybody, in any state, and whatever the tokens, the receiver of a swap and all other contracts do.

| Theorem | What it says of a call that isn't undone |
|---|---|
| `swap-fair` in `Swap.antt` | With `in` as what the pair has more of a token at the end than was left after the payment: `(1000 x - 3 in0) * (1000 y - 3 in1)` is at least a million times the product of the old reserves. So the product never gets smaller. Nobody takes all of a reserve. |
| `mint-fair` in `Shares.antt` | A share stands for no less of either reserve than before, except for what the protocol gets, and that is exactly the fee of the white paper. The first shares are no more than the root of the product. |
| `burn-fair` in `Payout.antt` | What is paid of each token is no more than the part that the burned shares are of the supply. The supply gets smaller by just these shares. |
| `every-call` in `Every.antt` | While the pair is locked, no call changes the reserves, the prices, the supply or the lock. Only `mint` and `burn` ever change the supply, only these, `swap` and `sync` the reserves, only `initialize` the tokens, and nothing the factory. |
| `begun-by-factory` in `Begin.antt` | `initialize` was called by the factory. |

`every-call` assumes the same of what other contracts do: that they change the pair's storage only by calling it. As it then proves this of each call, it holds for calls in calls, however deep. `pair/plant.py` plants 14 mistakes in the source in Rattle, and names the theorem that then fails.

What is assumed:

* The EVM does what [the lifter's model](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says) says. A call has enough gas, or it's undone.
* No balance, nonce or allowance that the call uses is stored in the first 65,536 slots. Their slots are hashes, so one is by a chance of 2^-240.
* The balances are what the tokens say. A token that lies can still take the other one.

The square root is the only loop. [`Root.antt`](pair/proofs/loops/Root.antt) proves by induction what it gives, and that its square is no more than the number.

## The same rules for the original

The same proofs hold for the bytecode of the original, made by solc 0.5.16. All theorems in the table are about both.

`original.py` compiles the source in `V2_CORE`, and stops unless the code that creates a pair has the hash `96e8ac42…845f`. Uniswap's router on Ethereum finds the pairs by that hash. So this is the bytecode of every pair that Uniswap's factory made there.

Four things are written in another way, and the checks accept both:

* The original writes the two reserves and the time one after the other into the same word, with a mask for each.
* Its library subtracts first, and then looks whether that gave more.
* It gives 0 without multiplying if the second number is 0.
* It asks whether it divides by zero in the square root, and would burn all gas. [`other.antt`](pair/proofs/loops/other.antt) proves that this never happens, and that the loop gives the same as ours.

`plant` plants 23 mistakes in the original's Solidity source, and the proofs refuse each.

## What is not proved

* That a call goes through when it should. The theorems are about calls that aren't undone, so a pair that refuses everything would satisfy them.
* That a payout goes to the right account, that shares move as they should between accounts, and the sums of prices for oracles.
* Anything about the factory.

These proofs found no mistake in Uniswap v2. For what they say, there is none in the deployed pairs. They also don't rule out what is known of it: who gives the first liquidity can make shares so dear that later small deposits are rounded away.
