# SPDX-License-Identifier: Apache-2.0 AND MIT
"""Compile the MonoCooler from its verified source with solc alone, with or without a mistake, and fill in what the constructor
writes into the code. Nothing of Olympus' code is run.

The lines of source that are quoted in `MISTAKES` are from Olympus' MonoCooler.sol, which is under the MIT License
(SPDX-License-Identifier: MIT). All else is under Apache-2.0."""

import json
import os
import subprocess
import sys
from pathlib import Path

SOLC = Path(os.environ.get("SOLC_0_8_15") or Path.home() / ".svm/0.8.15/solc-0.8.15")
FILE, NAME = "src/policies/cooler/MonoCooler.sol", "MonoCooler"
# So many bytes at the end are the compiler's note about the source, which never runs.
NOTE = 53

PUT = "DLGTE.depositUndelegatedGohm(onBehalfOf, collateralAmount);"
TAKE = "        DLGTE.withdrawUndelegatedGohm(onBehalfOf, collateralWithdrawn, 0);\n"
MAY = "        _requireSenderAuthorized(msg.sender, onBehalfOf);\n\n        // No need to sync global debt state when withdrawing collateral\n"
# In which function a mistake has to be found, what is wrong, what the source says, and what it says instead.
MISTAKES = [
    ("addCollateral", "the total isn't raised", "        totalCollateral += collateralAmount;\n", ""),
    ("addCollateral", "the account isn't credited", "        aState.collateral += collateralAmount;\n", ""),
    ("addCollateral", "one less than was credited goes to DLGTE", PUT, PUT.replace("collateralAmount", "collateralAmount - 1")),
    ("addCollateral", "DLGTE holds it for the sender", PUT, PUT.replace("onBehalfOf", "msg.sender")),
    ("withdrawCollateral", "the total falls by what was asked for, which may be all there is", "        totalCollateral -= collateralWithdrawn;\n", "        unchecked { totalCollateral -= collateralAmount; }\n"),
    ("withdrawCollateral", "it is taken from what DLGTE holds for the sender", TAKE, TAKE.replace("onBehalfOf", "msg.sender")),
    ("withdrawCollateral", "the account keeps what it withdrew", "        aState.collateral = _accountCollateral;\n", ""),
    ("withdrawCollateral", "nothing here says that the account has so much", "            if (_accountCollateral < collateralWithdrawn) revert ExceededCollateralBalance();\n", ""),
    ("batchLiquidate", "the account stays as it was, so that it can be liquidated again", "                delete allAccountState[account];\n", ""),
    ("batchLiquidate", "the total falls only by what is burned", "            totalCollateral -= totalCollateralClaimed;\n", "            totalCollateral -= gOhmToBurn;\n"),
    ("batchLiquidate", "the last account's collateral is claimed, not that of all", "                totalCollateralClaimed += status.collateral;\n", "                totalCollateralClaimed = status.collateral;\n"),
    ("repay", "the total of the collateral is written in place of that of the debt", "totalDebt = gStateCache.totalDebt = repayAmount >", "totalCollateral = gStateCache.totalDebt = repayAmount >"),
    ("withdrawCollateral", "anyone may take it out", MAY, ""),
    ("withdrawCollateral", "it is asked whether the owner may act for the sender", MAY, MAY.replace("msg.sender, onBehalfOf", "onBehalfOf, msg.sender")),
    ("withdrawCollateral", "a leave to act for another never ends", "block.timestamp <= authorizations[onBehalfOf][sender]", "authorizations[onBehalfOf][sender] > 0"),
]  # fmt: skip


def compiled(old="", new=""):
    """What solc makes of the source, with this text in place of that one."""
    path = os.environ.get("MONOCOOLER") or sys.exit("MONOCOOLER has to name the verified source, see README.md")
    given = json.loads(Path(path).read_text())
    given = given.get("stdJsonInput", given)
    # Only the text of the files is used, and of the settings those that say what code comes out.
    files = {name: x["content"] for name, x in given["sources"].items()}
    if old:
        if (n := files[FILE].count(old)) != 1:
            raise ValueError(f"the source has {n} times: {old}")
        files[FILE] = files[FILE].replace(old, new)
    settings = {k: given["settings"][k] for k in ("viaIR", "metadata", "optimizer", "evmVersion", "remappings") if k in given["settings"]}
    asked = {"language": "Solidity", "sources": {k: {"content": v} for k, v in files.items()}, "settings": settings | {"outputSelection": {FILE: {NAME: ["evm.deployedBytecode", "evm.methodIdentifiers"]}}}}
    said = json.loads(subprocess.run([str(SOLC), "--standard-json"], input=json.dumps(asked), capture_output=True, text=True, check=True).stdout)
    if bad := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise ValueError("solc: " + bad[0][:2000])
    return said["contracts"][FILE][NAME]["evm"]


def functions(made):
    return {int(x, 16): signature for signature, x in made["methodIdentifiers"].items()}


def places(made):
    """Where the constructor writes each of its numbers. The compiler counts them in the order in which the source has them."""
    return [x for _, x in sorted(made["deployedBytecode"]["immutableReferences"].items(), key=lambda x: int(x[0]))]


def filled(made, base, real):
    """The compiled code with the deployed one's numbers. `base` is what is made of the unchanged source."""
    code = bytearray.fromhex(made["deployedBytecode"]["object"])
    for there, was in zip(places(made), places(base), strict=True):
        at = was[0]["start"]
        for p in there:
            code[p["start"] : p["start"] + 32] = real[at : at + 32]
    return bytes(code)


def same(code, real):
    """Whether these are the same but for the compiler's note."""
    return len(code) == len(real) and code[:-NOTE] == real[:-NOTE]
