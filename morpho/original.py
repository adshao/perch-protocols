#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prove the rules about Morpho's money of the original, from the bytecode that Solidity makes of it.

MORPHO=path/to/morpho-blue python3 morpho/original.py                      prove them
MORPHO=path/to/morpho-blue python3 morpho/original.py plant [NUMBER...]    plant mistakes in the original, one at a
                                                                               time, and see that the proofs then fail
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(PERCH / "tool"), str(PERCH / "compiler")]

import refuse  # noqa: E402
from keccak import keccak  # noqa: E402

CHAIN, ADDRESS = 1, 0xBBBBBBBBBB9CC5E90E3B3AF64BDAF62C37EEFFCB
# The hash of the 15,570 bytes of code at that address on Ethereum, without the compiler's note after them.
DEPLOYED = "1a1be3a89d00dca7561fa7277a351dff77baf385083e80ae0cffe7d4cf21d169"
# The original's own settings.
SETTINGS = """[profile.default]
src = "src"
libs = []
solc = "0.8.19"
via_ir = true
optimizer = true
optimizer_runs = 999999
bytecode_hash = "none"
evm_version = "paris"
"""


def original():
    path = os.environ.get("MORPHO") or sys.exit("MORPHO has to name a copy of github.com/morpho-org/morpho-blue")
    return Path(path).resolve() / "src"


def word(n):
    return n.to_bytes(32, "big")


def compile_original(folder, change=lambda source: []):
    """Write the runtime of the original, after this change of its source. Return the file's path."""
    folder.mkdir(parents=True)
    shutil.copytree(original(), folder / "src", ignore=shutil.ignore_patterns("mocks"))
    (folder / "foundry.toml").write_text(SETTINGS)
    if change(folder / "src") is None:
        return None
    environment = os.environ | {"FOUNDRY_DISABLE_NIGHTLY_WARNING": "1"}
    command = ["forge", "build", "--offline", "src/Morpho.sol"]
    subprocess.run(command, cwd=folder, env=environment, check=True, capture_output=True)
    built = json.loads((folder / "out/Morpho.sol/Morpho.json").read_text())["deployedBytecode"]
    code = bytearray.fromhex(built["object"].removeprefix("0x"))
    # The constructor writes the domain of the signatures into the code. No other value is made there.
    domain = keccak(keccak(b"EIP712Domain(uint256 chainId,address verifyingContract)") + word(CHAIN) + word(ADDRESS))
    (places,) = built["immutableReferences"].values()
    for place in places:
        code[place["start"] : place["start"] + 32] = domain
    path = folder / "runtime.hex"
    path.write_text(code.hex() + "\n")
    return path


def without_note(code):
    """The code before the note of the compiler, whose last two bytes say how long it is."""
    return code[: -2 - int.from_bytes(code[-2:], "big")]


def in_solidity(project, mistake):
    """Make this mistake in the original's source."""
    _, file, old, new = mistake
    path = compile_original(project / "original", lambda source: refuse.replace(source / file, old, new))
    return path and ["--of", path]


MORPHO, TAYLOR, UTILS = "Morpho.sol", "libraries/MathLib.sol", "libraries/UtilsLib.sol"
ACCRUED = "        _accrueInterest(marketParams, id);\n\n"
OF_SUPPLY = "(market[id].totalSupplyAssets, market[id].totalSupplyShares);\n"
OF_DEBT = "(market[id].totalBorrowAssets, market[id].totalBorrowShares);\n"
GETS = "\n        position[id][onBehalf].supplyShares += shares;"
PAYS = "\n        position[id][onBehalf].supplyShares -= shares;"
OWES = "\n        position[id][onBehalf].borrowShares += shares.toUint128();"
REPAYS = "\n        position[id][onBehalf].borrowShares -= shares.toUint128();"
MAY = "        require(_isSenderAuthorized(onBehalf), ErrorsLib.UNAUTHORIZED);\n\n" + ACCRUED
HEALTHY = "        require(_isHealthy(marketParams, id, onBehalf), ErrorsLib.INSUFFICIENT_COLLATERAL);\n"
TAKES = "IERC20(marketParams.loanToken).safeTransferFrom(msg.sender, address(this), assets);"


def rounded(by_assets, by_shares, of, then, wrong):
    """The two lines that turn assets into shares and back, and the same with one of them wrong."""
    lines = f"shares = assets.{{}}{of}        else assets = shares.{{}}{of}{then}"
    return lines.format(by_assets, by_shares), lines.format(*wrong)


