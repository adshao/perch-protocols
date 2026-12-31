#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove what the tokens of Aave v3 do with shares, of the original's bytecode, as Solidity makes it, and that only the
functions in these proofs, and the one that sets a token up, can change how many shares there are.

AAVE=path/to/aave-v3-core python3 aave-v3/original.py                      prove it
AAVE=path/to/aave-v3-core python3 aave-v3/original.py plant [NUMBER...]    plant mistakes in the original, one at a
                                                                               time, and see that the proofs then fail
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(PERCH / x) for x in ("tool", "compiler", "lifter")]

import certify  # noqa: E402
import refuse  # noqa: E402

PROOFS = HERE / "tokens/proofs"
# The original's own settings, in its hardhat.config.ts.
SETTINGS = """[profile.default]
src = "contracts"
libs = []
solc = "0.8.10"
optimizer = true
optimizer_runs = 100000
bytecode_hash = "none"
evm_version = "london"
"""
# What the constructor writes into the code: the chain, and the addresses of the provider and of the pool on Ethereum.
WRITTEN = [1, 0x2F39D218133AFAB8F2B819B1066C7E434AD94E9E, 0x87870BCA3F3FD6335C3F4CE8392D69350B4FA4E2]
# Each token has a folder with its own proofs, which rest on those in `shared`. Here is the word with the total of its
# shares, and which functions may change that.
TOKENS = {
    "AToken": (54, {"mint", "burn", "mintToTreasury", "initialize"}),
    "VariableDebtToken": (58, {"mint", "burn", "initialize"}),
}

BASE = "protocol/tokenization/"
ATOKEN, DEBT, SCALED, PLAIN, SUPPLY = (
    BASE + x
    for x in (
        "AToken.sol",
        "VariableDebtToken.sol",
        "base/ScaledBalanceTokenBase.sol",
        "base/IncentivizedERC20.sol",
        "base/MintableIncentivizedERC20.sol",
    )
)
RAYS = "protocol/libraries/math/WadRayMath.sol"
DIVIDES = "c := div(add(mul(a, RAY), div(b, 2)), b)"
MINTS = "_mint(onBehalfOf, amountScaled.toUint128());"
BURNS = "_burn(user, amountScaled.toUint128());"
SENDS = "_userState[sender].balance = oldSenderBalance - amount;"
RECEIVES = "uint128 oldRecipientBalance = _userState[recipient].balance;"
PAYS = "safeTransfer(receiverOfUnderlying, amount)"
USES = "_approve(sender, _msgSender(), _allowances[sender][_msgSender()] - castAmount);"
MISTAKES = [
    ("shares are rounded up", RAYS, DIVIDES, "c := div(add(mul(a, RAY), sub(b, 1)), b)"),
    ("shares are rounded down", RAYS, DIVIDES, "c := div(mul(a, RAY), b)"),
    ("anybody may make shares of a deposit", ATOKEN, "onlyPool returns (bool)", "returns (bool)"),
    ("anybody may burn a deposit", ATOKEN, "onlyPool {\n    _burnScaled", "{\n    _burnScaled"),
    ("anybody may make shares for the treasury", ATOKEN, "onlyPool {\n    if (amount == 0)", "{\n    if (amount == 0)"),
    ("anybody may move shares as a sale does", ATOKEN, "onlyPool {\n    // Being a normal", "{\n    // Being a normal"),
    ("a burn pays one more", ATOKEN, PAYS, "safeTransfer(receiverOfUnderlying, amount + 1)"),
    ("a burn pays the wrong one", ATOKEN, PAYS, "safeTransfer(from, amount)"),
    ("an amount can be paid for no shares", SCALED, "    require(amountScaled != 0, Errors.INVALID_BURN_AMOUNT);\n", ""),
    ("an amount can be taken for no shares", SCALED, "    require(amountScaled != 0, Errors.INVALID_MINT_AMOUNT);\n", ""),
    ("the treasury's shares go to the pool", ATOKEN, "_mintScaled(address(POOL), _treasury,", "_mintScaled(address(POOL), address(POOL),"),
    ("too many shares are cut off when made", SCALED, MINTS, "_mint(onBehalfOf, uint128(amountScaled));"),
    ("too many shares are cut off when burnt", SCALED, BURNS, "_burn(user, uint128(amountScaled));"),
    ("new shares aren't in the total", SUPPLY, "_totalSupply = oldTotalSupply + amount;", "_totalSupply = oldTotalSupply;"),
    ("burnt shares stay in the total", SUPPLY, "_totalSupply = oldTotalSupply - amount;", "_totalSupply = oldTotalSupply;"),
    ("more shares can be burnt than a user has", SUPPLY, "_userState[account].balance = oldAccountBalance - amount;", "unchecked { _userState[account].balance = oldAccountBalance - amount; }"),
    ("who sends to themself gets more", PLAIN, SENDS + "\n    " + RECEIVES, RECEIVES + "\n    " + SENDS),
    ("who sends keeps the shares", PLAIN, SENDS, ""),
    ("what was allowed can be sent again and again", PLAIN, USES, ""),
    ("the one who gets shares has to have allowed it", PLAIN, USES, USES.replace("sender", "recipient")),
    ("anybody may be made to owe", DEBT, "onlyPool returns (bool, uint256)", "returns (bool, uint256)"),
    ("anybody's debt can be burnt", DEBT, "onlyPool returns (uint256)", "returns (uint256)"),
    ("a debt for another needs no leave", DEBT, "      _decreaseBorrowAllowance(onBehalfOf, user, amount);\n", ""),
    ("leave to borrow is the wrong way round", DEBT, "_decreaseBorrowAllowance(onBehalfOf, user, amount)", "_decreaseBorrowAllowance(user, onBehalfOf, amount)"),
    ("anybody may change the total", PLAIN, "  /// @inheritdoc IERC20\n  function approve(", "  function gift(uint128 n) external { _totalSupply += n; }\n\n  /// @inheritdoc IERC20\n  function approve("),
]  # fmt: skip


