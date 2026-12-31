# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile what Uniswap's tests of v3 deploy, for the original and for this version.

The tests set the pool's clock. The original's `MockTimeUniswapV3Pool` can do that, and so can a copy of the Rattle
pool, which this makes: only what gives the time differs, and four functions are added.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
TOOL = PERCH / "tool/perch.py"

FUNCTIONS = """
    function time() external view returns (uint256);
    function setFeeGrowthGlobal0X128(uint256 growth) external;
    function setFeeGrowthGlobal1X128(uint256 growth) external;
    function advanceTime(uint256 by) external;
"""
BODIES = """
pub fn time(env: &mut Env, state: &State) -> Outcome<U256> {
    Ok(state.clock.get())
}

pub fn set_fee_growth_global0_x128(env: &mut Env, state: &mut State, growth: U256) -> Outcome<()> {
    state.growth0.set(growth);
    Ok(())
}

pub fn set_fee_growth_global1_x128(env: &mut Env, state: &mut State, growth: U256) -> Outcome<()> {
    state.growth1.set(growth);
    Ok(())
}

pub fn advance_time(env: &mut Env, state: &mut State, by: U256) -> Outcome<()> {
    state.clock.set(state.clock.get().wrapping_add(by));
    Ok(())
}
"""


def replace(path, *changes):
    text = path.read_text()
    for old, new, count in changes:
        if text.count(old) != count:
            sys.exit(f"{path}: {old!r} is there {text.count(old)} times")
        text = text.replace(old, new)
    path.write_text(text)


def with_clock(work):
    """The creation code of a pool whose time the tests set."""
    copy = work / "pool"
    shutil.copytree(HERE / "pool", copy, ignore=shutil.ignore_patterns("out"))
    replace(copy / "interface/IUniswapV3Pool.sol", ("interface IUniswapV3Pool {", "interface IUniswapV3Pool {" + FUNCTIONS, 1))
    # The clock's slot comes after eight others and 65,535 observations.
    replace(
        copy / "src/contract.rt",
        ("fn time(env: &Env) -> u32 {\n    env.time()", "fn clock(env: &Env) -> u32 {\n    env.peek(&0, U256::from(65543))", 1),
        ("    pub observations: Observations,\n", "    pub observations: Observations,\n    pub clock: Slot,\n", 1),
        ("    let maker = env.caller();\n", "    let maker = env.caller();\n    state.clock.set(U256::from(1601906400));\n", 1),
        ("// The oracle.\n", BODIES + "\n// The oracle.\n", 1),
    )
    text = (copy / "src/contract.rt").read_text()
    for old in ("= time(env)", "time: time(env)", ", time(env)"):
        text = text.replace(old, old.replace("time(env)", "clock(env)"))
    (copy / "src/contract.rt").write_text(text)
    subprocess.run([sys.executable, TOOL, "build", copy], check=True)
    return code(copy / "out/IUniswapV3Pool.json")


def code(path):
    return json.loads(path.read_text())["bytecode"]["object"]


def compile_all(solc, folder):
    """Hardhat's artifact of each contract in this folder."""
    files = [str(p.relative_to(folder)) for p in (folder / "contracts").rglob("*.sol") if "Echidna" not in p.name]
    given = {
        "language": "Solidity",
        "sources": {f: {"urls": [f]} for f in files},
        "settings": {
            "optimizer": {"enabled": True, "runs": 800},
            "metadata": {"bytecodeHash": "none"},
            "outputSelection": {"*": {"*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object"]}},
        },
    }
    p = subprocess.run(
        [solc, "--standard-json", "--allow-paths", folder], input=json.dumps(given), capture_output=True, text=True, cwd=folder
    )
    made = json.loads(p.stdout)
    if errors := [e["formattedMessage"] for e in made.get("errors", []) if e["severity"] == "error"]:
        sys.exit("\n".join(errors))
    for source, contracts in made["contracts"].items():
        for name, c in contracts.items():
            path = folder / "artifacts" / source / f"{name}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            artifact = {
                "_format": "hh-sol-artifact-1",
                "contractName": name,
                "sourceName": source,
                "abi": c["abi"],
                "bytecode": "0x" + c["evm"]["bytecode"]["object"],
                "deployedBytecode": "0x" + c["evm"]["deployedBytecode"]["object"],
                "linkReferences": {},
                "deployedLinkReferences": {},
            }
            path.write_text(json.dumps(artifact))


def main(solc, work):
    original, ours = work / "original", work / "rattle"
    pool = with_clock(work)
    deployer = ours / "contracts/test/MockTimeUniswapV3PoolDeployer.sol"
    replace(
        deployer,
        ("pool = address(\n            new MockTimeUniswapV3Pool{salt: ", "bytes memory made = CODE;\n        bytes32 salt = ", 1),
        ("}()\n        );\n", ";\n        assembly {\n            pool := create2(0, add(made, 32), mload(made), salt)\n        }\n        require(pool != address(0));\n", 1),
        ("    Parameters public override", f'    bytes constant CODE = hex"{pool[2:]}";\n    Parameters public override', 1),
    )
    compile_all(solc, original)
    compile_all(solc, ours)
    for name, made in (
        ("UniswapV3Pool", code(HERE / "pool/out/IUniswapV3Pool.json")),
        ("UniswapV3Factory", code(HERE / "factory/out/IUniswapV3Factory.json")),
        ("test/MockTimeUniswapV3Pool", pool),
    ):
        path = ours / f"artifacts/contracts/{name}.sol/{name.split('/')[-1]}.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | {"bytecode": made, "deployedBytecode": "0x"}))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
