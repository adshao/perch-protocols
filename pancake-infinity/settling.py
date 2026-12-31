#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove that once PancakeSwap Infinity's Vault is locked no debt is open, of the bytecode on BNB Chain and Base.

INFINITY=path/to/infinity-core/src OPENZEPPELIN=path/to/openzeppelin-contracts/contracts \\
  python3 pancake-infinity/settling.py deployed CODE.hex [--only FUNCTION...] [--keep FOLDER] [--jobs N]
  python3 pancake-infinity/settling.py plant [NUMBER...]     plant mistakes in the source, and see that the search then refuses each

CODE.hex is what `cast code 0x238a358808379702088667322f80aC48bAd5e6c4` says. The source has to be that of the deployment, commit
3891d0c of infinity-core. It gives the names of the functions, and `plant` changes it. With `--only` the theorem leaves out calls
to all other functions, and says so.

The search is that of `v4/settling.py`, and the rule is in `rule/src`. Nothing of this has to be trusted, as both kernels check
the proof that comes out.
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("v4_settling", HERE.parent / "v4/settling.py")
v4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v4)

import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import refuse  # noqa: E402
from keccak import keccak  # noqa: E402
from score import functions  # noqa: E402

SETTINGS = """[profile.default]
src = "src"
libs = []
solc = "0.8.26"
evm_version = "cancun"
via_ir = true
optimizer = true
optimizer_runs = 25666
bytecode_hash = "none"
ffi = false
remappings = ["@openzeppelin/=oz/"]
"""


def slot(name):
    return int.from_bytes(keccak(name.encode()), "big") - 1


# The words of transient storage that aren't debts. The name of the counter is misspelt in the original too.
COUNT, LOCK = slot("SETTLEMENT_UNSETTLEMENTD_DELTAS_COUNT"), slot("SETTLEMENT_LOCKER")
OTHERS = [slot("reserveType"), slot("reserveAmount")]
v4.RULE = HERE / "rule"
# Nobody can call from the address zero.
v4.ASSUMED, v4.NAMED = "(someone : C.caller ≡ 0 → ⊥) ", "someone "
v4.DESK = f"record {{ count = {COUNT}; lock = {LOCK}; bits = 160; others = {legs.written(OTHERS)}[] }}"

VAULT, GUARD = "Vault.sol", "libraries/SettlementGuard.sol"
ASKS = "        if (SettlementGuard.getUnsettledDeltasCount() != 0) revert CurrencyNotSettled();\n"
CALLS = "        result = ILockCallback(msg.sender).lockAcquired(data);\n"
SAYS = "        /// @notice the caller can do anything in this callback as long as all deltas are offset after this\n"
# In which function a mistake has to be found, what is wrong, in which file, what that says, and what it says instead.
MISTAKES = [
    ("lock", "lock doesn't ask whether all is settled", VAULT, ASKS, ""),
    ("lock", "lock lets one debt stay", VAULT, "getUnsettledDeltasCount() != 0", "getUnsettledDeltasCount() > 1"),
    ("lock", "lock asks before the callback", VAULT, CALLS + SAYS + ASKS, ASKS + CALLS),
    ("lock", "lock can be called in the middle of another", GUARD, "if (currentLocker != address(0) && newLocker != address(0)) revert IVault.LockerAlreadySet(currentLocker);", ""),
    ("lock", "lock leaves the contract unlocked", VAULT, "        SettlementGuard.setLocker(address(0));\n", ""),
    ("take", "take works while locked", VAULT, "function take(Currency currency, address to, uint256 amount) external override isLocked", "function take(Currency currency, address to, uint256 amount) external override"),
    ("settleFor", "settleFor works while locked", VAULT, "function settleFor(address recipient) external payable override isLocked", "function settleFor(address recipient) external payable override"),
    ("take", "a new debt isn't counted", GUARD, "add(tload(UNSETTLED_DELTAS_COUNT), 1)", "tload(UNSETTLED_DELTAS_COUNT)"),
    ("burn", "a closed debt is still counted", GUARD, "sub(tload(UNSETTLED_DELTAS_COUNT), 1)", "tload(UNSETTLED_DELTAS_COUNT)"),
    ("mint", "each change of a debt is counted", GUARD, "} else if (currentDelta == 0) {", "} else {"),
    ("settle", "a change of nothing is counted", GUARD, "        if (newlyAddedDelta == 0) return;\n", ""),
    ("take", "the counter goes down by two", GUARD, "sub(tload(UNSETTLED_DELTAS_COUNT), 1)", "sub(tload(UNSETTLED_DELTAS_COUNT), 2)"),
    ("mint", "a debt is written twice, and counted once", GUARD, "            tstore(elementSlot, nextDelta)\n", "            tstore(elementSlot, nextDelta)\n            tstore(add(elementSlot, 1), nextDelta)\n"),
    ("sync", "sync writes to the lock", "libraries/VaultReserve.sol", "0x52a1be34b47478d7c75e2b6c3eea1e05dcb8dbb8c6a42c6482d0dca0df53cb27;", "0xedda7c051899c54dd66eaf5e13c031326ab4729812a579bed198ab93fd313d70;"),
]  # fmt: skip


