# Lista's Moolah

Moolah is what Lista lends with on BNB Chain: a changed copy of [Morpho Blue](../morpho/README.md), a contract for loans against collateral. It can be upgraded, has roles, a pause and a lock, and a market may have lists of who may use it, providers for its tokens, and a broker, who then is the only one to borrow and repay there.

Nothing here is written in Rattle. This is a proof about the bytecode that Lista deployed on BNB Chain, as it was at block 141291352:

| | Address | Bytes | Keccak hash |
|---|---|---|---|
| Moolah, behind the proxy `0x8F73b65B4caAf64FBA2aF91cC5D4a2A1318E5D8C` | `0x9321587ea0dc8247f8f03e8696c047b2713bb79a` | 23,467 | `026cf1e9…9085d9` |
| PriceLib, the library that it asks for prices | `0xdb2c1a0259e021980bd6b003eb7d776a8804b7a0` | 1,492 | `4e8a8a11…2a2f90` |

```sh
export LISTA=sources                       # a folder with the verified sources, only read: nothing of Lista's own code is run
export SOLC_0_8_33=path/to/solc-0.8.33     # or where Foundry keeps it
mkdir sources
for x in Moolah:0x9321587ea0dc8247f8f03e8696c047b2713bb79a PriceLib:0xdb2c1a0259e021980bd6b003eb7d776a8804b7a0; do
  curl -o sources/${x%:*}.json "https://sourcify.dev/server/v2/contract/56/${x#*:}?fields=stdJsonInput"
  cast code ${x#*:} --rpc-url URL >${x%:*}.hex
done
python3 lista/moolah.py prove Moolah.hex PriceLib.hex
python3 lista/moolah.py plant             # all mistakes, or only those with the numbers that follow
```

Lista used solc 0.8.34. `source.py` compiles the source with 0.8.33, and `moolah.py` compares: the code is the same, and only the compiler's note at its end differs, which never runs. The proof is about the deployed bytes. `cast implementation PROXY` says which contract is behind the proxy now.

The whole proof took 53 minutes on a busy machine, one kernel at a time (`--jobs 1`). Nearly all of that is `liquidate`, which takes the first kernel 15 minutes and the second 25. All mistakes together take about three minutes. `--keep FOLDER` keeps the proofs.

## Where the proofs are from

They are adapted from [those of Morpho](../morpho/proofs/src). [`proofs/src`](proofs/src) has only the modules that are new or changed. `moolah.py` takes Checks, Market, Prices and Runs from `../morpho`, and Silent from `../fira`. It writes Quiet and the 16 cases of a liquidation. So a change there can break these proofs.

Morpho Blue is Copyright 2023 Morpho Association, and is under the GNU General Public License 2.0 or later. So are the proofs. `source.py` quotes lines of Moolah.sol, which is under the MIT License.

## What is proved

Both kernels check it, for any call, by anybody, in any state, whatever tokens, oracles, rate models, brokers, providers and all other contracts do. [Every.antt](proofs/src/Every.antt) has a theorem for each function but `liquidate`, which is in [Liquidating.antt](proofs/src/Liquidating.antt), three that return lists, which are in Quiet, and `batchToggleLiquidationWhitelist`, of which nothing is proved.

**The rules hold for each stretch of its own writes between two calls to others,** and running PriceLib counts as such a call. `from_start_to_end` joins the stretches, if what others do in between keeps to the rules too. Of PriceLib that is proved: it writes nothing to storage.

| Function | What holds if the call isn't undone |
|---|---|
| All that touch a market | The totals of shares change by just as much as the shares of all holders together. The fee stays at a quarter of the interest or less. A share of the debt gets dearer by no more than the interest, as long as something is owed. The contract never comes to owe more of a token than it asked for and got. No slot is written but the lock and those of this market, of the user and of whoever takes the fee. What `liquidate` and `liquidateBrokerPosition` write off counts here as if it were still owed |
| All of these but `liquidate` and `liquidateBrokerPosition` | A share of the supply is never worth less than before |
| All of these but `borrow` | No more is lent than was supplied at the end of a stretch, if that was so at its start |
| `borrow` | No more is lent than was supplied at the end of one of its stretches, and it writes neither number after that. It looks only once it has the price, so the stretch before may end with more |
| `supply`, `withdraw`, `borrow`, `repay`, `supplyCollateral`, `withdrawCollateral`, `liquidate`, `liquidateBrokerPosition` | Nothing was paused and the lock was open when the call started |
| `supply` | The market's list is empty, or has the user |
| `withdraw` | The caller is the user, or was allowed to act for them |
| `borrow` | The market's list is empty, or has the user. If the market has a broker, the caller is the broker and gets the loan. If not, the caller is the loan token's provider and gets the loan, or is the user, or was allowed to act for them |
| `repay` | The market has no broker, or the caller is the broker |
| `supplyCollateral` | The market's list is empty, or has the user. The collateral has no provider, or the caller is the provider |
| `withdrawCollateral` | If the collateral has a provider, the caller is the provider and gets it. If not, the caller is the user, or was allowed to act for them |
| `liquidate` | The market's list of liquidators is empty, or has the caller. The position was unhealthy. A bad debt is written off only if the borrower has neither collateral nor debt left. The suppliers then lose no more than the borrower's last shares of the debt come to, rounded up |
| `borrow`, `withdrawCollateral` | The position has no debt or is healthy at the end of one of the stretches, and isn't written after that |
| `liquidateBrokerPosition` | See below |
| `accrueInterest`, `createMarket` | The rules for a market. Anybody may call them, as far as is proved |
| `setFee`, `setFeeRecipient`, `setMinLoanValue`, `setDefaultMarketFee`, `enableIrm`, `enableLltv`, `setVaultBlacklist`, `setFlashLoanTokenBlacklist`, `setProvider`, `setMarketBroker`, `setWhiteList`, `unpause` | The caller is a manager. All but `setFee` write only the slot or list that they are about. `setDefaultMarketFee` leaves a fee of no more than a quarter |
| `pause`, `upgradeToAndCall` | The caller is a pauser, or for the second an admin. Each writes one slot of its own |
| `grantRole`, `revokeRole`, `renounceRole` | They write only entries of who has this role and the list of them. For the first two the caller has the role that gives it |
| `flashLoan` | It writes nothing, and what it sends out comes back |
| `setAuthorization`, `setAuthorizationWithSig` | The first writes one slot, which says whom the caller allows, the second only a nonce and entries of who may act for whom |
| The 33 functions that only read, `getWhiteList`, `getLiquidationWhitelist`, `getRoleMembers`, and calls to no function | They write nothing |

