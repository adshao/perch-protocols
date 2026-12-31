# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile Lista's Moolah and its PriceLib from their verified sources with solc alone, with or without a mistake, and fill in
their own addresses. Nothing of Lista's code is run.

The lines of source that are quoted in `MISTAKES` are from Lista's Moolah.sol, which is under the MIT License."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ADDRESSES = {"Moolah": 0x9321587EA0DC8247F8F03E8696C047B2713BB79A, "PriceLib": 0xDB2C1A0259E021980BD6B003EB7D776A8804B7A0}
FILES = {"Moolah": "src/moolah/Moolah.sol", "PriceLib": "src/moolah/libraries/PriceLib.sol"}
# Lista used solc 0.8.34. This one makes the same code, and only the note at its end differs.
VERSION = "0.8.33"

REPAY = "    address broker = brokers[id];\n    if (broker != address(0)) {\n      require(msg.sender == broker, ErrorsLib.NOT_BROKER);\n    }\n\n    _accrueInterest(marketParams, id);\n\n    if (assets > 0) shares = assets.toSharesDown("
GAVE = "require(msg.sender == provider && receiver == provider, ErrorsLib.NOT_PROVIDER);"
WITHDRAW = "  function withdraw(\n    MarketParams memory marketParams,\n    uint256 assets,\n    uint256 shares,\n    address onBehalf,\n    address receiver\n  ) external whenNotPaused nonReentrant returns"
NAME = "function setMarketBroker(Id id, address broker, bool isAddition) external onlyRole(MANAGER) {"
ONLY = "    require(msg.sender == brokers[id], ErrorsLib.NOT_BROKER);\n"
SUPPLIED = "    market[id].totalSupplyAssets -= badDebtAssets.toUint128();\n    market[id].totalBorrowShares -= badDebtShares.toUint128();\n    position[id][borrower].borrowShares -="
OWN = "    position[id][borrower].borrowShares -= badDebtShares.toUint128();\n    emit EventsLib.Liquidate("
WHOLE = "      borrowed = PriceLib._getBrokerTotalDebt(id, borrower, address(this));\n    }\n\n    uint256 maxBorrow = uint256(position[id][borrower].collateral)"
LISTED = """    require(isWhiteList(id, onBehalf), ErrorsLib.NOT_WHITELIST);
    require(market[id].lastUpdate != 0, ErrorsLib.MARKET_NOT_CREATED);
    require(UtilsLib.exactlyOneZero(assets, shares), ErrorsLib.INCONSISTENT_INPUT);
    require(onBehalf != address(0), ErrorsLib.ZERO_ADDRESS);
    require(!vaultBlacklist"""
THERE = "ErrorsLib.INSUFFICIENT_COLLATERAL);\n    require(market[id].totalBorrowAssets <= market[id].totalSupplyAssets, ErrorsLib.INSUFFICIENT_LIQUIDITY);\n"
DROPPING = "Dropping", "liquidateBrokerPosition-right"
# Which module and which of its theorems have to refuse it, what is wrong, what the source says, and what it says instead.
MISTAKES = [
    (*DROPPING, "anybody may call liquidateBrokerPosition", ONLY, ""),
    (*DROPPING, "what it takes off the debt stays in the supply", SUPPLIED, SUPPLIED.split("\n", 1)[1]),
    (*DROPPING, "the borrower keeps the shares that it takes off", OWN, "    emit EventsLib.Liquidate("),
    ("Repaying", "repay-right", "anybody may repay where there is a broker", REPAY, REPAY.replace("      require(msg.sender == broker, ErrorsLib.NOT_BROKER);\n", "")),
    ("Pledging", "withdrawCollateral-right", "the provider may send the collateral to anyone", GAVE, GAVE.replace(" && receiver == provider", "")),
    ("Pledging", "withdrawCollateral-right", "the look at a position leaves out what the broker is owed", WHOLE, WHOLE.replace("borrowed = ", "", 1)),
    ("Supplying", "withdraw-right", "withdraw has no lock", WITHDRAW, WITHDRAW.replace(" nonReentrant", "")),
    ("Supplying", "supply-right", "supply doesn't ask for the market's list", LISTED, LISTED.split("\n", 1)[1]),
    ("Limits", "setDefaultMarketFee-right", "the fee of new markets has no limit", "    require(newFee <= MAX_FEE, ErrorsLib.MAX_FEE_EXCEEDED);\n\n    defaultMarketFee", "    defaultMarketFee"),
    ("Others", "setMarketBroker-right", "anybody may name a market's broker", NAME, NAME.replace(" onlyRole(MANAGER)", "")),
    ("Borrowing", "borrow-right", "more may be lent than there is", THERE, THERE.split("\n", 1)[0] + "\n"),
    ("LiquidatingS000", "case-000-same", "a bad debt is written off while collateral is left", "    if (position[id][borrower].collateral == 0) {", "    if (position[id][borrower].collateral <= 1e6) {"),
]  # fmt: skip


