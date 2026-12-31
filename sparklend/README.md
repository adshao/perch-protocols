# SparkLend

SparkLend is a copy of [Aave v3](../aave-v3/README.md) on Ethereum, where people lend and borrow against collateral. Who has how much is kept by two tokens for each asset: an AToken has the shares of deposits, and a VariableDebtToken those of debts at the variable rate. The pool says what a share is worth, and that never falls.

Nothing here is written in Rattle. These are proofs about the bytecode that Spark deployed. On 24 December 2026, at block 26703004, the pool at `0xC13e21B648A5Ee794902342038FF3aDAB66BE987` listed 20 assets, and all of them used the same two contracts behind their proxies. Behind the pool's own proxy is another contract, which runs the code of seven libraries, at the addresses that are written into it:

| | Address | Bytes |
|---|---|---|
| AToken | `0x6175ddEc3B9b38c88157C10A01ed4A3fa8639cC6` | 13,783 |
| VariableDebtToken | `0x86C71796CcDB31c3997F8Ec5C2E3dB3e9e40b985` | 9,403 |
| Pool | `0x5aE329203E00f76891094DcfedD5Aca082a50e1b` | 21,754 |
| BorrowLogic | `0x68fB4530e156ED17cB849D19102892B7AF8cbeef` | 22,801 |
| BridgeLogic | `0x813C6C11ac19e7E8aA4148d5C6EDF31a4a160867` | 8,930 |
| EModeLogic | `0xC814B56BAaeE8574C169Cc0226C97466dab68c95` | 5,230 |
| FlashLoanLogic | `0xCC3037F5aef5831730A9AcB1739D0562117314C0` | 10,091 |
| LiquidationLogic | `0xC0816EFC31779C697B18B3B68f1DfBeDe313e1fA` | 16,418 |
| PoolLogic | `0xD072fF8184E873a938cb15B20f2Ad5Cc1a02D8bf` | 9,679 |
| SupplyLogic | `0x4c83d30CE4D0f92A867C2006B33d9b102D29F707` | 15,776 |

The verified sources compile to exactly the bytes of the tokens, and to those of the others but for the hash in the compiler's note at the end, which never runs.

## What Spark changed

