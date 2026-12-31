# Polymarket's exchange

Traders sign orders, and Polymarket's operator matches them on chain. The exchange keeps one word for each order that has begun: how much of it is left, and whether it is filled. This word is all that keeps an order from being filled twice.

Nothing here is written in Rattle. This is a proof about the bytecode that Polymarket deployed.

## What is proved

**Once an order has begun, no call makes more left of it, makes it look new again, or changes the word of one that is filled or taken back.** It holds for every order and every call, in any state, and whatever tokens, wallets and other callers do in between.

Both kernels accept it for the whole code, 21,037 bytes with no function left out, of the two exchanges that Polymarket's documentation named on 24 December 2026. Both are on Polygon and can't be upgraded:

| Exchange | Address |
| --- | --- |
| CTF Exchange | `0xE111180000d2663C0091e4f400237545B87B996B` |
| Neg Risk CTF Exchange | `0xe2222d279d744050d28e00520010520000310F59` |

The code is what commit `ccc0596` of ctf-exchange-v2 compiles to, but for what the constructor writes into it and the hash of the source at its end, which never runs. The proof takes about half a minute for each.

`fills.py plant` plants 12 mistakes in the source, such as an amount that isn't compared with what is left, or an approval that renews a filled order. The check of the rule fails for each, in the function where the mistake is, and doesn't without a mistake.

```sh
export EXCHANGE=path/to/ctf-exchange-v2 SOLADY=path/to/solady    # only read, nothing of theirs is run
export SOLC_0_8_34=path/to/solc-0.8.34                           # or where Foundry keeps it
cast code 0xE111180000d2663C0091e4f400237545B87B996B --rpc-url URL >exchange.hex
python3 polymarket/fills.py exchange.hex deployed
python3 polymarket/fills.py exchange.hex plant
```

The [rule](rule/src/Latching.antt) is stated for any contract that packs what is left of an order and whether it is filled into one word of a mapping. `cuts.json` only says where to cut the runs, so that this need not be searched for each time. Nobody has to trust it.

The idea isn't new. In August 2026 Certora verified rules about the filling of orders in ExchangeV3, another exchange of Polymarket's. One of them says more than this one: that all fills of an order together never exceed what was signed. Quantstamp and Cantina audited the exchanges here in March 2026, and we found no formal verification of them.

What is assumed:

* Calls that others make to the exchange in between keep to the rule too, which is what is proved of each call.
* Keccak has no collisions among what this run hashes. The theorem says: or two different inputs of `inputs` have the same or almost the same hash, or one has a hash that is almost a word of the contract's own. `inputs` are the entry of the order that is asked about, and the nine data listed in `desk`, with the values that they have where this very run comes. These are few, so the exception isn't always true: `latched0` in [Latching.antt](rule/src/Latching.antt) proves of an example that it is false there.
* Nobody sends or gives back 4 GiB of data, and the model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says).

## What is not proved

This is only a part of "no order is filled for more than was signed":

* **Nothing is said of money.** That what is moved is what is taken off the record isn't proved, nor anything of prices, rounding, fees, signatures, or of who may match orders.
* Nothing is said of an order that hasn't begun. If a fill never wrote its word, this rule wouldn't notice.
* The word has 248 bits for what is left. An order for 2^248 or more would lose its highest bits.
* The contracts that hold most of the money, for the conditional tokens and the collateral, aren't looked at.
