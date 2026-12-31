# Olympus' MonoCooler

People put gOHM into the MonoCooler as collateral and borrow USDS against it. The contract keeps the collateral of each account and the total. The gOHM itself is at DLGTE, a module of Olympus that lets people delegate its votes and keeps its own books of whose it is.

Nothing here is written in Rattle. This is a proof about the bytecode that Olympus deployed.

## What is proved

Two things, each of every address, every state and every call that isn't undone:

1. **No call brings the books apart.** The collateral of all 2^160 addresses together and the total change by the same amount. So do the collateral of any one address and what DLGTE holds for it. No function is left out.
2. **Nobody's collateral gets less without leave.** After any call but one to `batchLiquidate`, an address has no less collateral than before, or the call is a `withdrawCollateral` that names this address, made by the address itself or by someone whose leave to act for it hasn't run out.

Both kernels accept both for the whole code, 23,369 bytes with 51 functions, at `0xdb591Ea2e5Db886dA872654D58f6cc584b68e7cC` on Ethereum, as it was on 24 December 2026. The code is what the verified source compiles to, but for what the constructor writes into it and the hash of the source at its end, which never runs. The proof takes about four minutes.

```sh
export MONOCOOLER=record.json                    # the verified source, only read: nothing of Olympus' own code is run
export SOLC_0_8_15=path/to/solc-0.8.15           # or where Foundry keeps it
curl -o record.json 'https://sourcify.dev/server/v2/contract/1/0xdb591Ea2e5Db886dA872654D58f6cc584b68e7cC?fields=stdJsonInput'
cast code 0xdb591Ea2e5Db886dA872654D58f6cc584b68e7cC --rpc-url URL >monocooler.hex
python3 monocooler/backing.py monocooler.hex prove
python3 monocooler/backing.py monocooler.hex plant             # all mistakes, or only those with the numbers that follow
```

The rules are stated for any contract that keeps a number for each address, their total, and what they stand for at another contract: [the books](rule/src/Backed.antt) and [who may take something out](rule/src/Lasting.antt). `hints.py` has guesses about the runs, so that these need not be searched for each time. Nobody has to trust them: with a wrong one the proof doesn't go through.

## What is assumed

* **DLGTE never lets anybody call back.** While it books collateral in or out, or changes delegations, nobody changes the MonoCooler's storage. **Without this the first rule is false.** `withdrawCollateral` reads what the account has, calls DLGTE, and then writes back what it read, less what is taken out. Collateral that came or went in between would be lost from the account's number, but not from the total. `batchLiquidate` relies on it too. We read the source of the module that was installed on 24 December 2026, `0xd3204ae00d6599ba6e182c6d640a79d76cdaad74`. It calls only its escrows, their factory and gOHM, none of which call users. That is read, not proved.
* **DLGTE books what it is told to,** no more and no less, for the address it is told, or it fails.
* Olympus can install another DLGTE. Then all of this is asked of that one, and "what DLGTE holds" is what all of them hold together.
* gOHM, OHM, the staking contract, the minter and the treasury borrower may call back. Calls to the MonoCooler that are made in between keep to the first rule too, which is what is proved of each call. The second allows that such a call took the collateral out.
* **Keccak has no collisions among what this run hashes,** nor between that and the entries of addresses in the mapping of accounts. Each theorem says: or two different inputs have the same or almost the same hash, or one has a hash that is almost one of the numbers 0 to 10. What these inputs are is said too:
  * `inputs` are the few data listed in `vault`, ten for the first rule and nine for the second, with the values that they have where this very run comes. For the second rule, so is the entry of the address that is asked about.
  * One of two such inputs is always of `inputs`. For the second rule the other is too. For the first it may also be the entry of any of the 2^160 addresses, because that rule speaks of the sum over all of them, and so may one whose hash is almost a number.

  So the exception isn't always true: `backed0` and `lasting0` in [Examples.antt](rule/src/Examples.antt) prove of an example that it is false there. By an estimate, which isn't proved, the first rule's comes about once in 2^31 for each of `inputs` and once in 2^32 for each of the numbers, because "almost" means less than 2^64 apart. For two hashes that are quite the same it would be once in 2^96.
* The model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says).

## What is not proved

* **Nothing is said of the gOHM that moves.** That as much comes in or goes out as is booked isn't proved, nor to whom it goes.
* **Liquidations.** The books stay together, but that `batchLiquidate` only takes from accounts above the liquidation LTV isn't proved. Nor is anything about the LTV when somebody borrows or withdraws.
* **The debt.** One would like the total debt to change by exactly what is borrowed and repaid, besides interest. That is false by rounding: each account's debt is rounded up, so together they can be a little more than the total, which stops at 0. Two accounts that borrow 1000.544461693100611747 and 1000.437666554764512283 USDS when the interest index is 1, and repay when it is 1.000000000131125856163702966, pay back 1 wei more than the total falls by. This is worked out from the source, not run. A comment in the source says as much.

## Mistakes

`backing.py plant` plants 15 mistakes in the source, such as a total that isn't raised, an account that keeps what it withdrew, or a leave that never runs out. The check of the rules fails for each, in the function where the mistake is, and doesn't without a mistake.

One of them may do no harm: without its own test of how much an account has, `withdrawCollateral` would still be stopped by a DLGTE that never pays out more than it holds. Neither rule relies on that, so the check fails.
