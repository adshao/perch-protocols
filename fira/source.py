# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile Fira's USLLendingMarket from its verified source with solc alone, with or without a mistake, and fill in what the
constructor writes into the code. Nothing of Fira's code is run.

The lines of source that are quoted in `MISTAKES` are from Fira's LendingMarket.sol and USLLendingMarket.sol, which are under
the GNU General Public License 3.0 or later, and from its MarketParamsLib.sol, which is under version 2.0 or later."""

import json
import os
import subprocess
import sys
from pathlib import Path

from keccak import keccak

CHAIN, ADDRESS = 1, 0xA428723EE8FFD87088C36121D72100B43F11FB6A
# The hash of all 17,201 bytes at that address on Ethereum, with the compiler's note at their end.
DEPLOYED = "5612fbcece96290e9e56c359069637a30c9e214d5e89db8df16c0bbde3df7a90"
FOLDER = "src/lending_market"
FILE, NAME = f"{FOLDER}/USLLendingMarket.sol", "USLLendingMarket"

MARKET, IDS = f"{FOLDER}/LendingMarket.sol", "src/libraries/MarketParamsLib.sol"
EXPIRED, LATE = "Expiry", "liquidateExpiredUSL-right"
SEIZE = "seizedAssets = UtilsLib.min(requiredCollateral, uint256(position_.collateral));"
SEND = "IERC20(marketParams.collateralToken).safeTransfer(msg.sender, seizedAssets);\n\n        // Callback for liquidator if needed"
NAMED = "function setUslLiquidator(address newUslLiquidator) external onlyOwner {"
LIMIT = "        market[id].totalBorrowAssets += assets.toUint128();\n\n        require(_isHealthyLTV(marketParams, id, onBehalf), ErrorsLib.INSUFFICIENT_COLLATERAL_LTV);\n"
DUE = "assets = shares.toAssetsUp(market[id].totalBorrowAssets, market[id].totalBorrowShares);\n        }\n\n        position[id][onBehalf].borrowShares -="
FIRST = "        // Accrue interest before liquidation\n        _accrueInterest(marketParams, id);\n"
# Which module and which of its theorems have to refuse it, what is wrong, the file, what it says, and what it says instead.
MISTAKES = [
    (EXPIRED, LATE, "the debt that isn't repaid isn't taken off the supply", MARKET, "market_.totalSupplyAssets -= badDebtAssets.toUint128();", ""),
    (EXPIRED, LATE, "what the collateral is worth is rounded down", MARKET, "seizedAssets.mulDivUp(collateralPrice, ORACLE_PRICE_SCALE);\n            repaidAssetsPaid", "seizedAssets.mulDivDown(collateralPrice, ORACLE_PRICE_SCALE);\n            repaidAssetsPaid"),
    (EXPIRED, LATE, "the grace period is left out", FILE, " + marketConstants[id].maturityGracePeriod", ""),
    (EXPIRED, LATE, "anybody may call liquidateExpiredUSL", FILE, "        onlyUslLiquidator\n", ""),
    (EXPIRED, LATE, "the borrower keeps the shares of the debt", MARKET, "position_.borrowShares = 0;", ""),
    (EXPIRED, LATE, "all of the collateral is seized even if less is enough", MARKET, SEIZE, "seizedAssets = uint256(position_.collateral);"),
    (EXPIRED, LATE, "what is lent falls only by what is repaid", MARKET, "repaidAssetsPaid + badDebtAssets;", "repaidAssetsPaid;"),
    (EXPIRED, LATE, "no interest is added first", MARKET, FIRST, ""),
    (EXPIRED, LATE, "the seized collateral goes to the borrower", MARKET, SEND, SEND.replace("msg.sender", "borrower")),
    ("Supplying", "supply-right", "supply doesn't ask for the whitelist", MARKET, "require(marketParams.whitelist == msg.sender, ErrorsLib.NOT_WHITELISTED);", ""),
    ("Borrowing", "borrow-right", "borrow doesn't ask for the lower limit", MARKET, LIMIT, LIMIT.split("\n\n")[0] + "\n\n"),
    ("Tending", "accrueInterest-right", "a market's name leaves out the whitelist", IDS, "= 7 * 32;", "= 6 * 32;"),
    ("Others", "setUslLiquidator-right", "anybody may name the liquidator", MARKET, NAMED, NAMED.replace(" onlyOwner", "")),
    ("Repaying", "repay-right", "too little pays off shares of a debt", MARKET, DUE, DUE.replace("toAssetsUp", "toAssetsDown")),
]  # fmt: skip


def find_solc():
    path = Path(os.environ.get("SOLC") or Path.home() / ".svm/0.8.30/solc-0.8.30")
    return path if path.is_file() else sys.exit("SOLC has to name solc 0.8.30")


def compiled(file="", old="", new=""):
    """The runtime that solc makes of the source with this text of a file in place of that one, and the names of its functions."""
    path = os.environ.get("FIRA") or sys.exit("FIRA has to name the verified source, see README.md")
    given = json.loads(Path(path).read_text())
    given = given.get("stdJsonInput", given)
    # Only the text of the files is used, and of the settings those that say what code comes out.
    files = {name: x["content"] for name, x in given["sources"].items()}
    if old:
        if (n := files[file].count(old)) != 1:
            raise ValueError(f"the source has {n} times: {old}")
        files[file] = files[file].replace(old, new)
    settings = {k: given["settings"][k] for k in ("viaIR", "metadata", "optimizer", "evmVersion", "remappings")}
    settings["outputSelection"] = {FILE: {NAME: ["evm.deployedBytecode", "evm.methodIdentifiers"]}}
    asked = {"language": "Solidity", "sources": {k: {"content": v} for k, v in files.items()}, "settings": settings}
    p = subprocess.run([find_solc(), "--standard-json", "--no-import-callback"], input=json.dumps(asked), capture_output=True, text=True, check=True)
    said = json.loads(p.stdout)
    if bad := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise ValueError("solc: " + bad[0][:2000])
    made = said["contracts"][FILE][NAME]["evm"]
    code = bytearray.fromhex(made["deployedBytecode"]["object"])
    # The constructor writes the domain of the signatures into the code. No other value is made there.
    word = lambda n: n.to_bytes(32, "big")  # noqa: E731
    domain = keccak(keccak(b"EIP712Domain(uint256 chainId,address verifyingContract)") + word(CHAIN) + word(ADDRESS))
    (places,) = made["deployedBytecode"]["immutableReferences"].values()
    for place in places:
        code[place["start"] : place["start"] + 32] = domain
    return bytes(code), {int(x, 16): name for name, x in made["methodIdentifiers"].items()}


def deployed(code):
    return keccak(code).hex() == DEPLOYED
