#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prove Morpho's rules about money of the bytecode of Fira's USLLendingMarket on Ethereum, and what its liquidation after the end does.

FIRA=record.json python3 fira/market.py prove [--keep FOLDER]    the deployed bytecode
FIRA=record.json python3 fira/market.py plant [NUMBER...]        mistakes in the source, one at a time

FIRA names the verified source, see README.md. `source.py` compiles it with solc alone, and nothing of it is run."""

import argparse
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
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
# The proofs are those of morpho, with the modules in `proofs/src` here in place of its own.
MORPHO = HERE.parent / "morpho/proofs/src"
sys.path[:0] = [str(HERE), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]

import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import source  # noqa: E402

# The only function with a loop that isn't cut elsewhere. All others have their own theorem.
LOOPS = "extSloads(bytes32[])"
QUIET = """-- SPDX-License-Identifier: GPL-2.0-or-later
-- Made by `market.py`: calls to {loops}, to no function, and too short to name one.
{start}
mod _ {{Rest : Type 0}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (k : ℕ) (others : Kept_by k O) where
{lemmas}
  -- Such a call, unless it is to one of the functions that are left out, leaves every slot k as it was once it ends, if
  -- what others do in between leaves it too. Nothing is assumed of hashes.
  pub quiet : {but}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves k c o
  quiet = {whole}
"""


def write_quiet(code, names, out, pool, to):
    """Cut the runs of such calls at their loop, and write the proof that they change nothing."""
    opened = {n for n, name in names.items() if name != LOOPS}
    found = legs.Legs(out / "certificate", out / "legs", code, list(names), pool, rest=True, but=opened)
    if found.deep:
        raise ValueError(f"these can't be followed: {found.deep}")

    def rule(name, i):
        return f"silent-rule O C ord c w code table table-right closed posts{i} {found.fuel} k refl others {found.calls(name)} refl"

    parts = legs.by_calls(found, opened, lambda name, i: "", rule, "Leaves k c o")
    left_out = "".join(f"\n--   {n} is {names[n]}" for n in sorted(opened))
    start = legs.START.format(uses="from package.proofs.Silent use Kept_by, Leaves, silent-rule\n", open=left_out, functions=parts["functions"], before=parts["before"])
    to.write_text(QUIET.format(loops=LOOPS, start=start, lemmas=parts["lemmas"], but=parts["but"], whole=parts["whole"]))


def proofs(out):
    """Put the proofs together. Only Quiet is still missing."""
    shutil.copytree(MORPHO, out / "written/src")
    shutil.copytree(HERE / "proofs/src", out / "written/src", dirs_exist_ok=True)
    return out / "written"


def prove(code, names, out, pool):
    certify.certify(code, None, out / "certificate")
    folder = proofs(out)
    write_quiet(code, names, out, pool, folder / "src/Quiet.antt")
    return certify.prove(folder, out, "other")


def refusals(code, names, out, modules, pool):
    """Which theorems of these modules don't hold for this bytecode. This only elaborates them, and the kernels aren't asked."""
    certificate = out / "certificate"
    certify.library(certificate, "contract", certify.source(code, certify.spans(code), foreign=True))
    folder = proofs(out)
    if "Quiet" in modules:
        write_quiet(code, names, out, pool, folder / "src/Quiet.antt")
    certify.project(folder, "proofs", contract=certificate, **certify.reading(folder, out, "other"))

    def check(module):
        command = [certify.TOOLS / "antt", "check", "--step-limit", str(certify.STEPS), f"src/{module}.antt"]
        p = subprocess.run(command, cwd=folder, capture_output=True, text=True, env=os.environ | {"ANTT_CACHE_DIR": str(out / "cache")})
        if not p.returncode:
            return []
        said = p.stdout + p.stderr
        # Those that only rest on a failed one are left out. Only a mismatch is a refusal: a proof may also run into a limit.
        failed = re.findall(r"^\S*\.antt:\d+:\d+: (?!DependsOn|note|warning)(\w+): in `([^`]+)`", said, re.M)
        return [name if kind == "TypeMismatch" else f"{name} ({kind})" for kind, name in failed] or [f"{module}: {said[:300]}"]

    # The first one reads the contract, and the others find it in the cache.
    return [x for found in (check(modules[0]), *pool.map(check, modules[1:])) for x in found]


def plant(chosen, pool):
    """Refuse the source with each of these mistakes, but not without one."""
    missed, checked = False, sorted({m[0] for m in chosen})
    for modules, theorem, what, *change in [(checked, None, "no mistake"), *(([m[0]], *m[1:]) for m in chosen)]:
        start = time.time()
        with tempfile.TemporaryDirectory() as t:
            code, names = source.compiled(*change)
            said = list(dict.fromkeys(refusals(code, names, Path(t).resolve(), modules, pool)))
            right = theorem in said if change else not said and source.deployed(code)
        missed |= not right
        print(f"{'' if right else 'WRONG: '}{'refused by ' + ', '.join(said) if said else 'not refused by ' + ', '.join(modules)}: {what} ({time.time() - start:.0f} s)", flush=True)
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["prove", "plant"])
    parser.add_argument("numbers", type=int, nargs="*", metavar="NUMBER")
    parser.add_argument("--keep", type=Path, help="keep the proof in this new folder")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 600
    start = time.time()
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant([source.MISTAKES[n] for n in a.numbers] or source.MISTAKES, pool)
        code, names = source.compiled()
        if not source.deployed(code):
            print("The source doesn't compile to the code that is deployed.")
            return True
        print(f"The source compiles to all {len(code):,} bytes that are deployed.", flush=True)
        try:
            judged = prove(code, names, (a.keep or Path(t)).resolve(), pool)
        except ValueError as e:
            print(f"NOT PROVED: {e}")
            return True
    print(f"Both kernels accept the rules for all {len(names)} functions, in {', '.join(judged)}. {time.time() - start:.0f} seconds")
    return False


if __name__ == "__main__":
    # The terms are deep.
    sys.setrecursionlimit(10**6)
    threading.stack_size(512 << 20)
    came = []
    thread = threading.Thread(target=lambda: came.append(main()))
    thread.start()
    thread.join()
    sys.exit(came != [False])
