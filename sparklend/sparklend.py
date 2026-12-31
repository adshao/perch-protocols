#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove Aave v3's rules about shares of the bytecode that SparkLend runs on Ethereum. The proofs are those of ../aave-v3.

SPARKLEND=FOLDER python3 sparklend/sparklend.py prove CODE.hex... [--keep FOLDER]    the deployed bytecode
SPARKLEND=FOLDER python3 sparklend/sparklend.py whose CODE.hex... [--list]           whose shares a call may change: needs all ten codes
SPARKLEND=FOLDER python3 sparklend/sparklend.py plant [NUMBER...]                    mistakes in the tokens' source, one at a time
SPARKLEND=FOLDER python3 sparklend/sparklend.py plant-pool [NUMBER...]               the same for the pool
SPARKLEND=FOLDER python3 sparklend/sparklend.py plant-whose [NUMBER...]              mistakes that `whose` has to refuse

Each file of code has the name of its contract, such as AToken.hex. SPARKLEND names a folder with the verified source of each, such as
AToken.json, see README.md. solc alone compiles it, and nothing of it is run. The pool and its libraries need all eight sources."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
AAVE = HERE.parent / "aave-v3"
sys.path[:0] = [str(HERE / "rights"), str(AAVE), str(AAVE / "pool")]

import of_pool  # noqa: E402
import of_tokens  # noqa: E402
import original  # noqa: E402
import rights  # noqa: E402
import rising  # noqa: E402

