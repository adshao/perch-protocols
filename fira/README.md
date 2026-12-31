# Fira's market with a liquidation after the end

Fira's USLLendingMarket is a changed copy of [Morpho Blue](../morpho/README.md), a contract for loans against collateral. Its collateral has an end, and some time after that, one address that the owner names may settle any debt with `liquidateExpiredUSL`. If the collateral isn't worth enough by then, the suppliers bear the rest.

Nothing here is written in Rattle. This is a proof about the bytecode that Fira deployed: all 17,201 bytes at `0xa428723eE8ffD87088C36121d72100B43F11fb6A` on Ethereum, as they were at block 26702823, with the Keccak hash `5612fbce…df7a90`. The verified source compiles to exactly these.

```sh
export FIRA=record.json        # the verified source, only read: nothing of Fira's own code is run
export SOLC=path/to/solc       # version 0.8.30, or where Foundry keeps it
curl -o record.json 'https://sourcify.dev/server/v2/contract/1/0xa428723eE8ffD87088C36121d72100B43F11fb6A?fields=stdJsonInput'
python3 fira/market.py prove
python3 fira/market.py plant             # all mistakes, or only those with the numbers that follow
cast keccak $(cast code 0xa428723eE8ffD87088C36121d72100B43F11fb6A --rpc-url URL)
```

The proof takes about a minute, and all mistakes together two. The last line gives the hash of what is deployed, which `market.py` compares.

## Where the proofs are from

They are adapted from [those of Morpho](../morpho/proofs/src). [`proofs/src`](proofs/src) has only the modules that are new or changed. `market.py` takes the others, which are Checks, Market, Prices, Repaying and Runs, from `../morpho`, and writes one more, Quiet. So a change there can break these proofs.

Morpho Blue is Copyright 2023 Morpho Association, and is under the GNU General Public License 2.0 or later. So are the proofs. `source.py` quotes lines of Fira's source, which is under version 3.0 or later, and so is that file.

## What is proved

Both kernels check it, for any call, by anybody, in any state, whatever tokens, oracles, rate models and all other contracts do. [Every.antt](proofs/src/Every.antt) has a theorem for each function but `setAuthorizationWithSig` and `extSloads`, which are in Signing and Quiet.

The contract has no lock: whoever it calls may call it back. **So the rules hold for each stretch of its own writes between two calls to others.** `from_start_to_end` joins the stretches, if what others do in between keeps to the rules too.

| Function | What holds if the call isn't undone |
|---|---|
| All that touch a market | The totals of shares change by just as much as the shares of all holders together. No more is lent than was supplied, if that was so before. The fee stays at a quarter of the interest or less. A share of the debt gets dearer by no more than the interest, as long as something is owed. The contract never comes to owe more of a token than it asked for and got. No slot is written but those of this market, of the user and of whoever takes the fee |
| All of these but `liquidate` and `liquidateExpiredUSL` | A share of the supply is never worth less than before |
| `supply` | The market lets anybody supply, or it names the caller |
| `withdraw`, `borrow`, `withdrawCollateral` | The caller holds the position, or is allowed to act for the holder |
| `borrow`, `withdrawCollateral` | The position is afterwards within the limit for liquidation, and within the lower limit for loans if the market has one, by the price that the oracle gave |
| `liquidate` | The position was unhealthy. A bad debt is written off only if the borrower has neither collateral nor debt left |
| `liquidateExpiredUSL` | See below |
| `createMarket`, `setFee`, `setOwner`, `setUslLiquidator`, `setFeeRecipient`, `enableIrm`, `enableLtv`, `enableLltv` | The caller is the owner. The last six write one slot |
| `flashLoan` | It writes nothing, and what it sends out comes back |
| `setAuthorization` | It writes one slot, which says whom the caller allows |
| `setAuthorizationWithSig` | It writes only a nonce and entries of who may act for whom ([Signing.antt](proofs/src/Signing.antt)) |
| The 14 functions that only read, `extSloads`, and calls to no function | They write nothing |

### `liquidateExpiredUSL`

`Forced` and `Settled` in [Expiry.antt](proofs/src/Expiry.antt) say all of this:

* The caller is `uslLiquidator`, and the time is at least the end that the collateral reports and the market's grace period.
* D is the borrower's debt with the interest until now, rounded up. The interest is zero only if the market has no rate model or no time has passed. With the oracle's price p, and i = 1 + the market's incentive, R = ⌈⌈D · i⌉ / p⌉ is the collateral that is needed.
* If the borrower has that much, R is seized and D is repaid. If not, all of the collateral C is seized, and ⌈⌈C · p⌉ / i⌉ is repaid, which is no more than D.
* The borrower then has no debt, and what is left of the collateral. The shares of all debts fall by just those that the borrower had.
* **The supply falls by exactly the part of D that isn't repaid,** besides the interest that it earns. But for that part, no share of the supply loses anything.
* After that nothing is written. The contract sends the seized collateral to the caller, tells the caller if it asked for that, and takes from it what is repaid.
* Nobody else's position changes, but for the shares of whoever takes the fee on the interest.

**Nobody can call this function at present:** `uslLiquidator` was 0 at block 26702823. The owner can name one.

## What is assumed

* The model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says). A call has enough gas, or it's undone.
* Different keys have hashes that aren't within a few slots of each other. `hashes` in [Calls.antt](proofs/src/Calls.antt) lists which.
* The fee is no more than a quarter when the call starts, and the lists of holders are complete (`Holders`).
* A token does what it was asked to.

## What is not proved

* **Whose permission `setAuthorizationWithSig` sets.** That the entry is the signer's isn't proved, nor that a signature is asked for.
* **That oracle, rate model and collateral tell the truth.** The price, the rate and the end are what they answered.
* **That a call goes through when it should.** In `liquidateExpiredUSL`, rounding can make the amount to repay one more than D if the collateral is worth just less than what is needed. Then the call is undone. This is worked out from the source, not run. Adding a little collateral for the borrower should end it.
* That events and answers are right.
* That interest is added whenever time has passed, but for `liquidateExpiredUSL`. The other rules let it be zero.
* What a market costs whose terms nobody should accept, such as its limits, its grace period or its incentive.

## Mistakes

`market.py plant` plants 14 mistakes in the source, such as a bad debt that stays in the supply, a grace period that is left out, or a whitelist that nobody asks for. The proofs refuse each, in the theorem about the function where the mistake is, and accept the source without one.
