# PancakeSwap Infinity's Vault

All tokens of PancakeSwap Infinity are in one contract, the Vault. Whoever locks it may take tokens and swap, and pay later. The Vault writes down what each account owes or is owed in each currency, and counts how many of these debts aren't zero. At the end of `lock` it only looks at the counter, as [Uniswap v4](../uniswap-v4/README.md) does.

Nothing here is written in Rattle. This is a proof about the bytecode that PancakeSwap deployed.

## What is proved

**Once a call has ended, the counter is right, the locker is as it was before the call, and if there is none then no debt is open, in any currency, of any account.** It holds for every call, in any state in which that was so before, as when a transaction begins, and whatever apps, tokens and callers do in between.

Both kernels accept it for the whole code at [`0x238a358808379702088667322f80aC48bAd5e6c4`](https://bscscan.com/address/0x238a358808379702088667322f80aC48bAd5e6c4), 8,347 bytes, with no function left out. On 24 December 2026 this was the code on BNB Chain and on Base, byte for byte the same on both, and what the source compiles to at commit `3891d0c` of infinity-core. It takes about half a minute on a busy computer.

`settling.py plant` plants 14 mistakes in the source, such as a `lock` that doesn't look at the counter, or a debt that isn't counted. The check of the rule fails for each, in the function where the mistake is, and doesn't without a mistake.

```sh
cast code 0x238a358808379702088667322f80aC48bAd5e6c4 --rpc-url URL >vault.hex
export INFINITY=path/to/infinity-core/src OPENZEPPELIN=path/to/openzeppelin-contracts/contracts
python3 pancake-infinity/settling.py deployed vault.hex
python3 pancake-infinity/settling.py plant
```

The [rule](rule/src/Settling.antt) is that of [v4](../uniswap-v4/README.md#what-is-proved), but for how the lock is read: here it is the address of the locker, and the code looks at its 160 bits only. The search is v4's too.

What is assumed is [what is assumed for v4](../uniswap-v4/README.md#all-debts-are-settled-once-the-manager-is-locked), also of hashes: the exception speaks only of the few inputs that this very run hashes, and `settled0` in the rule proves of an example that it is false there. And it is assumed that **nobody calls from the address zero**. Such a call of `lock` would take the locker away from under someone else. Nobody has the key of that address.

## What is not proved

* That a debt is the right amount, as for v4. Nor anything about the pools, which are other contracts.
* The Vaults on other chains. Those on Robinhood Chain and Arc have another code, with a second counter, for which this rule isn't enough.