certify, explain, refuse = original.certify, rising.explain, original.refuse
SOLC = Path(os.environ.get("SOLC_0_8_10") or Path.home() / ".svm/0.8.10/solc-0.8.10")
# The addresses of the provider and of the pool, which the constructors write into the code.
PROVIDER, POOL = 0x02C3EA4E34C0CBD694D2ADFA2C690EECBC1793EE, of_tokens.POOL
# Which of the mistakes in `original.py` to plant in the tokens: each is about another thing that they must do.
TOKEN_MISTAKES = [original.MISTAKES[n] for n in (1, 6, 16, 22, 24)]
# Mistakes in what Spark changed in the pool, as in `rising.py`: where a flash loan isn't paid back, what runs again with a new
# revision, and beside the function that is new.
FLASH, MAIN = "protocol/libraries/logic/FlashLoanLogic.sol", "protocol/pool/Pool.sol"
KEPT, START = "revert('FLASHLOAN_INTO_BORROW_DEPRECATED');", "    _maxStableRateBorrowSizePercent = 0.25e4;\n"
COUNT = "  function getReservesCount() external view virtual override returns (uint256) {\n    return _reservesCount;\n  }\n"
POOL_MISTAKES = [
    ("a loan that is kept sets what deposits are worth", "FlashLoanLogic", 1, FLASH, KEPT, "reservesData[vars.currentAsset].liquidityIndex = uint128(vars.currentAmount);"),
    ("a loan that is kept ends all debts", "FlashLoanLogic", 2, FLASH, KEPT, "reservesData[vars.currentAsset].variableBorrowIndex = 0;"),
    ("the new revision starts the first asset's deposits anew", "Pool", 1, MAIN, START, START + "    _reserves[_reservesList[0]].liquidityIndex = 1e27;\n"),
    ("a new function starts an asset's debts anew", "Pool", 2, MAIN, COUNT, COUNT + "\n  function restart(address asset) external {\n    _reserves[asset].variableBorrowIndex = 1e27;\n  }\n"),
]  # fmt: skip
# Mistakes for `whose`: what is wrong, in which contract and function, and what stands in the source instead of what.
LOGIC = "protocol/libraries/logic"
EMODE, BRIDGE, SUPPLY, BORROW, LIQUIDATE = (f"{LOGIC}/{x}Logic.sol" for x in ("EMode", "Bridge", "Supply", "Borrow", "Liquidation"))
ATOKEN, DEBT, DELEGATED, PLAIN = (f"protocol/tokenization/{x}.sol" for x in ("AToken", "VariableDebtToken", "base/DebtTokenBase", "base/IncentivizedERC20"))
CATEGORY, NAMES = "    usersEModeCategory[msg.sender] = params.categoryId;\n", "      msg.sender,\n      onBehalfOf,\n"
DEPOSITS, BURNS = "    bool isFirstSupply = IAToken(reserveCache.aTokenAddress).mint(\n", "    IAToken(reserveCache.aTokenAddress).burn(\n      msg.sender,\n      params.to,\n"
OWES, SELLS = "mint(params.user, params.onBehalfOf, params.amount, reserveCache.nextVariableBorrowIndex)", "    vars.collateralAToken.burn(\n      params.user,\n      msg.sender,\n"
BORROWS, USES = "        user: msg.sender,\n        onBehalfOf: onBehalfOf,\n", "        _usersConfig[msg.sender],\n        DataTypes.ExecuteWithdrawParams({\n"
REPAYS, BACKS = "safeTransferFrom(\n      params.receiverAddress,\n", "safeTransferFrom(msg.sender, reserveCache.aTokenAddress, added)"
MAKES = "external virtual override onlyPool returns (bool) {\n    return _mintScaled(caller, onBehalfOf, amount, index);"
SEIZES = "    uint256 value\n  ) external virtual override onlyPool {"
SIGNED = "require(owner == ecrecover(digest, v, r, s), Errors.INVALID_SIGNATURE);"
ENDS = "  ) external virtual override onlyPool returns (uint256) {\n    _burnScaled("
WHOSE_MISTAKES = [
    ("somebody else's category is chosen", "EModeLogic", "executeSetUserEMode", EMODE, CATEGORY, "    usersEModeCategory[params.oracle] = params.categoryId;\n"),
    ("a category ends what somebody uses", "EModeLogic", "executeSetUserEMode", EMODE, CATEGORY, CATEGORY + "    userConfig.data = 0;\n"),
    ("the caller becomes an asset's token", "EModeLogic", "executeSetUserEMode", EMODE, CATEGORY, CATEGORY + "    reservesData[params.oracle].aTokenAddress = msg.sender;\n"),
    ("a deposit is seized beside", "EModeLogic", "executeSetUserEMode", EMODE, CATEGORY, CATEGORY + "    (bool done, ) = reservesList[0].call(abi.encodeWithSelector(0xf866c319, params.oracle, msg.sender, 1));\n    require(done);\n"),
    ("a bridge's deposit is another's", "BridgeLogic", "executeMintUnbacked", BRIDGE, NAMES, NAMES.replace("onBehalfOf", "reserveCache.aTokenAddress")),
    ("somebody else pays for a bridge", "BridgeLogic", "executeBackUnbacked", BRIDGE, BACKS, BACKS.replace("msg.sender", "address(uint160(protocolFeeBps))")),
    ("a bridge's deposit takes cover away", "BridgeLogic", "executeMintUnbacked", BRIDGE, "userConfig.setUsingAsCollateral(reserve.id, true)", "userConfig.setUsingAsCollateral(reserve.id, false)"),
    ("a deposit makes a debt", "SupplyLogic", "executeSupply", SUPPLY, DEPOSITS, DEPOSITS.replace("aTokenAddress", "variableDebtTokenAddress")),
    ("a deposit is of another asset", "SupplyLogic", "executeSupply", SUPPLY, DEPOSITS, DEPOSITS.replace("reserveCache.", "reservesData[params.onBehalfOf].")),
    ("a withdrawal burns the receiver's", "SupplyLogic", "executeWithdraw", SUPPLY, BURNS, BURNS.replace("msg.sender", "params.to")),
    ("a debt for another looks like their own", "BorrowLogic", "executeBorrow", BORROW, OWES, OWES.replace("params.user", "params.onBehalfOf")),
    ("collateral is sold to another", "LiquidationLogic", "executeLiquidationCall", LIQUIDATE, SELLS, SELLS.replace("msg.sender", "params.priceOracle")),
    ("the pool says that the debtor borrows", "Pool", "borrow", MAIN, BORROWS, BORROWS.replace("msg.sender", "onBehalfOf")),
    ("a withdrawal uses the receiver's cover", "Pool", "withdraw", MAIN, USES, USES.replace("msg.sender", "to")),
    ("another repays a flash loan", "FlashLoanLogic", "executeFlashLoanSimple", FLASH, REPAYS, REPAYS.replace("params.receiverAddress", "address(uint160(params.amount))")),
    ("anybody makes deposits", "AToken", "mint", ATOKEN, MAKES, MAKES.replace("onlyPool ", "")),
    ("a burn is the receiver's", "AToken", "burn", ATOKEN, "    _burnScaled(from, receiverOfUnderlying,", "    _burnScaled(receiverOfUnderlying, receiverOfUnderlying,"),
    ("anybody seizes deposits", "AToken", "transferOnLiquidation", ATOKEN, SEIZES, SEIZES.replace("onlyPool ", "")),
    ("an allowance is another's", "AToken", "approve", PLAIN, "    _approve(_msgSender(), spender, amount);\n    return true;", "    _approve(spender, _msgSender(), amount);\n    return true;"),
    ("a permit needs no signature", "AToken", "permit", ATOKEN, SIGNED, SIGNED.replace("owner ==", "address(0) !=")),
    ("the amount of a permit isn't signed", "AToken", "permit", ATOKEN, "PERMIT_TYPEHASH, owner, spender, value,", "PERMIT_TYPEHASH, owner, spender, deadline,"),
    ("a debt uses the borrower's leave", "VariableDebtToken", "mint", DEBT, "_decreaseBorrowAllowance(onBehalfOf, user, amount);", "_decreaseBorrowAllowance(user, onBehalfOf, amount);"),
    ("a debt is another's", "VariableDebtToken", "mint", DEBT, "_mintScaled(user, onBehalfOf, amount, index)", "_mintScaled(onBehalfOf, address(uint160(index)), amount, index)"),
    ("a debt uses one less of the leave", "VariableDebtToken", "mint", DELEGATED, "_borrowAllowances[delegator][delegatee] - amount;", "_borrowAllowances[delegator][delegatee] - (amount - 1);"),
    ("anybody burns debts", "VariableDebtToken", "burn", DEBT, ENDS, ENDS.replace("onlyPool ", "")),
    ("leave to borrow is another's", "VariableDebtToken", "approveDelegation", DELEGATED, "_approveDelegation(_msgSender(), delegatee, amount);", "_approveDelegation(delegatee, _msgSender(), amount);"),
    ("who may borrow isn't signed", "VariableDebtToken", "delegationWithSig", DELEGATED, "DELEGATION_WITH_SIG_TYPEHASH, delegatee, value,", "DELEGATION_WITH_SIG_TYPEHASH, value, value,"),
]  # fmt: skip



