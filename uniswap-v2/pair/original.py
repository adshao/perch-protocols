#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prove the pair's rules of the original, from the bytecode that Solidity made of it.

V2_CORE=path/to/v2-core python3 uniswap-v2/pair/original.py                      prove them
V2_CORE=path/to/v2-core python3 uniswap-v2/pair/original.py plant [NUMBER...]    plant mistakes in the original, one at
                                                                                     a time, and see that the proofs then fail

It needs `node`, and the compiler that the original's own `yarn` installs. Nothing is written in V2_CORE.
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

# The hash of the code that creates a pair. The router that is deployed on Ethereum has it too: it finds the pairs by it.
CREATES = "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"
SETTINGS = {
    "evmVersion": "istanbul",
    "optimizer": {"enabled": True, "runs": 999999},
    "outputSelection": {"*": {"*": ["evm.bytecode.object", "evm.deployedBytecode.object"]}},
}
COMPILE = """const solc = require(process.argv[1]);
process.stdout.write(solc.compile(require('fs').readFileSync(0, 'utf8')));"""


def original():
    path = os.environ.get("V2_CORE") or sys.exit("V2_CORE has to name a copy of github.com/Uniswap/v2-core, after `yarn`")
    return Path(path).resolve()


def compile_original(folder, change=lambda source: []):
    """Write the runtime of the original, after this change of its source. Return the file's path, and the hash of the
    code that creates it."""
    folder.mkdir(parents=True)
    source = folder / "contracts"
    shutil.copytree(original() / "contracts", source, ignore=shutil.ignore_patterns("test"))
    if change(source) is None:
        return None
    sources = {str(p.relative_to(folder)): {"content": p.read_text()} for p in sorted(source.rglob("*.sol"))}
    asked = json.dumps({"language": "Solidity", "sources": sources, "settings": SETTINGS})
    command = ["node", "-e", COMPILE, original() / "node_modules/solc"]
    said = json.loads(subprocess.run(command, input=asked, check=True, capture_output=True, text=True).stdout)
    if wrong := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
        raise SystemExit("\n".join(wrong))
    made = said["contracts"]["contracts/UniswapV2Pair.sol"]["UniswapV2Pair"]["evm"]
    path = folder / "runtime.hex"
    path.write_text(made["deployedBytecode"]["object"] + "\n")
    return path, keccak(bytes.fromhex(made["bytecode"]["object"])).hex()


def in_solidity(project, mistake):
    """Make this mistake in the original's source."""
    _, file, old, new = mistake
    made = compile_original(project / "original", lambda source: refuse.replace(source / file, old, new))
    return made and ["--of", made[0]]


PAIR, SAFE, MATH = "UniswapV2Pair.sol", "libraries/SafeMath.sol", "libraries/Math.sol"
MISTAKES = [
    ("the lock isn't closed", PAIR, "        unlocked = 0;\n", ""),
    ("nobody looks at the lock", PAIR, "        require(unlocked == 1, 'UniswapV2: LOCKED');\n", ""),
    ("the reserves can be synced while the pair is locked", PAIR, "function sync() external lock {", "function sync() external {"),
    ("anybody chooses the tokens", PAIR, "        require(msg.sender == factory, 'UniswapV2: FORBIDDEN'); // sufficient check\n", ""),
    ("a swap costs 0.2%", PAIR, "amount1In.mul(3)", "amount1In.mul(2)"),
    ("a swap may cost a millionth of the pool", PAIR, "mul(1000**2)", "mul(1000**2 - 1)"),
    ("a swap may ask for all of the first reserve", PAIR, "amount0Out < _reserve0 &&", "amount0Out <= _reserve0 &&"),
    ("a swap needn't pay for the second token", PAIR, "balance1.mul(1000).sub(amount1In.mul(3));", "balance1.mul(1000).add(amount1In.mul(3));"),
    ("a big balance is cut off", PAIR, "balance0 <= uint112(-1) && ", ""),
    ("the reserves change places", PAIR, "        reserve0 = uint112(balance0);\n        reserve1 = uint112(balance1);", "        reserve0 = uint112(balance1);\n        reserve1 = uint112(balance0);"),
    ("a deposit counts by its better half", MATH, "z = x < y ? x : y;", "z = x < y ? y : x;"),
    ("shares are rounded up", PAIR, "amount0.mul(_totalSupply) / _reserve0,", "amount0.mul(_totalSupply) / _reserve0 + 1,"),
    ("the first shares aren't a root", PAIR, "Math.sqrt(amount0.mul(amount1)).sub(", "amount0.mul(amount1).sub("),
    ("the protocol gets a fifth", PAIR, "rootK.mul(5)", "rootK.mul(4)"),
    ("a payout is measured by less supply", PAIR, "amount0 = liquidity.mul(balance0) / _totalSupply;", "amount0 = liquidity.mul(balance0) / _totalSupply.sub(1);"),
    ("a payout leaves out the protocol's new shares", PAIR, "        bool feeOn = _mintFee(_reserve0, _reserve1);\n        uint _totalSupply = totalSupply; // gas savings, must be defined here since totalSupply can update in _mintFee\n        amount0 =", "        uint _totalSupply = totalSupply;\n        bool feeOn = _mintFee(_reserve0, _reserve1);\n        amount0 ="),
    ("shares aren't burned", PAIR, "        _burn(address(this), liquidity);\n", ""),
    ("a sum may overflow", SAFE, "require((z = x + y) >= x, 'ds-math-add-overflow');", "z = x + y;"),
    ("a difference may be less than nothing", SAFE, "require((z = x - y) <= x, 'ds-math-sub-underflow');", "z = x - y;"),
    ("a product may overflow", SAFE, "require(y == 0 || (z = x * y) / y == x, 'ds-math-mul-overflow');", "z = x * y;"),
    ("the root goes on for too long", MATH, "while (x < z) {", "while (x <= z) {"),
    ("the root of 3 is 2", MATH, "z = 1;", "z = y > 2 ? 2 : 1;"),
    ("the root starts too low", MATH, "uint x = y / 2 + 1;", "uint x = y / 2;"),
]  # fmt: skip


def main():
    if sys.argv[1:2] == ["plant"]:
        return refuse.main(HERE, MISTAKES, 5, in_solidity, sys.argv[2:])
    if sys.argv[1:]:
        sys.exit(__doc__)
    folder = HERE / "out/original"
    # Only this script writes there.
    shutil.rmtree(folder, ignore_errors=True)
    path, creates = compile_original(folder)
    print(f"The original has {len(path.read_text()) // 2:,} bytes, in {path}", flush=True)
    if creates != CREATES:
        sys.exit(f"This isn't the pair that is deployed on Ethereum: the hash of its creation code is {creates}")
    print("The code that creates it has the hash that the deployed router finds pairs by", flush=True)
    return subprocess.run([sys.executable, refuse.TOOL, "prove", HERE, "--of", path]).returncode


if __name__ == "__main__":
    sys.exit(main())