"Healthy" and "unhealthy" are by the price that PriceLib gave. Where the market has a broker, the debt is all that the user owes there by PriceLib's other answer, not only what Moolah has in its books.

### `liquidateBrokerPosition`

**One of Morpho's rules doesn't hold of this function: it may write off debt while collateral is left.** Public audits say so already: [Bailsec's](https://github.com/lista-dao/moolah/blob/master/docs/audits/Bailsec-Credit-Liquidation-20260303.pdf) of February 2026 says of it that it "simply writes off the outstanding debt towards the suppliers", and [Cantina's](https://github.com/lista-dao/moolah/blob/master/docs/audits/Spearbit-Credit-Liquidation-20260303.pdf) of 28 February 2026 says in finding 3.1.1 of the broker that calls it that "the debt is erased but collateral is not seized". Both report that the borrower could then withdraw the collateral, and that this is fixed in that broker. Its code isn't part of this proof.

What is proved of it: only the market's broker can call it, whom a manager names. It writes off no more shares than the borrower had, and the suppliers lose no more than these come to, rounded up. The collateral stays as it was. All other rules in the first row hold.

## What is assumed

* The model of the EVM is right, see [the lifter](https://github.com/adshao/perch/blob/main/evm/lifter/README.md#what-it-says). A call has enough gas, or it's undone.
* **Hashes don't come close to each other.** This is a premise of the theorems (`Known … hashes`), for the keys that they name, and nothing here proves it. `hashes` in [Calls.antt](proofs/src/Calls.antt) lists them for each function: the slots of the market, of the user's position and of the position that takes the fee aren't within 65,536 of each other, except that the last two may be the same, nor of the lock, of the first slots, and of the entries for the broker, the providers, the lists, the terms of a new market and whom the user allowed, as far as the function uses them. `LIST_APART` and `ROLES_APART` in Every say which hashes `setWhiteList`, `revokeRole` and `renounceRole` take not to be equal. Quiet, `grantRole`, `setAuthorizationWithSig`, and the functions that write one slot or none need no such premise.
* The fee is no more than a quarter when the call starts, and for `createMarket` neither is the default (`fair-default`). The lists of holders are complete (`Holders`).
* A token does what it was asked to.
* Some slots are numbers in the bytecode, and the theorems take them from there: those of the lock, the pause and the roles, and where the roles of a manager are. That these are the ones of OpenZeppelin's contracts was compared, not proved.

## What is not proved

* **`batchToggleLiquidationWhitelist`:** nothing at all, not even that only a manager can call it.
* **Moolah on Ethereum.** `0xf820fB4680712CD7263a0D3D024D5b5aEA82Fd70` has other code behind it, 24,307 bytes at block 26703016, with `initialize` and without `liquidateBrokerPosition`.
* **What an upgrade does.** Whoever governs Moolah can put other code behind the proxy, and then nothing here is said of that. Nor is it proved that the proxy passes calls on as it should.
* **That prices, rates and debts at a broker are right.** They are what PriceLib and the rate model answered. The theorems don't say either for which user and broker the price was asked for.
* **Whose permission `setAuthorizationWithSig` sets.** That the entry is the signer's isn't proved, nor that a signature is asked for.
* **That only an operator can call `createMarket`** once there is one.
* **That the lock stays shut** while the contract calls others. Only that it was open at the start is proved.
* The brokers, the providers and the vaults.
* That a call goes through when it should, that interest is added whenever time has passed, and that events and answers are right.

## Mistakes

`moolah.py plant` plants 12 mistakes in the source, most of them in what Lista changed, such as a repayment by anybody where there is a broker, a provider who sends the collateral elsewhere, or a look at a position that leaves out what the broker is owed. The proofs refuse each, in the theorem about the function where the mistake is, and accept the source without one. For `liquidate` that is one of the 16 cases.