def given(name):
    """The verified source of this contract, as Sourcify gives it."""
    path = os.environ.get("SPARKLEND") or sys.exit("SPARKLEND has to name the folder with the verified sources, see README.md")
    record = json.loads((Path(path) / f"{name}.json").read_text())
    return record.get("stdJsonInput", record)


def build(folder, sources, change=None):
    """What `original.build` does, of Spark's sources and with solc alone."""
    asked, texts = {}, {}
    for path in sources:
        name, path = Path(path).stem, path.removeprefix("contracts/")
        asked[name] = path, given(name)
        for file, x in asked[name][1]["sources"].items():
            short = file.partition("/contracts/")[2]
            if not short or ".." in Path(short).parts:
                raise ValueError(f"{name}: a source with the name {file}")
            if texts.setdefault(short, x["content"]) != x["content"]:
                raise ValueError(f"{name}: another contract has another {short}")
    for short, text in texts.items():
        to = folder / "contracts" / short
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_text(text)
    if change:
        change(folder / "contracts")
    for name, (path, record) in asked.items():
        files = {file: {"content": (folder / "contracts" / file.partition("/contracts/")[2]).read_text()} for file in record["sources"]}
        (main,) = (file for file in files if file.endswith(f"/contracts/{path}"))
        # Of the settings only those are used that say what code comes out.
        settings = {k: record["settings"][k] for k in ("viaIR", "metadata", "optimizer", "evmVersion", "remappings", "libraries") if k in record["settings"]}
        settings["outputSelection"] = {main: {name: ["abi", "evm.deployedBytecode", "evm.methodIdentifiers"]}}
        source = json.dumps({"language": "Solidity", "sources": files, "settings": settings})
        said = json.loads(subprocess.run([str(SOLC), "--standard-json"], input=source, capture_output=True, text=True, check=True).stdout)
        if bad := [e["formattedMessage"] for e in said.get("errors", []) if e["severity"] == "error"]:
            raise ValueError("solc: " + bad[0][:2000])
        made = said["contracts"][main][name]
        out = folder / f"out/{name}.sol/{name}.json"
        out.parent.mkdir(parents=True)
        out.write_text(json.dumps({"abi": made["abi"], "deployedBytecode": made["evm"]["deployedBytecode"], "methodIdentifiers": made["evm"]["methodIdentifiers"]}))