def original():
    path = os.environ.get("AAVE") or sys.exit("AAVE has to name a copy of github.com/aave/aave-v3-core")
    return Path(path).resolve() / "contracts"


def build(folder, sources, change=None):
    """Compile some of the original's contracts in this new folder, after this change of its source."""
    folder.mkdir(parents=True)
    shutil.copytree(original(), folder / "contracts", ignore=shutil.ignore_patterns("mocks", "misc"))
    (folder / "foundry.toml").write_text(SETTINGS)
    if change:
        change(folder / "contracts")
    environment = os.environ | {"FOUNDRY_DISABLE_NIGHTLY_WARNING": "1"}
    made = subprocess.run(
        ["forge", "build", "--offline", *sources], cwd=folder, env=environment, capture_output=True, text=True
    )
    if made.returncode:
        raise ValueError((made.stdout + made.stderr)[-3000:])


def compile_original(folder, change=None):
    """Write the runtimes of the original's tokens, after this change of its source."""
    build(folder, [f"contracts/protocol/tokenization/{name}.sol" for name in TOKENS], change)
    for name in TOKENS:
        built = json.loads((folder / f"out/{name}.sol/{name}.json").read_text())["deployedBytecode"]
        code = bytearray.fromhex(built["object"].removeprefix("0x"))
        # The compiler numbers them in the order in which the source has them.
        places = sorted(built["immutableReferences"].items(), key=lambda x: int(x[0]))
        for (_, where), value in zip(places, WRITTEN, strict=True):
            for place in where:
                code[place["start"] : place["start"] + 32] = value.to_bytes(32, "big")
        (folder / f"{name}.hex").write_text(code.hex() + "\n")


