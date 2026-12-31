#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prove the pool's rules of the original, from the bytecode that Solidity made of it.

V3_SOURCE=path/to/v3-core python3 uniswap-v3/pool/original.py                      prove them
V3_SOURCE=path/to/v3-core python3 uniswap-v3/pool/original.py plant [NUMBER...]    plant mistakes in the original, one
                                                                                       at a time, and see that the proofs
                                                                                       then fail

It needs solc 0.7.6, in SOLC_0_7_6 or where Foundry keeps it. Nothing is written in V3_SOURCE.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[2] / "perch/evm").resolve()
sys.path[:0] = [str(PERCH / "tool"), str(PERCH / "compiler")]

import refuse  # noqa: E402
from keccak import keccak  # noqa: E402

# The hash of the code that creates a pool. Uniswap's routers have it too: they compute the addresses of pools from it.
CREATES = "e34f199b19b2b4f47f68442619d555527d244f78a3297ea89325f843f87b8b54"
# The pool of USDC and WETH that takes 0.05%, on Ethereum.
FACTORY = 0x1F98431C8AD98523631AE4A59F267346EA31F984
USDC, WETH = 0xA0B86991C6218B36C1D19D4A2E9EB0CE3606EB48, 0xC02AAA39B223FE8D0A0E5C4F27EAD9083C756CC2
FEE, SPACING = 500, 10
POOL_AT = 0x88E6A0C2DDD26FEEB64F039A2C41296FCB3F5640
SETTINGS = {
    "optimizer": {"enabled": True, "runs": 800},
    "metadata": {"bytecodeHash": "none"},
    "outputSelection": {
        "*": {"*": ["evm.bytecode.object", "evm.deployedBytecode.object", "evm.deployedBytecode.immutableReferences"], "": ["ast"]}
    },
}


def original():
    path = os.environ.get("V3_SOURCE") or sys.exit("V3_SOURCE has to name a clone of github.com/Uniswap/v3-core")
    return Path(path).resolve()


def word(n):
    return n.to_bytes(32, "big")


def address(creates):
    """Where the factory puts this pool, if this is the hash of the code that creates it."""
    salt = keccak(word(USDC) + word(WETH) + word(FEE))
    return int.from_bytes(keccak(b"\xff" + FACTORY.to_bytes(20, "big") + salt + creates)[12:], "big")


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


def compile_original(folder, change=lambda source: []):
    """Write the runtime of the pool, after this change of the original's source. Return the file's path, and the hash of
    the code that creates it."""
    folder.mkdir(parents=True)
    source = folder / "contracts"
    shutil.copytree(original() / "contracts", source, ignore=shutil.ignore_patterns("test"))
    if change(source) is None:
        return None
    sources = {str(p.relative_to(folder)): {"content": p.read_text()} for p in sorted(source.rglob("*.sol"))}
    asked = json.dumps({"language": "Solidity", "sources": sources, "settings": SETTINGS})
    solc = os.environ.get("SOLC_0_7_6") or Path.home() / ".svm/0.7.6/solc-0.7.6"
    said = json.loads(subprocess.run([solc, "--standard-json"], input=asked, check=True, capture_output=True, text=True).stdout)
    if wrong := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise subprocess.CalledProcessError(1, solc, stderr="\n".join(wrong))
    made = said["contracts"]["contracts/UniswapV3Pool.sol"]["UniswapV3Pool"]["evm"]
    creates = keccak(bytes.fromhex(made["bytecode"]["object"]))
    highest = 887272 // SPACING
    values = {
        "original": POOL_AT, "factory": FACTORY, "token0": USDC, "token1": WETH, "fee": FEE, "tickSpacing": SPACING,
        "maxLiquidityPerTick": (2**128 - 1) // (2 * highest + 1),
    }  # fmt: skip
    code, places = bytearray.fromhex(made["deployedBytecode"]["object"]), made["deployedBytecode"]["immutableReferences"]
    called = names([s["ast"] for s in said["sources"].values()], places)
    for number, found in places.items():
        for place in found:
            code[place["start"] : place["start"] + 32] = word(values[called[number]])
    path = folder / "runtime.hex"
    path.write_text(code.hex() + "\n")
    return path, creates