def adapt(work):
    """Have Aave's scripts work on Spark's contracts."""
    original.build = build
    original.WRITTEN = [1, PROVIDER, POOL]
    # The token's proofs name the pool.
    original.PROOFS = work / "proofs"
    shutil.copytree(AAVE / "tokens/proofs", original.PROOFS)
    orders = original.PROOFS / "shared/Orders.antt"
    text, count = re.subn(r"^POOL = 0x\w+$", f"POOL = {POOL:#042x}", orders.read_text(), flags=re.M)
    if count != 1:
        raise ValueError("the proofs name the pool in another way")
    orders.write_text(text)
    rising.AT.update(of_pool.LIBRARIES)
    rising.RULE = Path(shutil.copytree(AAVE / "pool/rule", work / "rule"))
    certify.project(rising.RULE, "rising")
    certify.project(rights.RULE, "rights")
    # What a flash loan is given has one word more, `pool`, so free memory begins 32 bytes later.
    rising.FRAME.update({name: rising.FRAME[name] + 32 for name in ("flashLoan", "executeFlashLoan")})


def without_note(code):
    """The code without the compiler's note about the source at its end, which never runs."""
    return code[: -int.from_bytes(code[-2:], "big") - 2]


def take(folder, codes):
    """Put the deployed code in place of the compiled one, if they are the same but for the note."""
    for name, code in codes.items():
        made = bytes.fromhex((folder / f"{name}.hex").read_text())
        if len(made) != len(code) or without_note(made) != without_note(code):
            raise ValueError(f"{name}: the code isn't what the source compiles to")
        (folder / f"{name}.hex").write_text(code.hex() + "\n")
        print(f"{name}: the code is what the source compiles to{'' if made == code else ', but for the hash in the note at its end'}.", flush=True)


def prove(paths, folder, pool):
    codes = {path.stem: bytes.fromhex(path.read_text().strip().removeprefix("0x")) for path in paths}
    if unknown := codes.keys() - original.TOKENS.keys() - rising.FOLDERS.keys():
        raise ValueError(f"no contract has the name {', '.join(sorted(unknown))}")
    failed = False
    if tokens := {n: c for n, c in codes.items() if n in original.TOKENS}:
        original.compile_original(folder / "tokens")
        take(folder / "tokens", tokens)
        for name in tokens:
            for step in (original.prove, original.only_these):
                print(step(folder / "tokens", name), flush=True)
    if parts := {n: c for n, c in codes.items() if n in rising.FOLDERS}:
        named = rising.compiled(folder / "pool")
        take(folder / "pool", parts)
        for name in parts:
            for right, line in rising.prove(folder / "pool", named, name, pool):
                failed |= not right
                print(line, flush=True)
    return failed


def functions_of(folder):
    """The names of the tokens' functions, by their numbers."""
    made = {name: json.loads((folder / f"out/{name}.sol/{name}.json").read_text()) for name in original.TOKENS}
    return {name: {int(n, 16): x.split("(")[0] for x, n in m["methodIdentifiers"].items()} for name, m in made.items()}


def whose(paths, folder, pool, listed):
    """Whose shares a call of the pool may change, of all ten codes together."""
    codes = {path.stem: bytes.fromhex(path.read_text().strip().removeprefix("0x")) for path in paths}
    if codes.keys() != {*of_pool.CODES, *of_tokens.RIGHTS}:
        raise ValueError(f"this is about {', '.join([*of_pool.CODES, *of_tokens.RIGHTS])} together")
    tokens, pools = folder / "tokens", folder / "pool"
    original.compile_original(tokens)
    take(tokens, {name: codes[name] for name in of_tokens.RIGHTS})
    named = rising.compiled(pools)
    take(pools, {name: codes[name] for name in of_pool.CODES})
    # The exact proofs are in a folder of their own, for they and the lists' proofs both have a certificate.
    exact = folder / "exact"
    exact.mkdir()
    shutil.copy(tokens / "VariableDebtToken.hex", exact)
    print(original.prove(exact, "VariableDebtToken"), flush=True)
    for name, names in functions_of(tokens).items():
        print(of_tokens.Search(name, tokens, names, pool, of_tokens.RIGHTS[name]).prove(), flush=True)
    lists = of_pool.RIGHTS | of_pool.pools(named)
    for name in of_pool.CODES:
        print(of_pool.Search(name, pools, named[name], pool, lists).prove(), flush=True)
    _, lists = of_pool.join(pools, named, folder / "joined-pool")
    if listed:
        of_pool.told(lists)
    whole = of_tokens.join(tokens, exact / "VariableDebtToken", folder / "joined-pool", folder / "joined")
    certify.elaborate(whole)
    certify.judge(whole, "Lib", folder / "whole.core.antt")
    print("The pool, its libraries and its tokens together: both kernels accept `no-worse-in-shares`.", flush=True)
    return False


