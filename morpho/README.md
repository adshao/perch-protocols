# Morpho Blue in Rattle

This follows [Morpho Blue](https://github.com/morpho-org/morpho-blue), a lending protocol, as a project of [the perch tool](https://github.com/adshao/perch/blob/main/evm/tool/README.md). It isn't deployed anywhere, and isn't for production.

The original is Copyright 2023 Morpho Association. It was under the Business Source License 1.1 until 1 January 2026, and is under the GNU General Public License 2.0 or later since. So everything in this folder is under the GPL too.

It has 17,347 bytes, and the original's functions, errors, events and storage layout.

```sh
export MORPHO=path/to/morpho-blue FORGE_STD=path/to/forge-std
bash morpho/check.sh     # a few minutes
bash morpho/suite.sh     # with what check.sh left in out
python3 morpho/plant.py  # two minutes

perch prove morpho   # half a minute
python3 morpho/plant_proofs.py            # five minutes
python3 morpho/plant_rules.py             # ten minutes
python3 morpho/original.py                # a minute: the same proofs for the original's bytecode
```

* `check.sh` compiles it, and runs the same random histories on both contracts. Every other account is hostile now and then: tokens answer nothing, `false` or nonsense, rates and prices are any number, and whoever is called calls back. [Twin.t.sol](test/Twin.t.sol) compares every result, error, event, written slot and call to another contract.
* `suite.sh` runs Morpho's own 145 Foundry tests on both. Both pass all.
* `plant.py` plants 25 mistakes in the Rattle source. The comparison finds all but one, which changes nothing.

## Where it differs

If a signature's `v` has more than 8 bits, the original first checks the deadline and the nonce, and this refuses at once. Both refuse.

## What is proved

[The proofs](proofs/src) are about the bytecode, not its source, and two kernels check them. They hold for any call, by anybody, in any state, and whatever tokens, oracles, rate models and all other contracts do. [Every.antt](proofs/src/Every.antt) has the theorems, one for each function.

Morpho has no lock: whoever it calls may call it back. So the rules are about each stretch of its own writes between two calls to others. `from_start_to_end` joins the stretches, if what others do in between keeps to the rules too, as calls to these functions do, but for a liquidation with a bad debt.

| Rule | Functions |
|---|---|
| A share of the supply is never worth less than before | All, but for a bad debt in `liquidate` |
| A share of the debt gets dearer by no more than the interest: what the rate that the model gave, for the time since the last update, comes to. So no loan or payment costs other borrowers anything | All, as long as something is owed |
| A bad debt is written off only if the borrower has neither collateral nor debt left. The suppliers then lose no more than the borrower's last shares of the debt come to, rounded up | `liquidate` |
| No more is lent than was supplied, and the fee stays at a quarter of the interest or less | All |
| The totals of shares change by just as much as the shares of all holders together | All |
| Every token that goes out or comes in is in the books: Morpho never comes to owe more of a token than it asked for and got. A flash loan has to come back | All, and `flashLoan` |
| Only the holder of a position, or whom they have allowed, takes from it | `withdraw`, `borrow`, `withdrawCollateral` |
| The position is healthy afterwards, by the price that the oracle gave | `borrow`, `withdrawCollateral` |
| The position was unhealthy, by that price and with the interest until now | `liquidate` |
| No other slot is written | All, `setOwner`, `setFeeRecipient`, `enableIrm`, `enableLltv`, `setAuthorization`, and nine that only read |

`python3 morpho/plant_proofs.py` plants 28 mistakes about money in the source, such as a share rounded the wrong way or a second too much of interest. The proofs refuse each, and it names the theorem that fails.

What is assumed:

* The EVM does what [the lifter's model](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says) says. A call has enough gas, or it's undone.
* Different keys have hashes that aren't within a few slots of each other. `hashes` in [Calls.antt](proofs/src/Calls.antt) lists which.
* The fee is no more than a quarter when the call starts, as it always is, and the lists of holders are complete (`Holders`).
* A token does what it was asked to. One that keeps a part of what is sent leaves Morpho with less than its books say. The original has the same limit, and says so.
* Tokens are only counted from one stretch to the next (`never_owes_more`) if others leave these books alone meanwhile.

## The same rules for the original

The same proofs hold for the bytecode that Solidity makes of the original. Not a word of them differs: they are about what a contract does with a call, and [one small module](https://github.com/adshao/perch/blob/main/evm/lifter/reading) says how to read the code of each compiler.

```sh
python3 morpho/original.py         # a minute
python3 morpho/original.py plant   # five minutes
```

`original.py` compiles the source in `MORPHO` with its own settings (solc 0.8.19, for the EVM of Paris) and fills in the domain of the signatures for Ethereum and Morpho's address there. The lifter reads the 15,582 bytes without any help from the compiler, and both kernels check every theorem in the table for them. What is assumed is the same too.

`plant` plants 30 mistakes in the original's Solidity source, and the proofs refuse each. So they do depend on what the source says.

**This is the bytecode on Ethereum.** What two public nodes gave for `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb` in December 2026 has 15,623 bytes, with the Keccak hash `fa259fa3…02ef8c`. The first 15,570 are all of its code, and are the same as those made here. Only the compiler's note after them differs, which never runs. `original.py` compares the hash of the code. The proofs were also checked for the deployed bytes themselves, with their note:

```sh
cast code 0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb --rpc-url URL > deployed.hex
perch prove morpho --of deployed.hex
```

**These rules found no mistake in Morpho Blue.** For what they say, that now is a proof, and not only a test. It has the same gaps as the proof of the version in Rattle, which are below.

[Rules.t.sol](test/Rules.t.sol), a part of `check.sh`, also works out the same rules anew after each random call to the original. In 9,000 random histories of about 40 calls, with hostile tokens and calls from inside of calls, the original broke none. `plant_rules.py` plants the 28 mistakes above, and this test finds each within 600 histories. It shows that the rules mean on a running contract what the proof says that they mean.

## What is not proved

* That a call goes through when it should. The theorems are about calls that aren't undone.
* `setAuthorizationWithSig`, `DOMAIN_SEPARATOR` and `extSloads`. The first two read a word that is stored in the code, and the last has a loop.
* That events and answers are right. These are only compared with the original's.
* What a bad oracle, a bad rate model or a market nobody should use costs. Morpho's owner allows rate models, and whoever makes a market picks its oracle.
