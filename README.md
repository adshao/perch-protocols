# Protocols proved with Perch

What [Perch](https://github.com/adshao/perch) could prove about contracts that others wrote and that are in use. Each folder says what is proved, what that assumes and **what isn't proved**. No proof here says that a protocol is safe.

> [!WARNING]
> This is research without a security audit. None of the protocols' teams has endorsed it. The versions in Rattle are for tests and proofs, and not for production.

## Proofs about deployed bytecode

The proofs are about the bytes that were on the chain in December 2026. A contract behind a proxy can have been replaced since.

| Contract | Proved for every call | Chain |
|---|---|---|
| [Uniswap v4's PoolManager](uniswap-v4) | Once it is locked, no debt is open | Ethereum |
| [PancakeSwap Infinity's Vault](pancake-infinity) | The same | BNB Chain, Base |
| [SparkLend's pool and tokens](sparklend) | Nobody else can lower the shares of your deposit, but in three cases that it names. A share never loses worth, but for three functions | Ethereum |
| [Lista's Moolah](lista) | Morpho's rules about money, and who may do what by its roles, lists and brokers | BNB Chain |
| [Morpho Blue](morpho) | Ten rules, such as: only the holder, or whoever they allowed, withdraws or borrows, and every token is in the books | Ethereum |
| [Polymarket's exchanges](polymarket) | An order that is filled or taken back can't be filled again | Polygon |
| [PancakeSwap v3's pool](pancake-v3), [Fira's market](fira), [MonoCooler](monocooler) | See each folder | |

## Contracts written anew in Rattle

These follow the originals function by function. They are compared with them on random transactions, and most have proofs, which hold for the original's bytecode too where the folder says so.

[Uniswap v2](uniswap-v2) · [Uniswap v3](uniswap-v3) · [Uniswap v4](uniswap-v4) · [Morpho Blue](morpho) · [Aave v3's pool](aave-v3)

## Run them

Put this repository beside Perch's, and [install Perch](https://getperch.org/docs/install.html):

```sh
git clone https://github.com/adshao/perch
git clone https://github.com/adshao/perch-protocols
(cd perch && make tools)
export PATH="$PWD/perch/bin:$PATH"
cd perch-protocols
```

If Perch is elsewhere, set `PERCH` to its folder `evm`. Each folder's README has its commands. A quick one, which needs no compiler of Rattle's. The proof takes about a minute:

```sh
git clone https://github.com/pancakeswap/infinity-core ../infinity-core
git -C ../infinity-core checkout 3891d0c
git clone https://github.com/OpenZeppelin/openzeppelin-contracts ../openzeppelin-contracts
git -C ../openzeppelin-contracts checkout 659f306
export INFINITY="$PWD/../infinity-core/src" OPENZEPPELIN="$PWD/../openzeppelin-contracts/contracts"

# URL is a node of BNB Chain
cast code 0x238a358808379702088667322f80aC48bAd5e6c4 --rpc-url URL > vault.hex
python3 pancake-infinity/settling.py deployed vault.hex
```

The originals aren't in this repository. Where a check needs one, the README names the commit and the variable for its path. The checks only read and compile it.

## Licenses

**There is no license for the whole.** Each file names its own at the top, as `SPDX-License-Identifier`, and the texts are in [LICENSES](LICENSES). Versions in Rattle follow the original, and so have its license:

| Folder | License |
|---|---|
| `uniswap-v4` | BUSL-1.1 for five files in `src` and one test, which **may not be used in production** until 15 June 2027 at the latest. The rest is MIT and Apache-2.0 |
| `aave-v3` | MIT. Some of the tests are GPL-2.0-or-later, and some scripts Apache-2.0 |
| `uniswap-v2` | GPL-3.0-or-later |
| `uniswap-v3`, `morpho`, `lista`, `pancake-v3` | GPL-2.0-or-later, but for single files |
| `fira` | GPL-2.0-or-later, and GPL-3.0-or-later for `source.py` |
| `monocooler`, `pancake-infinity`, `polymarket`, `sparklend` | Apache-2.0 |

Perch itself is under Apache-2.0, and has nothing from this repository in it.

## If you find a flaw

Tell the protocol's team in private, by the contact that it names for security. Please don't open an issue here about a flaw in a contract that is in use.
