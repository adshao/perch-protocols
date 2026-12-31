# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile PancakeSwap v3's pool from its verified source with solc alone, with or without a mistake, and fill in what the
constructor writes into the code. Nothing of PancakeSwap's is run.

The lines of source that are quoted in `MISTAKES` are from PancakeSwap's PancakeV3Pool.sol, which is under the GNU General
Public License 2.0 or later."""

import json
import os
import subprocess
import sys
from pathlib import Path

from keccak import keccak

# The pool of USDT and WBNB that takes 0.05%, on BSC.
ADDRESS = 0x36696169C63E42CD08CE11F5DEEBBCEBAE652050
FACTORY, DEPLOYER = 0x0BFBCF9FA4F9C56B0F40A671AD40E0805A091865, 0x41FF9AA7E16B8B1A8A8DC4F0EFACD93D02D071C9
USDT, WBNB = 0x55D398326F99059FF775485246999027B3197955, 0xBB4CDB9CBD36B01BD1CBAEBF2DE08D9173BC095C
FEE, SPACING = 500, 10
# The hash of all 22,962 bytes at that address.
DEPLOYED = "d7248234db5666b9ac33c1a14bfc68453197ce8708dae5c1306467a43f5da4d8"
FILE, NAME = "contracts/PancakeV3Pool.sol", "PancakeV3Pool"

ONLY = "        require(msg.sender == factory || msg.sender == IPancakeV3Factory(factory).owner());\n"
HALF = "(feeProtocol1 == 0 || (feeProtocol1 >= 1000 && feeProtocol1 <= 4000))"
CROSSES = "lmPool.crossLmTick(step.tickNext, zeroForOne);"
SHUTS = "        slot0.unlocked = false;\n\n        SwapCache"
LAST = "            if (amount1 == protocolFees.token1) amount1--; // ensure that the slot is not cleared, for gas savings\n"
PAYS = "        // do the transfers and collect payment\n"
# Which module and which of its theorems have to refuse it, what is wrong, what the source says, and what it says instead. The
# one without a theorem is no mistake, and nothing may refuse it: it only moves the code.
MISTAKES = [
    ("Swap", None, "no mistake, but setLmPool writes no event", "      emit SetLmPoolEvent(address(_lmPool));\n", ""),
    ("Owner", "set-right", "the protocol may take half", HALF, HALF.replace("4000", "5000")),
    ("Owner", "set-right", "the parts change places", "feeProtocol0 + (feeProtocol1 << 16)", "feeProtocol1 + (feeProtocol0 << 16)"),
    ("Owner", "names-right", "anybody has the owner's rights", ONLY, ""),
    ("Owner", "collect-right", "the protocol takes the last unit too", LAST, ""),
    ("Flash", "is_right", "the first loan's part is the second's", "uint32 feeProtocol0 = slot0.feeProtocol % PROTOCOL_FEE_SP;", "uint32 feeProtocol0 = slot0.feeProtocol >> 16;"),
    ("Flash", "is_right", "the second loan's part is a share of 65536", "(paid1 * feeProtocol1) / PROTOCOL_FEE_DENOMINATOR", "(paid1 * feeProtocol1) / PROTOCOL_FEE_SP"),
    ("Swap", "begins", "the pool is open during a swap", SHUTS, "        SwapCache"),
    ("Swap", "legs", "the pool is open when it pays and is paid", PAYS, PAYS + "        slot0.unlocked = true;\n"),
    ("Swap", "legs", "lmPool is told of a tick while the pool is open", CROSSES, "slot0.unlocked = true; " + CROSSES + " slot0.unlocked = false;"),
    ("Swap", "legs", "the caller is told of a tick", CROSSES, CROSSES.replace("lmPool", "IPancakeV3LmPool(msg.sender)")),
    ("Swap", "legs", "a swap costs nothing", "require(balance0Before.add(uint256(amount0)) <= balance0(), 'IIA');", "require(balance0Before <= balance0(), 'IIA');"),
    ("Swap", "legs", "a swap gives as much as it takes", "uint256(-amount1));", "uint256(amount0));"),
]  # fmt: skip


def word(n):
    return n.to_bytes(32, "big")


def names(tree, places):
    """The names of the variables that the constructor writes into the code, by their numbers."""
    if isinstance(tree, list):
        return {number: name for item in tree for number, name in names(item, places).items()}
    if not isinstance(tree, dict):
        return {}
    found = names(list(tree.values()), places)
    if tree.get("nodeType") == "VariableDeclaration" and str(tree["id"]) in places:
        found[str(tree["id"])] = tree["name"]
    return found


def find_solc():
    path = Path(os.environ.get("SOLC") or Path.home() / ".svm/0.7.6/solc-0.7.6")
    return path if path.is_file() else sys.exit("SOLC has to name solc 0.7.6")


def compiled(old="", new=""):
    """The runtime that solc makes of the source with this text of the pool in place of that one, and the address at which the
    deployer puts such a pool."""
    path = os.environ.get("PANCAKE") or sys.exit("PANCAKE has to name the verified source, see README.md")
    given = json.loads(Path(path).read_text())
    given = given.get("stdJsonInput", given)
    # Only the text of the files is used, and of the settings those that say what code comes out.
    files = {name: x["content"] for name, x in given["sources"].items()}
    if old:
        if (n := files[FILE].count(old)) != 1:
            raise ValueError(f"the source has {n} times: {old}")
        files[FILE] = files[FILE].replace(old, new)
    settings = {k: given["settings"][k] for k in ("metadata", "optimizer", "evmVersion", "remappings") if k in given["settings"]}
    settings["outputSelection"] = {"*": {"": ["ast"]}, FILE: {NAME: ["evm.bytecode.object", "evm.deployedBytecode"]}}
    asked = {"language": "Solidity", "sources": {k: {"content": v} for k, v in files.items()}, "settings": settings}
    p = subprocess.run([find_solc(), "--standard-json"], input=json.dumps(asked), capture_output=True, text=True, check=True)
    said = json.loads(p.stdout)
    if bad := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise ValueError("solc: " + bad[0][:2000])
    made = said["contracts"][FILE][NAME]["evm"]
    values = {"factory": FACTORY, "token0": USDT, "token1": WBNB, "fee": FEE, "tickSpacing": SPACING, "maxLiquidityPerTick": (2**128 - 1) // (2 * (887272 // SPACING) + 1)}
    code, places = bytearray.fromhex(made["deployedBytecode"]["object"]), made["deployedBytecode"]["immutableReferences"]
    called = names([s["ast"] for s in said["sources"].values()], places)
    for number, found in places.items():
        for place in found:
            code[place["start"] : place["start"] + 32] = word(values[called[number]])
    creates = keccak(bytes.fromhex(made["bytecode"]["object"]))
    salt = keccak(word(USDT) + word(WBNB) + word(FEE))
    return bytes(code), int.from_bytes(keccak(b"\xff" + DEPLOYER.to_bytes(20, "big") + salt + creates)[12:], "big")


def deployed(code, address):
    return keccak(code).hex() == DEPLOYED and address == ADDRESS
