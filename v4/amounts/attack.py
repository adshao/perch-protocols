#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Where the proof of `amounts.py` fails with a planted mistake, look for calls that break the rule, as far as `amounts_rule.py`
can tell, and replay them, here and with Foundry. `original` is the one without a mistake, where nothing may be found.

V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/amounts/attack.py [original] [NUMBER...] [--keep FOLDER]

That nothing is found says nothing about whether the rule holds. Only a proof does."""

import argparse
import os
import sys
import tempfile
import threading
from pathlib import Path

import amounts  # noqa: F401  (it adds the folders to the path)
import settling

sys.path[:0] = [str(settling.PERCH / "lifter/witness"), str(settling.PERCH / "lifter")]
import planted  # noqa: E402
import replay  # noqa: E402
import search  # noqa: E402
from amounts_rule import SHAPES, Amounts  # noqa: E402
from solver import Solver  # noqa: E402

RULE = Amounts(amounts.CURRENCY, amounts.CLAIMS)
KNOWN = {0: 0x0123400000000000000000000000000000004321}
# What a call may be to, besides the one that is asked about.
LIGHT = ("unlock", "take", "settle", "settleFor", "mint", "burn", "clear", "transfer")


def look(n, folder, seconds):
    said, change = [], None
    if n != "original":
        _, _, file, old, new = planted.MISTAKES[int(n)]
        change = lambda source: said.append(settling.refuse.replace(source / file, old, new))  # noqa: E731
    code, names = settling.compiled(folder / f"build-{n}", change)
    if change and said != [[]]:
        raise ValueError(f"the text of mistake {n} isn't there")
    light, tests = {k: v for k, v in names.items() if v.split("(")[0] in LIGHT}, {}
    asked = ["mint", "burn", "clear", "transfer", "settleFor"] if n == "original" else [planted.MISTAKES[int(n)][0]]
    said = [f"{n}: {planted.MISTAKES[int(n)][1] if change else 'the original'}"]
    for name in asked:
        if name not in SHAPES:
            said.append(f"  {name}: this rule can't look at it")
            continue
        solver = Solver(os.environ.get("Z3", "z3"), seconds=8)
        try:
            report = search.look(name, code, light, RULE, solver, settling.ADDRESS, KNOWN, seconds, calls=2)
        finally:
            solver.stop()
        said += [f"  not confirmed when replayed: {x}" for x in report.refuted]
        if w := report.best:
            test = f"m{n}_{name}"
            tests[test] = w.scene.solidity(test)
            said.append(f"  {name}: the rule is broken after {w.calls} call{'s' * (w.calls > 1)}, from {w.start} ({w.seconds:.0f}s)")
            said += w.scene.story("    ")
        else:
            said.append(f"  {name}: none found, which proves nothing. Tried: {'; '.join(report.tried)}. Left out: {dict(report.left)}")
    return code.hex(), "\n".join(said), tests


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("numbers", nargs="*")
    parser.add_argument("--keep", type=Path, help="put the tests for Foundry in this new folder")
    parser.add_argument("--seconds", type=float, default=60, help="for each function")
    a = parser.parse_args()
    with tempfile.TemporaryDirectory() as t:
        numbers = a.numbers or ["original", *map(str, range(len(planted.MISTAKES)))]
        original, tests, bad = settling.compiled(Path(t) / "plain")[0].hex(), {}, False
        for n in numbers:
            wrong, said, some = look(n, Path(t), a.seconds)
            print(said, flush=True)
            bad |= n == "original" and bool(some)
            for name, text in some.items():
                tests[name], tests[f"{name}_control"] = text, text.replace(wrong, original).replace(name, f"{name}_control")
        came = replay.foundry((a.keep or Path(t) / "foundry").resolve(), tests) if tests else {}
        for name in sorted(x for x in tests if not x.endswith("_control")):
            print(f"Foundry, {name}: {came.get(name)}; the same calls of the original: {came.get(name + '_control')}", flush=True)
    return bad


if __name__ == "__main__":
    # The terms go deep.
    sys.setrecursionlimit(1_000_000)
    threading.stack_size(512 << 20)
    result = []
    thread = threading.Thread(target=lambda: result.append(main()))
    thread.start()
    thread.join()
    sys.exit(not result or bool(result[0]))