def compiled(folder, change=None):
    """Compile the source in this new folder, after this change of it."""
    folder.mkdir(parents=True)
    shutil.copytree(v4.there("INFINITY"), folder / "src")
    shutil.copytree(v4.there("OPENZEPPELIN"), folder / "oz/contracts")
    (folder / "foundry.toml").write_text(SETTINGS)
    if change:
        change(folder / "src")
    environment = os.environ | {"FOUNDRY_DISABLE_NIGHTLY_WARNING": "1"}
    made = subprocess.run(["forge", "build", "--offline", "src/Vault.sol"], cwd=folder, env=environment, capture_output=True, text=True)
    if made.returncode:
        raise ValueError((made.stdout + made.stderr)[-3000:])
    built = json.loads((folder / "out/Vault.sol/Vault.json").read_text())
    if built["deployedBytecode"].get("immutableReferences"):
        raise ValueError("the Vault has immutables now")
    return bytes.fromhex(built["deployedBytecode"]["object"].removeprefix("0x")), {n: signature for signature, n, _ in functions(built["abi"])}


def search(name, code, names, out, pool, rounds=v4.ROUNDS, only=None):
    """What `v4/settling.py` finds, but calls to no function are always looked at, so that a theorem about some functions can
    leave out the others by name."""
    real = legs.Legs
    legs.Legs = lambda *a, **k: real(*a, **(k | {"rest": True}))
    try:
        found = v4.Search(name, code, names, out, pool, rounds=rounds, only=only)
    finally:
        legs.Legs = real
    found.open = {n for n in names if only and names[n].split("(")[0] not in only}
    return found


def attempt(mistake, pool):
    only, _, file, old, new = mistake
    with tempfile.TemporaryDirectory() as work:
        folder, said = Path(work) / "source", []
        try:
            code, names = compiled(folder, lambda source: said.append(refuse.replace(source / file, old, new)))
        except ValueError as e:
            return f"compile: {str(e)[-300:]}"
        if said != [[]]:
            return "missing"
        try:
            found = search("Vault", code, names, folder / "proof", pool, rounds=3, only={only})
        except ValueError as e:
            return f"broken: {str(e)[-300:]}"
        return f"refused, as {found.refusal().splitlines()[0]}" if found.wrong else f"not noticed in {only}"


def plant(numbers, pool):
    mistakes = [MISTAKES[int(n)] for n in numbers] or MISTAKES
    with tempfile.TemporaryDirectory() as work:
        code, names = compiled(Path(work) / "source")
        if (found := search("Vault", code, names, Path(work) / "proof", pool, rounds=3, only={m[0] for m in mistakes})).wrong:
            print(f"REFUSED WITHOUT A MISTAKE: {found.refusal()}")
            return True
    missed = 0
    for mistake in mistakes:
        result = attempt(mistake, pool)
        missed += not result.startswith("refused")
        print(f"{result if result.startswith('refused') else result.upper()}: {mistake[1]}", flush=True)
    return missed > 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["deployed", "plant"])
    parser.add_argument("more", nargs="*", metavar="CODE.hex or NUMBER")
    parser.add_argument("--only", nargs="+", help="prove it only of calls to these functions, and of those to none")
    parser.add_argument("--keep", type=Path, help="put everything in this new folder")
    parser.add_argument("--jobs", type=int, default=2)
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 3600
    certify.project(v4.RULE, "settling")
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant(a.more, pool)
        folder = (a.keep or Path(t)).resolve()
        try:
            code = bytes.fromhex(Path(a.more[0]).read_text().strip().removeprefix("0x"))
            source, names = compiled(folder / "source")
            print("The bytecode is what the source compiles to." if source == code else "THE BYTECODE ISN'T WHAT THE SOURCE COMPILES TO. Only the names of its functions are from there.", flush=True)
            found = search("Vault", code, names, folder / "proof", pool, only=set(a.only or ()) or None)
            print({names.get(k[-1], k[-1]): sum(x[-1] == k[-1] for x in found.legs.found) for k in found.legs.found if k[0] == "call"}, flush=True)
            print({f"{names.get(k[-1], k[-1])} {k[0]}": m for k, m in found.mode.items() if m != "as_before"}, flush=True)
            said = found.prove()
            print(said if not found.open else f"Only for calls to {', '.join(sorted(a.only))} and to none: {said}", flush=True)
        except ValueError as e:
            print(f"NOT PROVED: {e}", flush=True)
            return True
    return False


if __name__ == "__main__":
    sys.setrecursionlimit(10**6)
    threading.stack_size(512 << 20)
    came = []
    thread = threading.Thread(target=lambda: came.append(main()))
    thread.start()
    thread.join()
    sys.exit(came != [False])