def prepare(folder, name):
    """Prove what the bytecode of a token does, block by block, and put the proofs about it beside that."""
    out = folder / name
    certify.certify(bytes.fromhex((folder / f"{name}.hex").read_text()), None, out / "certificate")
    source = out / "source/src"
    source.mkdir(parents=True)
    modules = [p for part in ("shared", name) for p in sorted((PROOFS / part).glob("*.antt"))]
    for module in modules:
        shutil.copy(module, source)
    (source / "Lib.antt").write_text("".join(f"pub mod {p.stem}\n" for p in modules))
    return out


def only_these(folder, name):
    """Prove that no other function can change the total of the shares."""
    word, may = TOKENS[name]
    built = json.loads((folder / f"out/{name}.sol/{name}.json").read_text())
    code = (folder / f"{name}.hex").read_text().strip()
    artifact = folder / f"{name}.json"
    artifact.write_text(json.dumps({"abi": built["abi"], "deployedBytecode": {"object": "0x" + code}}))
    made = subprocess.run(
        [sys.executable, refuse.TOOL, "writers", artifact, str(word), "--jobs", "3"], capture_output=True, text=True
    )
    found = set(re.findall(r"^(\w+)\(.* may change word", made.stdout, re.M))
    if made.returncode or found != may:
        raise ValueError(
            f"{name}: these may change the total, in `{', '.join(sorted(found - may)) or 'unclear'}`\n{made.stderr}"
        )
    return (
        f"{name}: only {', '.join(sorted(may))} can change the total of the shares, and both kernels accept the proof"
    )


def prove(folder, name):
    out = prepare(folder, name)
    size = len((folder / f"{name}.hex").read_text()) // 2
    return f"{name}, {size:,} bytes: both kernels accept {', '.join(certify.prove(out / 'source', out, 'other'))}"


def attempt(mistake, plain):
    """Which proofs fail for the tokens that this mistake changes."""
    _, file, old, new = mistake
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / "tokens"
        there = []
        try:
            compile_original(folder, lambda source: there.append(refuse.replace(source / file, old, new)))
        except ValueError:
            return "compile"
        changed = [n for n in TOKENS if (folder / f"{n}.hex").read_text() != plain[n]]
        if there != [[]] or not changed:
            return "missing"
        for name in changed:
            for check in (prove, only_these) if "gift" in new else (prove,):
                try:
                    check(folder, name)
                except ValueError as e:
                    failed = re.findall(
                        r"(?:^\S*src/\w+\.antt:\d+:\d+: (?!DependsOn|note|warning)\w+: |total, )in `([^`]+)`",
                        str(e),
                        re.M,
                    )
                    return (
                        f"refused by {name}'s {', '.join(dict.fromkeys(failed))}"
                        if failed
                        else f"broken: {str(e)[-300:]}"
                    )
        return "accepted"


def plant(numbers):
    mistakes = [MISTAKES[int(n)] for n in numbers] or MISTAKES
    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(4) as pool:
        compile_original(Path(work) / "tokens")
        plain = {n: (Path(work) / f"tokens/{n}.hex").read_text() for n in TOKENS}
        missed = 0
        for mistake, result in zip(mistakes, pool.map(lambda m: attempt(m, plain), mistakes), strict=True):
            missed += not result.startswith("refused")
            print(f"{result if result.startswith('refused') else result.upper()}: {mistake[0]}", flush=True)
    return missed


def main():
    if sys.argv[1:2] == ["plant"]:
        return plant(sys.argv[2:]) > 0
    if sys.argv[1:]:
        sys.exit(__doc__)
    folder = HERE / "out/tokens"
    # Only this script writes there.
    shutil.rmtree(folder, ignore_errors=True)
    try:
        compile_original(folder)
        with ThreadPoolExecutor(4) as pool:
            for line in pool.map(
                lambda work: work[0](folder, work[1]), [(f, n) for f in (prove, only_these) for n in TOKENS]
            ):
                print(line, flush=True)
    except ValueError as e:
        sys.exit(f"The proofs don't hold: {e}")


if __name__ == "__main__":
    sys.exit(main())