def in_solidity(project, mistake):
    """Make this mistake in the original's source."""
    _, file, old, new = mistake
    made = compile_original(project / "original", lambda source: refuse.replace(source / file, old, new))
    return made and ["--of", made[0]]


POOL, POSITION, TRANSFER, FULL = "UniswapV3Pool.sol", *(f"libraries/{n}.sol" for n in ("Position", "TransferHelper", "FullMath"))
BEFORE = "        uint256 balance0Before = balance0();\n        uint256 balance1Before = balance1();\n\n"
LOANS = """        if (amount0 > 0) TransferHelper.safeTransfer(token0, recipient, amount0);
        if (amount1 > 0) TransferHelper.safeTransfer(token1, recipient, amount1);

"""
FLASH = "IUniswapV3FlashCallback(msg.sender)"
MINT_BEFORE = """        if (amount0 > 0) balance0Before = balance0();
        if (amount1 > 0) balance1Before = balance1();
"""
MINT_TELLS = "        IUniswapV3MintCallback(msg.sender).uniswapV3MintCallback(amount0, amount1, data);\n"
OWES = """            (position.tokensOwed0, position.tokensOwed1) = (
                position.tokensOwed0 + uint128(amount0),
                position.tokensOwed1 + uint128(amount1)
            );
"""
SWAP_BEFORE = "            uint256 balance0Before = balance0();\n"
SWAP_TELLS = "            IUniswapV3SwapCallback(msg.sender).uniswapV3SwapCallback(amount0, amount1, data);\n"
MISTAKES = [
    ("the lock isn't closed", POOL, "        slot0.unlocked = false;\n        _;\n", "        _;\n"),
    ("nobody looks at the lock", POOL, "        require(slot0.unlocked, 'LOK');\n        slot0.unlocked = false;\n        _;", "        slot0.unlocked = false;\n        _;"),
    ("the pool stays locked", POOL, "        _;\n        slot0.unlocked = true;\n", "        _;\n"),
    ("the price can be set again", POOL, "        require(slot0.sqrtPriceX96 == 0, 'AI');\n", ""),
    ("anybody has the owner's rights", POOL, "        require(msg.sender == IUniswapV3Factory(factory).owner());\n", ""),
    ("the owner is asked for and not looked at", POOL, "        require(msg.sender == IUniswapV3Factory(factory).owner());\n", "        IUniswapV3Factory(factory).owner();\n"),
    ("the protocol may take a third", POOL, "(feeProtocol0 == 0 || (feeProtocol0 >= 4", "(feeProtocol0 == 0 || (feeProtocol0 >= 3"),
    ("the second part may be anything from 4 on", POOL, "(feeProtocol1 >= 4 && feeProtocol1 <= 10)", "(feeProtocol1 >= 4)"),
    ("the parts change places", POOL, "slot0.feeProtocol = feeProtocol0 + (feeProtocol1 << 4);", "slot0.feeProtocol = feeProtocol1 + (feeProtocol0 << 4);"),
    ("the protocol gets more than there is", POOL, "amount0 = amount0Requested > protocolFees.token0 ? protocolFees.token0 : amount0Requested;", "amount0 = amount0Requested;"),
    ("the last unit is taken too", POOL, "            if (amount1 == protocolFees.token1) amount1--; // ensure that the slot is not cleared, for gas savings\n", ""),
    ("what the protocol took is still owed", POOL, "            protocolFees.token0 -= amount0;\n", ""),
    ("the protocol is paid before that is noted", POOL, "            protocolFees.token1 -= amount1;\n            TransferHelper.safeTransfer(token1, recipient, amount1);\n", "            TransferHelper.safeTransfer(token1, recipient, amount1);\n            protocolFees.token1 -= amount1;\n"),
    ("the protocol gets the other token", POOL, "            protocolFees.token0 -= amount0;\n            TransferHelper.safeTransfer(token0,", "            protocolFees.token0 -= amount0;\n            TransferHelper.safeTransfer(token1,"),
    ("a position gets more than is owed", POOL, "amount1 = amount1Requested > position.tokensOwed1 ? position.tokensOwed1 : amount1Requested;", "amount1 = amount1Requested;"),
    ("what was collected is still owed", POOL, "            position.tokensOwed0 -= amount0;\n", ""),
    ("the wrong half is lowered", POOL, "            position.tokensOwed1 -= amount1;\n", "            position.tokensOwed0 -= amount1;\n"),
    ("a position is paid before that is noted", POOL, "            position.tokensOwed0 -= amount0;\n            TransferHelper.safeTransfer(token0, recipient, amount0);\n", "            TransferHelper.safeTransfer(token0, recipient, amount0);\n            position.tokensOwed0 -= amount0;\n"),
    ("a position is paid out for whoever is named", POOL, "Position.Info storage position = positions.get(msg.sender, tickLower, tickUpper);\n\n        amount0 =", "Position.Info storage position = positions.get(recipient, tickLower, tickUpper);\n\n        amount0 ="),
    ("the caller gets what others should", POOL, "            position.tokensOwed1 -= amount1;\n            TransferHelper.safeTransfer(token1, recipient,", "            position.tokensOwed1 -= amount1;\n            TransferHelper.safeTransfer(token1, msg.sender,"),
    ("positions with the same lower tick are one", POSITION, "abi.encodePacked(owner, tickLower, tickUpper)", "abi.encodePacked(owner, tickLower, tickLower)"),
    ("a token may refuse", TRANSFER, "require(success && (data.length == 0 || abi.decode(data, (bool))), 'TF');", "require(success, 'TF');"),
    ("a token may fail", TRANSFER, "require(success && (data.length == 0 || abi.decode(data, (bool))), 'TF');", "require(data.length == 0 || abi.decode(data, (bool)), 'TF');"),
    ("a loan's fee is rounded down", POOL, "FullMath.mulDivRoundingUp(amount0, fee, 1e6)", "FullMath.mulDiv(amount0, fee, 1e6)"),
    ("a loan costs nothing", POOL, "require(balance0Before.add(fee0) <= balance0After, 'F0');", "require(balance0Before <= balance0After, 'F0');"),
    ("nobody looks whether the second loan is back", POOL, "        require(balance1Before.add(fee1) <= balance1After, 'F1');\n", ""),
    ("the second loan is measured by the first token", POOL, "require(balance1Before.add(fee1) <= balance1After, 'F1');", "require(balance0Before.add(fee1) <= balance1After, 'F1');"),
    ("the pool looks what it has when the loan is out", POOL, BEFORE + LOANS, LOANS + BEFORE),
    ("a loan goes to the caller", POOL, "if (amount0 > 0) TransferHelper.safeTransfer(token0, recipient, amount0);\n        if (amount1", "if (amount0 > 0) TransferHelper.safeTransfer(token0, msg.sender, amount0);\n        if (amount1"),
    ("both loans are of the first token", POOL, "if (amount1 > 0) TransferHelper.safeTransfer(token1, recipient, amount1);\n\n        " + FLASH, "if (amount1 > 0) TransferHelper.safeTransfer(token0, recipient, amount1);\n\n        " + FLASH),
    ("the liquidity gets the protocol's part too", POOL, "FullMath.mulDiv(paid0 - fees0, FixedPoint128.Q128, _liquidity)", "FullMath.mulDiv(paid0, FixedPoint128.Q128, _liquidity)"),
    ("the first loan's part is the second's", POOL, "uint8 feeProtocol0 = slot0.feeProtocol % 16;\n            uint256", "uint8 feeProtocol0 = slot0.feeProtocol >> 4;\n            uint256"),
    ("the second loan's fee counts as the first's", POOL, "feeGrowthGlobal1X128 += FullMath.mulDiv(paid1 - fees1,", "feeGrowthGlobal0X128 += FullMath.mulDiv(paid1 - fees1,"),
    ("a division forgets what the remainder borrows", FULL, "            prod1 := sub(prod1, gt(remainder, prod0))\n", ""),
    ("a division's inverse has half of its bits", FULL, "        inv *= 2 - denominator * inv; // inverse mod 2**256\n", ""),
    ("a deposit is somebody else's", POOL, "owner: recipient,", "owner: msg.sender,"),
    ("a deposit is between other ticks", POOL, "owner: recipient,\n                    tickLower: tickLower,\n                    tickUpper: tickUpper,", "owner: recipient,\n                    tickLower: tickLower,\n                    tickUpper: tickLower,"),
    ("a deposit adds twice as much", POOL, "liquidityDelta: int256(amount).toInt128()", "liquidityDelta: (int256(amount) * 2).toInt128()"),
    ("a deposit of the first token isn't looked for", POOL, "require(balance0Before.add(amount0) <= balance0(), 'M0');", "require(balance0Before <= balance0(), 'M0');"),
    ("a deposit of the second token isn't looked for", POOL, "        if (amount1 > 0) require(balance1Before.add(amount1) <= balance1(), 'M1');\n", ""),
    ("a deposit of the second token is measured by the first", POOL, "require(balance1Before.add(amount1) <= balance1(), 'M1');", "require(balance1Before.add(amount1) <= balance0(), 'M1');"),
    ("the pool looks what it has when the deposit is there", POOL, MINT_BEFORE + MINT_TELLS, MINT_TELLS + MINT_BEFORE),
    ("a withdrawal adds liquidity", POOL, "liquidityDelta: -int256(amount).toInt128()", "liquidityDelta: int256(amount).toInt128()"),
    ("a withdrawal is from the position of whoever signed", POOL, "owner: msg.sender,", "owner: tx.origin,"),
    ("what was taken out isn't owed", POOL, OWES, ""),
    ("what was taken out of the second token is forgotten", POOL, "if (amount0 > 0 || amount1 > 0) {\n            (position", "if (amount0 > 0) {\n            (position"),
    ("what was taken out is owed the wrong way round", POOL, OWES, OWES.replace("uint128(amount0)", "uint128(amount2)").replace("uint128(amount1)", "uint128(amount0)").replace("amount2", "amount1")),
    ("what was taken out replaces what was owed", POOL, OWES, OWES.replace("position.tokensOwed0 + ", "")),
    ("nobody looks at the lock before a swap", POOL, "        require(slot0Start.unlocked, 'LOK');\n", ""),
    ("the pool is open during a swap", POOL, "        slot0.unlocked = false;\n\n        SwapCache", "        SwapCache"),
    ("a swap gives to the caller", POOL, "if (amount1 < 0) TransferHelper.safeTransfer(token1, recipient,", "if (amount1 < 0) TransferHelper.safeTransfer(token1, msg.sender,"),
    ("a swap gives the token that it takes", POOL, "if (amount0 < 0) TransferHelper.safeTransfer(token0,", "if (amount0 < 0) TransferHelper.safeTransfer(token1,"),
    ("a swap gives as much as it takes", POOL, "uint256(-amount1));", "uint256(amount0));"),
    ("a swap costs nothing", POOL, "require(balance0Before.add(uint256(amount0)) <= balance0(), 'IIA');", "require(balance0Before <= balance0(), 'IIA');"),
    ("nobody looks whether a swap is paid", POOL, "            require(balance1Before.add(uint256(amount1)) <= balance1(), 'IIA');\n", ""),
    ("the pool looks what it has when a swap is paid", POOL, SWAP_BEFORE + SWAP_TELLS, SWAP_TELLS + SWAP_BEFORE),
    ("the pool stays locked after a swap", POOL, "state.tick);\n        slot0.unlocked = true;\n", "state.tick);\n"),
]  # fmt: skip


def main():
    if sys.argv[1:2] == ["plant"]:
        return refuse.main(HERE, MISTAKES, 4, in_solidity, sys.argv[2:])
    if sys.argv[1:]:
        sys.exit(__doc__)
    folder = HERE / "out/original"
    # Only this script writes there.
    shutil.rmtree(folder, ignore_errors=True)
    path, creates = compile_original(folder)
    print(f"The original has {len(path.read_text()) // 2:,} bytes, in {path}", flush=True)
    if creates.hex() != CREATES or address(creates) != POOL_AT:
        sys.exit(f"This isn't the pool that is deployed on Ethereum: the hash of its creation code is {creates.hex()}")
    print(f"The code that creates it has the hash that Uniswap's routers find pools by, and gives the address {POOL_AT:#x}", flush=True)
    return subprocess.run([sys.executable, refuse.TOOL, "prove", HERE, "--of", path]).returncode


if __name__ == "__main__":
    sys.exit(main())
