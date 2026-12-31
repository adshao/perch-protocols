#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prove rules about money of the bytecode of a pool of PancakeSwap v3 on BSC.

PANCAKE=record.json python3 pancake-v3/pool.py prove [--keep FOLDER]    the deployed bytecode
PANCAKE=record.json python3 pancake-v3/pool.py plant [NUMBER...]        mistakes in the source, one at a time

PANCAKE names the verified source, see README.md. `source.py` compiles it with solc alone, and nothing of it is run."""

import argparse
import difflib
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
# The proofs are those of Uniswap v3's pool, with the modules in `proofs` here in place of its own.
UNISWAP = HERE.parent / "uniswap-v3/pool/proofs"
sys.path[:0] = [str(HERE), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]

import certify  # noqa: E402
import source  # noqa: E402


# Whether the runs of `swap` still go from post to post, and write to no hash that isn't listed, without the rest of what the
# theorem says of them. If they don't, a refusal of a mistake there might only say that the posts or the list are of other code.
FREE = """from Prim.Native.Nat use zero
from contract use table
from lifter.Cases use Step, call, judge_all, ordered
from lifter.Kept use facts_of, far_data
from lifter.Legs use Checks, arrives, first_leg, legs_right
from lifter.Terms use Data, Exp
from lifter.Walk use SChain, Tree
from package.proofs.Laps use posts
from package.proofs.Steps use known
from package.proofs.Swap use FUEL, SWAPPING
from std.Bool use Bool, true, ◌&&◌
from std.List use List, [], ◌∷◌
from std.Path use refl, ◌≡◌
abbrev all_known : List Data → Bool
all_known [] = true
all_known (d ∷ ds) = known d && all_known ds
abbrev keys_known : List (Exp × Exp) → Bool
keys_known [] = true
keys_known (w ∷ ws) = all_known (far_data w.0) && keys_known ws
abbrev tied : List Step → SChain → Bool
tied [] s = keys_known s.stored
tied (call i q t ∷ p) s = keys_known s.stored && tied p t
tied (_ ∷ p) s = tied p s
abbrev free : Checks
free = record { ends = λ i p x. true; leaves = λ i j p xs s. tied p s.chain }
free-legs : legs_right posts table FUEL free 0 posts ≡ true
unfolding lifter.World.binary lifter.World.unary lifter.World.power
free-legs = refl
free-begins : (let t : Tree = first_leg posts table FUEL (facts_of SWAPPING) in ordered 0 t && judge_all true (free.ends 0) (arrives posts (free.leaves 0)) [] t) ≡ true
unfolding lifter.World.binary lifter.World.unary lifter.World.power
free-begins = refl
"""
# What each theorem that a mistake breaks checks. For the source with the mistake this has to be `false`, which is proved too: a
# refusal alone may also come from a limit.
JUDGE = "lifter.Cases.judge {} [] (reading.tree {})"
CHECKS = {
    "set-right": JUDGE.format("(sets (calling SET))", "(calling SET)"),
    "names-right": JUDGE.format("names_pool", "(calling SET_LM_POOL)"),
    "collect-right": JUDGE.format("(λ p e. settles (calling COLLECT) FEES but_one p e && by_owner p e)", "(calling COLLECT)"),
    "is_right": JUDGE.format("lends", "KNOWN"),
    "legs": "legs_right posts table FUEL checks 0 posts",
    "begins": "(let t : Tree = first_leg posts table FUEL (facts_of SWAPPING) in ordered 0 t && judge_all true (checks.ends 0) (arrives posts (checks.leaves 0)) [] t)",
}
WRONG = """
wrong : {} ≡ false
unfolding lifter.World.binary lifter.World.unary lifter.World.power
wrong = refl
"""


def shape(block):
    """A block without the places that it names, since a mistake moves them."""
    return tuple(("push", 2) if i[:2] == ("push", 2) else i for i in block.code)


def moved(code, whole):
    """Where the blocks of the deployed code are in this one, as far as they still are there."""
    old, new = certify.spans(whole), certify.spans(code)
    same = difflib.SequenceMatcher(None, [shape(b) for b in old], [shape(b) for b in new], autojunk=False)
    return {old[i + k].at: new[j + k].at for i, j, n in same.get_matching_blocks() for k in range(n)}


def proofs(out, code, whole):
    """Put the proofs together. The places in `Laps.antt` are those of the deployed code."""
    folder = out / "written"
    for part in ("src", "loops"):
        shutil.copytree(UNISWAP / part, folder / part)
        shutil.copytree(HERE / "proofs" / part, folder / part, dirs_exist_ok=True)
    if code != whole:
        at, laps = moved(code, whole), folder / "src/Laps.antt"
        to = lambda m: m[1] + str(at.get(int(m[2]), int(m[2])))  # noqa: E731
        laps.write_text(re.sub(r"(\bpost |some \(num )(\d+)", to, laps.read_text()))
    return folder


def prove(code, out):
    certify.certify(code, None, out / "certificate")
    return certify.prove(proofs(out, code, code), out, "other")


def refusals(code, whole, out, modules, theorem, pool):
    """Which theorems of these modules don't hold for this bytecode. This only elaborates them, and the kernels aren't asked."""
    certificate = out / "certificate"
    certify.library(certificate, "contract", certify.source(code, certify.spans(code), foreign=True))
    folder = proofs(out, code, whole)
    if theorem:
        with (folder / f"src/{modules[0]}.antt").open("a") as f:
            f.write(WRONG.format(CHECKS[theorem]))
    if "Swap" in modules:
        (folder / "src/Free.antt").write_text(FREE)
        (folder / "src/Lib.antt").write_text((folder / "src/Lib.antt").read_text() + "pub mod Free\n")
        modules = [*modules, "Free"]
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
    """Refuse the source with each of these mistakes, but not without one, nor with a change that is none."""
    missed, whole = False, source.compiled()[0]
    checked = sorted({m[0] for m in chosen})
    for modules, theorem, what, *change in [(checked, None, "no mistake"), *(([m[0]], *m[1:]) for m in chosen)]:
        start = time.time()
        with tempfile.TemporaryDirectory() as t:
            code, address = source.compiled(*change)
            said = list(dict.fromkeys(refusals(code, whole, Path(t).resolve(), modules, theorem, pool)))
            right = theorem in said and not any(s.startswith(("free", "wrong")) for s in said) if theorem else not said and (change or source.deployed(code, address))
        missed |= not right
        print(f"{'' if right else 'WRONG: '}{'refused by ' + ', '.join(said) if said else 'not refused by ' + ', '.join(modules)}: {what} ({time.time() - start:.0f} s)", flush=True)
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["prove", "plant"])
    parser.add_argument("numbers", type=int, nargs="*", metavar="NUMBER")
    parser.add_argument("--keep", type=Path, help="keep the proof in this new folder")
    parser.add_argument("--jobs", type=int, default=2)
    a = parser.parse_args()
    start = time.time()
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant([source.MISTAKES[n] for n in a.numbers] or source.MISTAKES, pool)
        code, address = source.compiled()
        if not source.deployed(code, address):
            print("The source doesn't compile to the code that is deployed.")
            return True
        print(f"The source compiles to all {len(code):,} bytes that are deployed, and gives the address {address:#x}.", flush=True)
        try:
            judged = prove(code, (a.keep or Path(t)).resolve())
        except ValueError as e:
            print(f"NOT PROVED: {e}")
            return True
    print(f"Both kernels accept the rules, in {', '.join(judged)}. {time.time() - start:.0f} seconds")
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