We compared the sources with the commit of Aave v3 that [our proofs](../aave-v3/README.md#what-is-proved) are about. The tokens differ only in layout, comments and the name of one error. In the pool there are four changes and no others:

* `flashLoan` can't leave a loan as debt any more: in place of that, the call is undone.
* What a flash loan is given has one word more, `pool`, which nothing reads.
* The pool's revision is 4, so its `initialize` could run again when this code was put in place.
* `getReservesCount` is new. It only reads.

## Try it

```sh
export SPARKLEND=sources                   # a folder with the verified sources, only read: nothing of Spark's own code is run
export SOLC_0_8_10=path/to/solc-0.8.10     # or where Foundry keeps it
mkdir sources
for x in AToken:0x6175ddEc3B9b38c88157C10A01ed4A3fa8639cC6 VariableDebtToken:0x86C71796CcDB31c3997F8Ec5C2E3dB3e9e40b985; do  # and so on, with the names and addresses above
  curl -o sources/${x%:*}.json "https://sourcify.dev/server/v2/contract/1/${x#*:}?fields=stdJsonInput"
  cast code ${x#*:} --rpc-url URL >${x%:*}.hex
done
python3 sparklend/sparklend.py prove AToken.hex VariableDebtToken.hex
python3 sparklend/sparklend.py prove Pool.hex BorrowLogic.hex   # any of the pool's eight codes, but with all eight sources
python3 sparklend/sparklend.py whose *.hex --list               # whose shares a call may change: all ten codes together
python3 sparklend/sparklend.py plant       # all mistakes in the tokens, or only those with the numbers that follow
python3 sparklend/sparklend.py plant-pool  # the same for the pool
python3 sparklend/sparklend.py plant-whose # the same for `whose`
```

The tokens' proof takes less than two minutes, and their mistakes three. The pool's eight take about 40 minutes together on a busy computer, FlashLoanLogic almost half of that. `whose` took 70 minutes for all ten on a very busy computer, 55 of them of processor time. Its 27 mistakes took two and a half hours. `cast implementation ADDRESS` says which contract is behind a proxy.

## Where the proofs are from

They are [those of Aave's tokens](../aave-v3/tokens/proofs), with the address of Spark's pool in place of Aave's, and [the rule for Aave's pool](../aave-v3/pool/rule/src/Rising.antt), with the addresses of Spark's libraries. `sparklend.py` takes them from there, and also uses the scripts beside them. So a change there can break these.

That nobody else can lower your deposit is proved here alone, not for Aave. Its rule and scripts are in [rights/](rights).

## What is proved

Both kernels check all of it.

### The tokens

This is so for any call, by anybody, in any state, and whatever all other contracts do.

| Rule | Theorem |
|---|---|
| Only the pool makes shares of a deposit or a debt and takes them away. They are what the amount is worth at the index that the pool gives, to the nearest whole share, and at least one. For the treasury an amount of zero makes none | `mint-holds`, `burn-holds`, `mintToTreasury-holds` in [Deposits.antt](../aave-v3/tokens/proofs/AToken/Deposits.antt), and the first two for debts in [Debts.antt](../aave-v3/tokens/proofs/VariableDebtToken/Debts.antt) |
| What a burn of deposits pays out is that amount, once, to the one that the pool named | `burn-holds` for deposits |
| In a transfer the one gets the shares that the other loses, also if they are the same. They are what the amount is worth at the index that the pool gave when asked | `transfer-holds`, `transferFrom-holds`, `transferOnLiquidation-holds` in [Transfers.antt](../aave-v3/tokens/proofs/AToken/Transfers.antt) |
| The caller sends their own shares, or what they were allowed to, and then may send that much less. Only the pool can do without, when it sells collateral | the same |
| Whoever borrows for someone else was allowed to, and then may borrow that much less | `mint-holds` for debts |
| The total changes by just as much as the user's shares, and a transfer leaves it as it is | all of these |
| These write no other word, and nothing after the first call that could call back | all of these |
| No other function changes the total, but `initialize`, which sets the token up | `kept`, which `sparklend.py` has [writers.py](https://github.com/adshao/perch/blob/main/evm/lifter/writers.py) make |

The index is what the pool says. Whether it is right isn't part of these rules.

### A share never loses worth

The pool keeps for each asset what a share of a deposit is worth and what a share of a debt at the variable rate is, as two indexes. **No call to the pool makes either less, of any asset, once the call has ended,** but for the three functions named below. So nobody's deposit loses by an index that falls, and nobody's debt does.

`never-falls` says so of all bytes of the pool and of each of the seven libraries, one theorem for each of the eight codes and each index. The pool is proved to run no other code than that of these libraries. The rule holds in any state, for any rates, prices, times and amounts, and with whatever assets, borrowers and receivers of a flash loan. [What is behind it](../aave-v3/README.md#a-share-never-loses-worth) is the same as for Aave.

Left out are `initReserve` and `dropReserve`, with which the configurator puts an asset on the list and takes it off, and `configureEModeCategory`, which writes a name of any length. That only the configurator can call these isn't part of the proof.

### Nobody else can lower your deposit

**If somebody else calls the pool, you have no smaller deposit afterwards and no greater debt, but by what you allowed them to borrow.** This is proved of the bytecode that runs there: the pool, its seven libraries and its two kinds of tokens, joined. It holds in any state and for any prices, if the others that are asked do their part, which is said below.

It is a rule about shares. The tokens keep shares, and what a share is worth is the pool's index. That no call makes a share of a deposit worth less is [the rule before](#a-share-never-loses-worth), so together they say that nobody else can lower what your deposit is worth. That the two are put together is said here in words, and isn't a theorem. A debt's shares are worth more over time too: that is its interest.

There are three exceptions, each for a call that names you:

| The call | Why it may |
|---|---|
| `liquidationCall` with you as the user | It takes your deposit to pay your debt. That you weren't covered isn't part of this rule |
| `rebalanceStableBorrowRate` with you as the user | Anybody may give your debt at a stable rate the rate of today. The pool burns your debt and mints it to you again. So you owe the same, but may pay more interest from then on. The proof says whose debt it is, and not that the amount is the same |
| `flashLoan` and `flashLoanSimple` with you as the receiver | The pool asks the receiver, and takes the loan and the fee from it if it agrees. So a contract that agrees to whoever asks can be made to pay fees |

It is `no-worse-in-shares` in [Whole.antt](rights/parts/Whole.antt), made of `no-worse` for the pool, which `of_pool.py` writes, and [`nobody`](rights/parts/Nobody.antt) for the tokens. It follows from a more general theorem for each function, that has no exception: **a call writes nothing and asks nobody for anything but what is on the list for its function.** The list says which word of whose entry, and which function of which contract with whom in which place. `sparklend.py whose` prints it in words with `--list`. For `supply` it is:

```text
writes asset of word 1 +1,2,3,8
writes uses of word 3 +0 (bits only go on)
asks word 1: transferFrom(caller, aToken of [asset of word 1], ?)
asks aToken of [asset of word 1]: mint(caller, word 3, ?, ?)
```

Whom the pool asks is on the list too. "aToken of [asset of word 1]" is the address that the pool's storage held there in some state of this very call. The proof doesn't assume that it stays the same while others are called. No function on the lists writes the words with these addresses, +4 to +6. Only `initReserve` and `dropReserve` do, and they are left out.

What else anybody can do to you, without lowering your deposit or adding to your debt:

* `supply` for you, or `repay` your debt. A first deposit may also be switched on as cover for your debts. You can switch it off again.
* `mintToTreasury` pays out the fees that the pool has set aside, for any assets. It pays them to the treasury that the token names, and to nobody else.
* `supplyWithPermit` and `repayWithPermit` hand on a signature of the caller. The pool names the caller as its owner. Whom it allows to spend isn't on the list.

#### What the tokens may do

For each function of AToken and VariableDebtToken there is such a list too: whose shares and whose allowance it may change, and by what right. No other function changes anybody's, `initialize` aside, which is left out.

| AToken | Whose shares | By what right |
|---|---|---|
| `mint` | those of the one named second don't fall | the pool asks |
| `mintToTreasury` | nobody's fall | the pool asks |
| `burn` | those of the one named first don't rise | the pool asks |
| `transferOnLiquidation` | those of the one named first don't rise, and those of the second don't fall | the pool asks |
| `transfer` | the caller's don't rise, and those of the one named don't fall | they are the caller's |
| `transferFrom` | those of the one named first don't rise, and those of the second don't fall | what the first allowed the caller gets less by the amount |
| `approve`, `increaseAllowance`, `decreaseAllowance` | nobody's. They change what the caller allows the one named | it is the caller's |
| `permit` | nobody's. It changes what the owner allows, and the owner's nonce | `ecrecover` was asked in this call who signed the owner, the spender, the amount and the deadline, and answered with the owner |

| VariableDebtToken | Whose shares | By what right |
|---|---|---|
| `mint` | those of the one named second don't fall | the pool asks, and what the second allowed the first gets less by the amount |
| `burn` | those of the one named first don't rise | the pool asks |
| `approveDelegation` | nobody's. It changes how much the one named may borrow for the caller | it is the caller's |
| `delegationWithSig` | nobody's. It changes the same for the delegator, and their nonce | as for `permit`, with the one who may borrow, the amount and the deadline signed |

A list says what a call may do, and not what it has to do. So that `transferFrom` and `mint` of a debt for someone else do use up the allowance isn't on the lists, nor how many shares there are for an amount. That is in [the exact proofs](../aave-v3/tokens/proofs), `transferFrom-holds` and `mint-holds`, and the joint proof uses `mint-holds` for a new debt.

What has to be so, besides what is said [below](#what-is-assumed):

* At the address of each library is that library. We compared this with the chain.
* **At the addresses of the two tokens of each asset, a call runs the token's code** in that address's own storage (`Token_at`). In front of each token is a proxy, whose bytecode isn't proved. At block 26,707,801 all 20 assets had the two implementations proved here, behind proxies with one and the same code. Whoever may upgrade the proxies can change that.
* No two of the few hashes that a call names are the same by chance.
* The debt's index that the pool hands to `mint` is at least one ray, as it is from the start. By the rule before it never falls.
* A signature for a token is for chain 1.
* **Being asked for something isn't a way to change what you have in another token** (`Elsewhere`), and whom a token asks itself, the rewards' controller and the asset, doesn't come back and change your shares there. This is where assets, the receivers of flash loans and calls that come back in are left: they mustn't use an allowance of yours meanwhile, for instance.
* You aren't the pool itself, since `rescueTokens` can send away what the pool holds.

The theorem asks this of all requests that the lists allow, also of some that a real token wouldn't answer so, such as a new debt with an index below one ray. Only what a call really asks for matters: for all other requests one may think of a world where they are undone, as the run looks at nothing else. That step is an argument, and no theorem.

`StableDebtToken` isn't proved. At block 26,707,801 none of the 20 assets had borrowing at a stable rate switched on, and all their stable debts were 0. The pool asks these tokens only at the address that an asset keeps at +5. For these requests `Elsewhere` says that they don't change your shares of the other two tokens. A stable debt itself isn't counted in the result.

Not on the list, so not proved:

* `initReserve`, `dropReserve` and `configureEModeCategory`, which are for the configurator, and `initialize` of the tokens.
* What the admin of a proxy can do.
* Who may call what is only for the configurator, a bridge or a token, such as `finalizeTransfer`.
* In `repay` and a liquidation, which of your two bits for an asset goes off. The list lets the pool write your word.
* That you have enough collateral after `borrow` or `withdraw`, and that a liquidation needs you to have too little.

## What is assumed

* The model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says). A call has enough gas, or it's undone.
* The words that a call uses, whose places are hashes, aren't within 65,536 of each other or of the first ones.
* The address of the pool is the one above. The constructor wrote it into the code.
* For the tokens' last rule: no input that the run hashes has a hash that is almost the number of the word with the total. The theorem says which inputs these are: those listed in `hashable`, with the values that they have where this very run comes. What others call in between keeps to this rule too, which is what is proved of each call.
* For the pool:
  * At the address of each library is that library. We compared all eight codes with the chain at block 26704864. The pool is proved to give each of them the storage that it needs, and each is proved to keep to the rule if it's given that.
  * Each code has a proof of its own, about one run of it. Of the libraries that a run calls, and of calls to the pool in between, the theorem assumes `Keeps_rising`: that they keep to the same rule. That is what the other proofs say, but that they are joined so isn't proved of this rule. Nor may anybody list an asset or take one off in between.
  * Keccak has no collisions among a few inputs. The theorem says: or two different inputs of `inputs` have the same or almost the same hash, or one has a hash that is almost zero. [Aave's page](../aave-v3/README.md#a-share-never-loses-worth) says which inputs these are.
  * Nobody can pay for memory 2^43 bytes away, as gas is counted in 64 bits.

## What is not proved

* **All else about the pool's money:** that it has what it owes, that somebody has enough collateral, or that an index grows by the right amount. Nor is anything said of who may call which function, such as `initReserve`, `dropReserve` and `configureEModeCategory`.
* **StableDebtToken,** at `0x026a5B6114431d8F3eF2fA0E1B2EDdDccA9c540E`. We didn't compare it with Aave's either.
* **The proxies.** Whoever governs Spark can put other code behind them, and then nothing here is said of that. Whether the proxies pass calls on as they should isn't proved.
* **That the total is the sum of everybody's shares.**
* That an asset does what it was asked to, such as to send what a burn pays out.
* That events and answers are right.

## Mistakes

`sparklend.py plant` plants five of [the 25 mistakes for Aave's tokens](../aave-v3/original.py) in Spark's source: shares that are rounded down, a burn that pays one more, a transfer to oneself that doubles what one has, a debt for another that needs no leave, and a function by which anybody changes the total. The proofs refuse each, and accept the source without one.

`sparklend.py plant-pool` plants four in what Spark changed: a flash loan that is kept sets what deposits are worth, or ends all debts, `initialize` starts an asset's deposits anew, or a new function starts an asset's debts anew. The check fails for each, in the function where the mistake is, and doesn't without a mistake.

`sparklend.py plant-whose` plants 27 mistakes about whose shares a call may change, one at a time: 15 in the pool and its libraries and 12 in the tokens. For instance, a withdrawal burns the receiver's shares, a debt for another looks like their own, anybody may seize deposits, or the amount of a permit isn't signed. AnTT refuses the proof about each function that was changed, and accepts all these functions without a mistake.

A list says what a call may do and not what it has to, so it can't see an allowance that is asked for but not used up. The exact proofs do: that mistake is one of the five above for a debt, and one of Aave's 25 for a transfer.