MISTAKES = [
    ("a supplier gets the shares rounded up", MORPHO, *rounded("toSharesDown", "toAssetsUp", OF_SUPPLY, GETS, ("toSharesUp", "toAssetsUp"))),
    ("shares are sold for too little", MORPHO, *rounded("toSharesDown", "toAssetsUp", OF_SUPPLY, GETS, ("toSharesDown", "toAssetsDown"))),
    ("too few shares are taken for a withdrawal", MORPHO, *rounded("toSharesUp", "toAssetsDown", OF_SUPPLY, PAYS, ("toSharesDown", "toAssetsDown"))),
    ("too much is paid for shares", MORPHO, *rounded("toSharesUp", "toAssetsDown", OF_SUPPLY, PAYS, ("toSharesUp", "toAssetsUp"))),
    ("a borrower owes too few shares", MORPHO, *rounded("toSharesUp", "toAssetsDown", OF_DEBT, OWES, ("toSharesDown", "toAssetsDown"))),
    ("too much is lent for shares", MORPHO, *rounded("toSharesUp", "toAssetsDown", OF_DEBT, OWES, ("toSharesUp", "toAssetsUp"))),
    ("too many shares of a debt are paid off", MORPHO, *rounded("toSharesDown", "toAssetsUp", OF_DEBT, REPAYS, ("toSharesUp", "toAssetsUp"))),
    ("too little pays off shares of a debt", MORPHO, *rounded("toSharesDown", "toAssetsUp", OF_DEBT, REPAYS, ("toSharesDown", "toAssetsDown"))),
    ("anybody may withdraw", MORPHO, MAY + "        if (assets > 0) shares = assets.toSharesUp(market[id].totalSupplyAssets", ACCRUED + "        if (assets > 0) shares = assets.toSharesUp(market[id].totalSupplyAssets"),
    ("anybody may borrow for others", MORPHO, MAY + "        if (assets > 0) shares = assets.toSharesUp(market[id].totalBorrowAssets", ACCRUED + "        if (assets > 0) shares = assets.toSharesUp(market[id].totalBorrowAssets"),
    ("anybody may take the collateral", MORPHO, MAY + "        position[id][onBehalf].collateral -=", ACCRUED + "        position[id][onBehalf].collateral -="),
    ("a loan needs no collateral", MORPHO, HEALTHY + "        require(market[id]", "        require(market[id]"),
    ("the collateral of a debt may be taken", MORPHO, HEALTHY + "\n        emit EventsLib.WithdrawCollateral", "\n        emit EventsLib.WithdrawCollateral"),
    ("anybody can be liquidated", MORPHO, "            require(!_isHealthy(marketParams, id, borrower, collateralPrice), ErrorsLib.HEALTHY_POSITION);\n", ""),
    ("a bad debt stays with the suppliers' assets", MORPHO, "            market[id].totalSupplyAssets -= badDebtAssets.toUint128();\n", ""),
    ("a debt is dropped while there is collateral", MORPHO, "if (position[id][borrower].collateral == 0) {", "if (position[id][borrower].collateral <= 1) {"),
    ("more may be withdrawn than there is", MORPHO, "        require(market[id].totalBorrowAssets <= market[id].totalSupplyAssets, ErrorsLib.INSUFFICIENT_LIQUIDITY);\n\n        emit EventsLib.Withdraw(", "        emit EventsLib.Withdraw("),
    ("more may be lent than there is", MORPHO, "        require(market[id].totalBorrowAssets <= market[id].totalSupplyAssets, ErrorsLib.INSUFFICIENT_LIQUIDITY);\n\n        emit EventsLib.Borrow(", "        emit EventsLib.Borrow("),
    ("the fee may be anything", MORPHO, "        require(newFee <= MAX_FEE, ErrorsLib.MAX_FEE_EXCEEDED);\n", ""),
    ("the fee is paid at a price without its own part", MORPHO, "market[id].totalSupplyAssets - feeAmount,", "market[id].totalSupplyAssets - feeAmount - feeAmount,"),
    ("the fee's shares aren't in the total", MORPHO, "                market[id].totalSupplyShares += feeShares.toUint128();\n", ""),
    ("suppliers get no interest", MORPHO, "            market[id].totalSupplyAssets += interest.toUint128();\n", ""),
    ("a supply takes one token less", MORPHO, "onMorphoSupply(assets, data);\n\n        " + TAKES, "onMorphoSupply(assets, data);\n\n        " + TAKES.replace("assets)", "assets - 1)")),
    ("a flash loan needn't come back", MORPHO, "onMorphoFlashLoan(assets, data);\n\n        IERC20(token).safeTransferFrom(msg.sender, address(this), assets);", "onMorphoFlashLoan(assets, data);"),
    ("the interest leaves out a term", TAYLOR, "return firstTerm + secondTerm + thirdTerm;", "return firstTerm + secondTerm;"),
    ("the interest counts a second too much", MORPHO, "borrowRate.wTaylorCompounded(elapsed)", "borrowRate.wTaylorCompounded(elapsed + 1)"),
    ("a bad debt costs the suppliers one more", MORPHO, "market[id].totalSupplyAssets -= badDebtAssets.toUint128();", "market[id].totalSupplyAssets -= badDebtAssets.toUint128() + 1;"),
    ("a bad debt leaves the borrower's shares", MORPHO, "            position[id][borrower].borrowShares = 0;\n", ""),
    ("a big number is cut off", UTILS, "        require(x <= type(uint128).max, ErrorsLib.MAX_UINT128_EXCEEDED);\n", ""),
    ("the liquidator gets the other token", MORPHO, "IERC20(marketParams.collateralToken).safeTransfer(msg.sender, seizedAssets);", "IERC20(marketParams.loanToken).safeTransfer(msg.sender, seizedAssets);"),
]  # fmt: skip


def main():
    if sys.argv[1:2] == ["plant"]:
        return refuse.main(HERE, MISTAKES, 4, in_solidity, sys.argv[2:])
    if sys.argv[1:]:
        sys.exit(__doc__)
    folder = HERE / "out/original"
    # Only this script writes there.
    shutil.rmtree(folder, ignore_errors=True)
    path = compile_original(folder)
    print(f"The original has {len(path.read_text()) // 2:,} bytes, in {path}", flush=True)
    found = keccak(without_note(bytes.fromhex(path.read_text()))).hex()
    if found != DEPLOYED:
        sys.exit(f"This isn't what is deployed on Ethereum: the hash of its code is {found}")
    print("Its code is what is deployed on Ethereum, by its hash", flush=True)
    return subprocess.run([sys.executable, refuse.TOOL, "prove", HERE, "--of", path]).returncode


if __name__ == "__main__":
    sys.exit(main())