def find_solc():
    path = Path(os.environ.get("SOLC_0_8_33") or Path.home() / f".svm/{VERSION}/solc-{VERSION}")
    return path if path.is_file() else sys.exit(f"SOLC_0_8_33 has to name solc {VERSION}")


def compiled(contract="Moolah", old="", new=""):
    """The runtime that solc makes of the source with this text of its main file in place of that one, and the names of its functions."""
    folder = os.environ.get("LISTA") or sys.exit("LISTA has to name the folder with the verified sources, see README.md")
    given = json.loads((Path(folder) / f"{contract}.json").read_text())
    given = given.get("stdJsonInput", given)
    # Only the text of the files is used, and of the settings those that say what code comes out.
    files, main = {name: x["content"] for name, x in given["sources"].items()}, FILES[contract]
    if old:
        if (n := files[main].count(old)) != 1:
            raise ValueError(f"the source has {n} times: {old}")
        files[main] = files[main].replace(old, new)
    files = {name: re.sub(r"pragma solidity 0\.8\.34;", f"pragma solidity {VERSION};", text) for name, text in files.items()}
    settings = {k: given["settings"][k] for k in ("viaIR", "metadata", "optimizer", "evmVersion", "remappings") if k in given["settings"]}
    if contract == "Moolah":
        settings["libraries"] = {FILES["PriceLib"]: {"PriceLib": f"{ADDRESSES['PriceLib']:#042x}"}}
    settings["outputSelection"] = {main: {contract: ["evm.deployedBytecode", "evm.methodIdentifiers"]}}
    asked = {"language": "Solidity", "sources": {k: {"content": v} for k, v in files.items()}, "settings": settings}
    p = subprocess.run([find_solc(), "--standard-json", "--no-import-callback"], input=json.dumps(asked), capture_output=True, text=True, check=True)
    said = json.loads(p.stdout)
    if bad := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise ValueError("solc: " + bad[0][:2000])
    made = said["contracts"][main][contract]["evm"]
    code = bytearray.fromhex(made["deployedBytecode"]["object"])
    # The constructor writes the contract's own address into the code. No other value is made there.
    for places in made["deployedBytecode"]["immutableReferences"].values():
        for place in places:
            code[place["start"] : place["start"] + 32] = ADDRESSES[contract].to_bytes(32, "big")
    return bytes(code), {int(x, 16): name for name, x in made["methodIdentifiers"].items()}


def without_note(code):
    """The code without the compiler's note about the source at its end, which never runs."""
    return code[: -int.from_bytes(code[-2:], "big") - 2]


def moved(text, old, new):
    """The compiler keeps some constants behind the code, and `code_at (num N)` names one by its place there. In the code with
    a mistake they are elsewhere: look for the same 32 bytes."""

    def place(m):
        word = old[int(m[1]) : int(m[1]) + 32]
        if new.count(word) != 1:
            raise ValueError(f"the constant at {m[1]} is {new.count(word)} times in the other code")
        return f"code_at (num {new.index(word)})"

    return re.sub(r"code_at \(num (\d+)\)", place, text)
