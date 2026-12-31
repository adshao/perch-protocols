#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Where the proof of `settling.py` fails, look for calls that break the rule, and replay them.

V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/attack.py [NUMBER...] [--keep FOLDER]

It is done of the original with each mistake that `settling.py` plants, or with those of these numbers. `original` is the one
without a mistake, where nothing may be found. What is found is replayed twice: by `evm/lifter/reference.py`, and by Foundry, where
the same calls must not break the rule of the original. It needs `z3` and `forge`.

That nothing is found says nothing about whether the rule holds. Only a proof does.
"""

import argparse
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(HERE), str(PERCH / "lifter/witness"), str(PERCH / "lifter")]

import settling  # noqa: E402

import replay  # noqa: E402
import search  # noqa: E402
from settling_rule import Settling  # noqa: E402
from solver import Solver  # noqa: E402

RULE = Settling(settling.COUNT, settling.LOCK, settling.OTHERS)
# Those that only look can't break a rule about what is kept, and the pools' own functions need a pool and are too much for this.
VIEWS = ("extsload", "exttload", "supportsInterface", "balanceOf", "allowance", "isOperator", "owner", "protocolFeeController", "protocolFeesAccrued")
HEAVY = ("swap", "modifyLiquidity", "donate", "initialize")
# With this mistake `unlock` can never return, so no debt can be left either. The proof fails all the same.
HARMLESS = "14"
# Whom the constructor makes the owner, in the first word of storage.
KNOWN = {0: 0x0123400000000000000000000000000000004321}


def build(n, folder):
    """The bytecode with this mistake, and the names of its functions."""
    said, change = [], None
    if n != "original":
        _, _, file, old, new = settling.MISTAKES[int(n)]
        change = lambda source: said.append(settling.refuse.replace(source / file, old, new))  # noqa: E731
    code, names = settling.compiled(folder / f"build-{n}", change)
    if change and said != [[]]:
        raise ValueError(f"the text of mistake {n} isn't there")
    return code, names


def look(n, code, names, seconds):
    """What is said of this version, and tests for Foundry."""
    light = {k: v for k, v in names.items() if v.split("(")[0] not in VIEWS + HEAVY}
    asked = [settling.MISTAKES[int(n)][0]] if n != "original" else sorted({m[0] for m in settling.MISTAKES})
    said, tests = [f"{n}: {settling.MISTAKES[int(n)][1] if n != 'original' else 'the original'}"], {}
    for name in asked:
        solver = Solver(os.environ.get("Z3", "z3"))
        try:
            report = search.look(name, code, light, RULE, solver, settling.ADDRESS, KNOWN, seconds)
        finally:
            solver.stop()
        said += [f"  not confirmed when replayed: {x}" for x in report.refuted]
        if w := report.best:
            test = f"m{n}_{name}"
            tests[test] = w.scene.solidity(test)
            said.append(f"  {name}: the rule is broken {'when the transaction ends' if w.whole else 'by a call within a transaction, not shown at its end'}, after {w.calls} call{'s' * (w.calls > 1)}, from {w.start} ({w.seconds:.0f}s)")
            said += w.scene.story("    ")
        else:
            said.append(f"  {name}: none found, which proves nothing. Tried: {'; '.join(report.tried)}. Left out: {dict(report.left)}")
    return "\n".join(said), tests


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("numbers", nargs="*")
    parser.add_argument("--keep", type=Path, help="put the tests for Foundry in this folder")
    parser.add_argument("--seconds", type=float, default=300, help="for each function")
    parser.add_argument("--jobs", type=int, default=2)
    a = parser.parse_args()
    numbers = a.numbers or [str(n) for n in range(len(settling.MISTAKES))]
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        versions = list(dict.fromkeys(["original", *numbers]))
        built = dict(zip(versions, pool.map(lambda n: build(n, Path(t)), versions)))
        original, tests, bad = built["original"][0].hex(), {}, False
        for n, (said, some) in zip(numbers, pool.map(lambda n: look(n, *built[n], a.seconds), numbers)):
            print(said, flush=True)
            bad |= bool(some) != (n not in ("original", HARMLESS))
            for name, text in some.items():
                wrong = built[n][0].hex()
                if wrong not in text:
                    raise ValueError("the test isn't about this bytecode")
                tests[name], tests[f"{name}_control"] = text, text.replace(wrong, original).replace(name, f"{name}_control")
        came = replay.foundry((a.keep or Path(t) / "foundry").resolve(), tests) if tests else {}
        for name in sorted(x for x in tests if not x.endswith("_control")):
            here, there = (came.get(x, (None, "didn't run")) for x in (name, f"{name}_control"))
            right = here[0] is True and there == (False, "the rule isn't broken")
            print(f"Foundry, {name}: " + ("breaks the rule, and the same calls don't break the original's" if right else f"NOT AS EXPECTED: {here}, and of the original {there}"))
            bad |= not right
    return bad


if __name__ == "__main__":
    # The terms go deep.
    sys.setrecursionlimit(10**6)
    threading.stack_size(512 << 20)
    came = []
    thread = threading.Thread(target=lambda: came.append(main()))
    thread.start()
    thread.join()
    sys.exit(came != [False])