def one_function(name, functions, pool, change=None):
    """Have AnTT and both kernels judge the proof about these functions of a contract, whatever the search for it found wrong."""
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work).resolve() / "one"
        if name in of_tokens.RIGHTS:
            original.compile_original(folder, change)
            of, names, lists = of_tokens, functions_of(folder)[name], of_tokens.RIGHTS[name]
        else:
            named = rising.compiled(folder, change)
            of, names, lists = of_pool, named[name], of_pool.RIGHTS | of_pool.pools(named)
        try:
            found = of.Search(name, folder, names, pool, lists, only=functions, rounds=4)
        except rights.TooLong:
            # No way to cut the code makes up for a mistake, and some leave a leg that is too long. So take the first.
            shutil.rmtree(folder / name)
            found = of.Search(name, folder, names, pool, lists, only=functions, rounds=1)
        return found.judge()


def plant_whose(numbers, pool):
    """Refuse each of these mistakes in the function where it is, but none of these functions without one."""
    mistakes = [WHOSE_MISTAKES[n] for n in numbers] or WHOSE_MISTAKES
    for name in dict.fromkeys(m[1] for m in mistakes):
        functions = {m[2] for m in mistakes if m[1] == name}
        one_function(name, functions, pool)
        print(f"accepted: no mistake in {name}'s {', '.join(sorted(functions))}", flush=True)

    def attempt(mistake):
        _, name, function, file, old, new = mistake
        there = []
        try:
            one_function(name, {function}, pool, lambda source: there.append(refuse.replace(source / file, old, new)))
        except ValueError as e:
            if there != [[]]:
                return "missing"
            return f"refused, in {name}'s {function}" if f"`alone_{function}`" in str(e) else f"broken: {str(e)[-300:]}"
        return "accepted"

    return say(mistakes, attempt)


def plant(numbers, folder):
    """Refuse the tokens with each of these mistakes, but not without one."""
    original.compile_original(folder)
    for name in original.TOKENS:
        for step in (original.prove, original.only_these):
            step(folder, name)
    print("accepted: no mistake", flush=True)
    plain = {name: (folder / f"{name}.hex").read_text() for name in original.TOKENS}
    return say([TOKEN_MISTAKES[n] for n in numbers] or TOKEN_MISTAKES, lambda mistake: original.attempt(mistake, plain))


def say(mistakes, attempt):
    missed = False
    for mistake in mistakes:
        result = attempt(mistake)
        missed |= not result.startswith("refused")
        print(f"{result if result.startswith('refused') else result.upper()}: {mistake[0]}", flush=True)
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["prove", "whose", "plant", "plant-pool", "plant-whose"])
    parser.add_argument("which", nargs="*", metavar="CODE.hex or NUMBER")
    parser.add_argument("--keep", type=Path, help="keep the proofs in this new folder")
    parser.add_argument("--list", action="store_true", help="with `whose`, say in words what each function of the pool may do")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    if a.what in ("prove", "whose") and not a.which:
        parser.error("prove what code?")
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    start = time.time()
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        work = Path(t).resolve()
        try:
            adapt(work)
            if a.what == "plant":
                failed = plant(list(map(int, a.which)), work / "tokens")
            elif a.what == "plant-pool":
                failed = say([POOL_MISTAKES[int(n)] for n in a.which] or POOL_MISTAKES, lambda mistake: rising.attempt(mistake, pool))
            elif a.what == "plant-whose":
                failed = plant_whose(list(map(int, a.which)), pool)
            elif a.what == "whose":
                failed = whose([Path(x) for x in a.which], a.keep.resolve() if a.keep else work, pool, a.list)
            else:
                failed = prove([Path(x) for x in a.which], a.keep.resolve() if a.keep else work, pool)
        except ValueError as e:
            print(f"NOT PROVED: {e}")
            return True
    print(f"{time.time() - start:.0f} seconds")
    return failed


if __name__ == "__main__":
    # The terms are deep.
    sys.setrecursionlimit(10**6)
    threading.stack_size(512 << 20)
    came = []
    thread = threading.Thread(target=lambda: came.append(main()))
    thread.start()
    thread.join()
    sys.exit(came != [False])
