#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prove Morpho's rules about money of the bytecode of Lista's Moolah on BNB Chain.

LISTA=FOLDER python3 lista/moolah.py prove Moolah.hex PriceLib.hex [--keep FOLDER]    the deployed bytecode
LISTA=FOLDER python3 lista/moolah.py plant [NUMBER...]                                mistakes in the source, one at a time

Each file of code has the name of its contract. LISTA names a folder with the verified source of each, such as Moolah.json, see
README.md. `source.py` compiles it with solc alone, and nothing of it is run."""

import argparse
import itertools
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
# The proofs are those of morpho, with the modules in `proofs/src` here in place of its own. One more is Fira's.
MORPHO, SILENT = HERE.parent / "morpho/proofs/src", HERE.parent / "fira/proofs/src/Silent.antt"
sys.path[:0] = [str(HERE), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]

import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import source  # noqa: E402

# Some cases of a liquidation take more than the usual limit.
certify.STEPS = 1_600_000_000
# The functions that return a list. All others of Moolah have their own theorem, but for `batchToggleLiquidationWhitelist`.
LISTS = ("getWhiteList", "getLiquidationWhitelist", "getRoleMembers")
QUIET = """-- SPDX-License-Identifier: GPL-2.0-or-later
-- Made by `moolah.py`: calls to {what}, to no function, and too short to name one.
{start}
mod _ {{Rest : Type 0}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (k : ℕ) (others : Kept_by k O) where
{lemmas}
  -- Such a call, unless it is to one of the functions that are left out, leaves every slot k as it was once it ends, if
  -- what others do in between leaves it too. Nothing is assumed of hashes.
  pub quiet : {but}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves k c o
  quiet = {whole}
"""
CASE = """-- SPDX-License-Identifier: GPL-2.0-or-later
-- Made by `moolah.py`: one case of a liquidation, see Cases.
from package.proofs.Cases use liquidate_in
from package.proofs.Rules use Right_if_unhealthy, TO_LIQUIDATE
from std.Bool use {used}
from std.Path use refl

pub {name} : Right_if_unhealthy TO_LIQUIDATE 164 (liquidate_in (record {{ listed = {listed}; seizes = {seizes}; calls_back = {calls_back}; later = {later} }}))
unfolding lifter.World.binary lifter.World.unary
{name} = (refl, refl)
"""


def write_quiet(code, names, what, out, pool, to):
    """Cut the runs of calls to `what` at their loops, and write the proof that they change nothing. No other function is in it."""
    opened = {n for n, name in names.items() if name.partition("(")[0] not in what}
    found = legs.Legs(out / "certificate", out / "legs", code, list(names), pool, rest=True, but=opened)
    if found.deep:
        raise ValueError(f"these can't be followed: {found.deep}")

    def rule(name, i):
        return f"silent-rule O C ord c w code table table-right closed posts{i} {found.fuel} k refl others {found.calls(name)} refl"

    parts = legs.by_calls(found, opened, lambda name, i: "", rule, "Leaves k c o")
    left_out = "".join(f"\n--   {n} is {names[n]}" for n in sorted(opened))
    start = legs.START.format(uses="from package.proofs.Silent use Kept_by, Leaves, silent-rule\n", open=left_out, functions=parts["functions"], before=parts["before"])
    to.write_text(QUIET.format(what=", ".join(what), start=start, lemmas=parts["lemmas"], but=parts["but"], whole=parts["whole"]))


def write_library(to, modules):
    lines = "".join(f"pub mod {name}\n" for name in modules)
    (to / "Lib.antt").write_text(f"-- SPDX-License-Identifier: GPL-2.0-or-later\n-- Made by `moolah.py`: all proofs about this bytecode.\n{lines}")


def proofs(out):
    """Put the proofs together. Only Quiet is still missing."""
    to = out / "written/src"
    shutil.copytree(HERE / "proofs/src", to)
    for path in (*MORPHO.glob("*.antt"), SILENT):
        if not (to / path.name).exists():
            shutil.copy(path, to)
    for later, *bits in itertools.product(("false", "true"), repeat=4):
        listed, seizes, calls_back = bits
        digits = "".join(str(int(x == "true")) for x in bits)
        letter, name = ("S", f"case-{digits}-same") if later == "false" else ("L", f"case-{digits}-later")
        used = ", ".join(sorted({later, *bits}))
        text = CASE.format(used=used, name=name, listed=listed, seizes=seizes, calls_back=calls_back, later=later)
        (to / f"Liquidating{letter}{digits}.antt").write_text(text)
    write_library(to, sorted({path.stem for path in to.glob("*.antt")} - {"Lib"} | {"Quiet"}))
    return to.parent


def prove(name, code, names, out, pool):
    certify.certify(code, None, out / "certificate")
    if name == "Moolah":
        folder = proofs(out)
        write_quiet(code, names, LISTS, out, pool, folder / "src/Quiet.antt")
    else:
        folder = out / "written"
        (folder / "src").mkdir(parents=True)
        shutil.copy(SILENT, folder / "src")
        write_quiet(code, names, [x.partition("(")[0] for x in names.values()], out, pool, folder / "src/Quiet.antt")
        write_library(folder / "src", ["Silent", "Quiet"])
    return certify.prove(folder, out, "other")


def say_each(running):
    """Run the two kernels one after the other, and print what each takes: a liquidation takes them long."""
    kernel = certify.kernel

    def both(name, path, steps):
        said = ""
        for one in ("new", "proved"):
            with running:
                start = time.time()
                p = kernel(one, path, steps)
            said += p.stdout + p.stderr
            right = not p.returncode and {f"kernel: {one}", "passed"} <= set((p.stdout + p.stderr).splitlines())
            print(f"  {path.name.partition('.')[0]}, {path.stat().st_size:,} bytes: the kernel `{one}` {'accepts' if right else 'REFUSES'} it, {time.time() - start:.0f} s", flush=True)
            if not right:
                return subprocess.CompletedProcess(p.args, 1, said, "")
        return subprocess.CompletedProcess([], 0, said, "")

    certify.kernel = both


def refusals(code, plain, out, modules, pool):
    """Which theorems of these modules don't hold for this bytecode. This only elaborates them, and the kernels aren't asked."""
    certificate = out / "certificate"
    certify.library(certificate, "contract", certify.source(code, certify.spans(code), foreign=True))
    folder = proofs(out)
    for path in (folder / "src").glob("*.antt"):
        path.write_text(source.moved(path.read_text(), plain, code))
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
    missed, checked, (plain, _) = False, sorted({m[0] for m in chosen}), source.compiled()
    for modules, theorem, what, *change in [(checked, None, "no mistake"), *(([m[0]], *m[1:]) for m in chosen)]:
        start = time.time()
        with tempfile.TemporaryDirectory() as t:
            code = source.compiled("Moolah", *change)[0]
            said = list(dict.fromkeys(refusals(code, plain, Path(t).resolve(), modules, pool)))
        right = theorem in said if change else not said
        missed |= not right
        print(f"{'' if right else 'WRONG: '}{'refused by ' + ', '.join(said) if said else 'not refused by ' + ', '.join(modules)}: {what} ({time.time() - start:.0f} s)", flush=True)
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["prove", "plant"])
    parser.add_argument("which", nargs="*", metavar="CODE.hex or NUMBER")
    parser.add_argument("--keep", type=Path, help="keep the proofs in this new folder")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    if a.what == "prove" and not a.which:
        parser.error("prove what code?")
    explain.STEPS, explain.SECONDS = 400_000_000, 600
    say_each(threading.Semaphore(a.jobs))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant([source.MISTAKES[int(n)] for n in a.which] or source.MISTAKES, pool)
        try:
            for path in map(Path, a.which):
                start, name = time.time(), path.stem
                if name not in source.FILES:
                    raise ValueError(f"no contract has the name {name}")
                code, (made, names) = bytes.fromhex(path.read_text().strip().removeprefix("0x")), source.compiled(name)
                if len(code) != len(made) or source.without_note(code) != source.without_note(made):
                    raise ValueError(f"{name}: the code isn't what the source compiles to")
                print(f"{name}: all {len(code):,} bytes are what the source compiles to, but for the note at the end.", flush=True)
                judged = prove(name, code, names, (a.keep or Path(t)).resolve() / name, pool)
                print(f"{name}: both kernels accept all proofs, in {', '.join(judged)}. {time.time() - start:.0f} seconds", flush=True)
        except ValueError as e:
            print(f"NOT PROVED: {e}")
            return True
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
