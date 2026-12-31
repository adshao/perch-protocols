#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove that what a share of a deposit and a share of a debt are worth never falls, of the bytecode of the pool of Aave v3 and
of its seven libraries, as Solidity makes it, or of the pool in Rattle and its four parts.

AAVE=path/to/aave-v3-core python3 aave-v3/pool/rising.py original [CONTRACT...] [--keep FOLDER]
python3 aave-v3/pool/rising.py ours [CONTRACT...] [--keep FOLDER]
AAVE=path/to/aave-v3-core python3 aave-v3/pool/rising.py plant [NUMBER...]    plant mistakes in the original, one at a
                                                                                  time, and see that the proofs then fail

The rule is in `rule/src/Rising.antt`. What the contracts store behind an entry is known only by looking at whole legs of a
run, and what a leg may rest on has to be so wherever a run comes to where it begins. This script finds that: it asks AnTT what
is wrong with each leg, and where a word that was read earlier would help, it asks for it at the post where the leg begins,
until nothing more helps. If something is wrong then, there is no proof. It also lists the data whose hashes the proof compares
with the word's place, and the calls that the contract makes. Nothing of this has to be trusted, as both kernels check the proof
that comes out.
"""

import argparse
import collections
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
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[2] / "perch/evm").resolve()
sys.path[:0] = [str(HERE.parent), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]

import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import original  # noqa: E402
import refuse  # noqa: E402
from legs import written  # noqa: E402
from score import functions  # noqa: E402

RULE = HERE / "rule"
FOLDERS = {"Pool": "pool"} | dict.fromkeys(
    ("BorrowLogic", "BridgeLogic", "EModeLogic", "FlashLoanLogic", "LiquidationLogic", "PoolLogic", "SupplyLogic"),
    "libraries/logic",
)
LIBRARIES = [name for name in FOLDERS if name != "Pool"]
# Addresses that nobody has, for the libraries.
AT = {name: 0x1000000000000000000000000000000000000001 + i for i, name in enumerate(LIBRARIES)}
# The parts of our own contract. They run its input, so nothing is asked of what they are given.
OURS = "ILendingPool"
PARTS = {f"{OURS}{x}": 0x2000000000000000000000000000000000000001 + i for i, x in enumerate(("Supplying", "Borrowing", "Flashing", "Liquidating"))}
# The pool's mappings, and how far behind an entry of the first the two indexes are.
RESERVES, USERS, LIST, CATEGORIES, CATEGORY_OF = 52, 53, 54, 55, 56
WORDS = {1: "a share of a deposit", 2: "a share of a debt"}
# What the first words are that the functions of the libraries are given: numbers, or where an entry of the first mapping is
# (True) or of another one (False). The pool is proved to give them these, and they are proved to keep to the rule if so.
GIVEN = {
    "executeSupply": [RESERVES, LIST, False],
    "executeWithdraw": [RESERVES, LIST, CATEGORIES, False],
    "executeFinalizeTransfer": [RESERVES, LIST, CATEGORIES, USERS],
    "executeUseReserveAsCollateral": [RESERVES, LIST, CATEGORIES, False],
    "executeBorrow": [RESERVES, LIST, CATEGORIES, False],
    "executeRepay": [RESERVES, LIST, False],
    "executeRebalanceStableBorrowRate": [True],
    "executeSwapBorrowRateMode": [True, False],
    "executeMintUnbacked": [RESERVES, LIST, False],
    "executeBackUnbacked": [True],
    "executeSetUserEMode": [RESERVES, LIST, CATEGORIES, CATEGORY_OF, False],
    "executeFlashLoan": [RESERVES, LIST, CATEGORIES, False],
    "executeFlashLoanSimple": [True],
    "executeLiquidationCall": [RESERVES, LIST, USERS, CATEGORIES],
    "executeGetUserAccountData": [RESERVES, LIST, CATEGORIES],
    "executeMintToTreasury": [RESERVES],
    "executeResetIsolationModeTotalDebt": [RESERVES],
    "executeRescueTokens": [],
}
# The configurator lists an asset and takes one off the list, which begins the indexes and ends them. It also writes the name
# of a category, which may have any length: the proof would have to say how long it is at most.
LEFT_OUT = {"initReserve", "dropReserve", "configureEModeCategory", "executeInitReserve", "executeDropReserve"}
# What a post may say of each word on the stack, in the middle of working out what an index has grown by: that it is one with
# something, and that it can be added to one, or to the next word, without going over, as Solidity asks before it adds them.
GROWN = [
    f"duo 16 ({{0}}) (num {10**27})",
    f"duo 17 ({{0}}) (num {2**256 - 1 - 10**27})",
    f"duo 17 (num {10**27}) (uno 25 ({{0}}))",
    "duo 17 ({0}) (uno 25 ({1}))",
]
# Functions that copy lists or bytes, so that memory begins at a place that no number says. There a post may also say that a
# word is a place in memory, which is neither among the first 96 bytes nor behind 2^65.
PLACES = ["duo 16 ({0}) (num 96)", f"duo 17 ({{0}}) (num {2**65 - 1})", f"duo 17 ({{0}}) (num {2**64 - 1})"]
# Loops that write a list count their rounds in the topmost word, which is less than the list's length, and move a place on by
# one word each time. How far such a place can be is said in steps, one for each list behind another.
COUNTED = [*(f"duo 17 (got {j}) (num {2**33})" for j in range(3, 34)), f"duo 17 (got 2) (num {2**42})"]
for far in (2**64 + step * 2**50 for step in range(6)):
    COUNTED += [f"duo 17 (got {j}) (num {far})" for j in range(2, 13)]
    COUNTED += [f"duo 17 (got {j}) (duo 1 (num {far}) (duo 2 (num 32) (got 2)))" for j in range(3, 10)]
# The instructions that write to memory, from a place on top of the stack on.
WRITES = {0x37, 0x39, 0x3E, 0x52, 0x53, 0x5E}
MOVING = {"flashLoan", "flashLoanSimple", "mintToTreasury", "executeFlashLoan", "executeFlashLoanSimple", "executeMintToTreasury"}
DEPTH = 28
# Where they put together a call to a library: what function it is to, and its first words.
CALLS_WITH = {"flashLoan": "executeFlashLoan", "flashLoanSimple": "executeFlashLoanSimple", "mintToTreasury": "executeMintToTreasury"}
CALLED = [(4, "reply 0 64", 0), *((32, "reply 0 64", 4 + 32 * i) for i in range(4))]
# Which words of the call say where a list begins or bytes do, for functions that copy these one after another, and where memory
# says where the copies are. How long one is can be read from the copy, which is as long as what came with the call.
COPIED = {"flashLoan": ((36, 68, 100), (164,), (160, 192, 224, 288)), "executeFlashLoan": ((), (), (288,))}
# Behind what number free memory begins in functions with much at places that are numbers, so that nothing new is written there.
FRAME = {"flashLoan": 576, "executeFlashLoan": 576, "executeLiquidationCall": 2848}
# Words of memory that stay the same number all along: where the debt's asset is kept while it is worked on.
HOLDS = {"executeLiquidationCall": {768: 2144}}
# Where what they work with is a record in memory, somewhere on the stack: how far behind its begin it says where a list is, and
# how far behind it that list is. It holds what each loan costs, one word for each, which makes it no longer than gas can pay for.
RECORD = {"executeFlashLoan": (128, 224)}
# How much such a record takes with the list's length, and the one in which an asset is worked on: free memory begins behind
# them. The bytes that the loan passes on take one word at least.
LONG, SHORTEST = (256, 640), 32
# Which words of the stack say where they write, in the loops that put the call to the borrower together, and which say where
# these bytes are.
WRITTEN_AT, BYTES_AT = ("got 5", "got 6", "got 8"), ("got 9", "got 10", "got 13", "got 14")
# How often to cut the runs of a function anew before giving up.
ROUNDS = 12

RESERVE, MATHS, LOGIC = (f"protocol/libraries/{x}.sol" for x in ("logic/ReserveLogic", "math/MathUtils", "logic/PoolLogic"))
# What is wrong, in which library that has to be found, whether of deposits (1) or debts (2), in which file, what it says, and
# what it says instead.
MISTAKES = [
    ("interest is taken from deposits", "BridgeLogic", 1, MATHS, "return WadRayMath.RAY + result;", "return WadRayMath.RAY - result;"),
    ("a deposit becomes its interest alone", "BridgeLogic", 1, MATHS, "return WadRayMath.RAY + result;", "return result;"),
    ("a deposit's new worth comes from the rate", "BridgeLogic", 1, RESERVE, "cumulatedLiquidityInterest.rayMul(\n        reserveCache.currLiquidityIndex\n", "cumulatedLiquidityInterest.rayMul(\n        reserveCache.currLiquidityRate\n"),
    ("a deposit is divided by what it grew by", "BridgeLogic", 1, RESERVE, "cumulatedLiquidityInterest.rayMul(\n", "cumulatedLiquidityInterest.rayDiv(\n"),
    ("a loss is taken from all deposits", "BridgeLogic", 1, RESERVE, "(amount.wadToRay().rayDiv(totalLiquidity.wadToRay()) + WadRayMath.RAY).rayMul(", "(WadRayMath.RAY - amount.wadToRay().rayDiv(totalLiquidity.wadToRay())).rayMul("),
    ("the upper half of a deposit's worth is dropped", "BridgeLogic", 1, RESERVE, "reserveCache.nextLiquidityIndex.toUint128()", "uint128(reserveCache.nextLiquidityIndex)"),
    ("a debt gets the worth of a deposit", "BridgeLogic", 2, RESERVE, "reserveCache.nextVariableBorrowIndex.toUint128()", "reserveCache.nextLiquidityIndex.toUint128()"),
    ("a debt's interest may go over", "BridgeLogic", 2, MATHS, "    return WadRayMath.RAY + (rate * exp) / SECONDS_PER_YEAR + secondTerm + thirdTerm;", "    unchecked { return WadRayMath.RAY + (rate * exp) / SECONDS_PER_YEAR + secondTerm + thirdTerm; }"),
    ("another function starts an asset's deposits anew", "PoolLogic", 1, LOGIC, "    reservesData[asset].isolationModeTotalDebt = 0;\n", "    reservesData[asset].isolationModeTotalDebt = 0;\n    reservesData[asset].liquidityIndex = 1e27;\n"),
    ("another function ends an asset's debts", "PoolLogic", 2, LOGIC, "    reservesData[asset].isolationModeTotalDebt = 0;\n", "    reservesData[asset].isolationModeTotalDebt = 0;\n    reservesData[asset].variableBorrowIndex = 0;\n"),
]

HEAD = """from contract use table
from Prim.Native.Nat use ℕ
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use atom, duo, got, input, num, recalled, reply, uno
from rising.Missing use Found, missing
from rising.Rising use Growth, Link, Tags, Ties, any, exactly, points
from std.Bool use Bool, false, true
from std.List use List, [], ◌∷◌
from std.Option use none, some

"""
USES = """from lifter.Kept use facts_of
from rising.Rising use Growth, Hashing, Keeps_rising, Link, Named_by, Numbers, Part, Pointed, Rises, Seen, Tags, Ties, any, exactly, no-pointers, none-named, points, rise-rule, with_numbers
"""
PROOF = f"""-- Made by `aave-v3/pool/rising.py`: {{what}} never falls in {{name}}.
--
-- A run here is one of the code of {{name}} alone, from its first instruction to its end{{whose}}.
{legs.START}
-- The parts of the proof, one for each kind of calls.
abbrev pub proofs : List Part
proofs = {{proofs}}[]

-- What each function is given in its first words. Whoever runs this code has to give it that.
abbrev pub Given : {{{{Rest : Type 0}}}} → Outside Rest → Call → Type 0
Given O C = {{given}}

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (a : ℕ) (Theirs : Hashing Rest) (others : Keeps_rising O growth a Theirs) (given : Given O C) where
  -- What was hashed for the entries that words of the input point at, as `given` says: one input for each such word.
  abbrev pub pointed_at : ℕ → ℕ → Type 0
  pointed_at size bytes = {{pointed}}
  -- The inputs of which the proof speaks, for this run of {{name}}: the entry of the asset `a`, those of `pointed_at`, the data in
  -- `hashes` of each part in the scenes of its legs where this run comes, and, by `Theirs`, what is hashed while the calls in
  -- `calls` of each part are answered, in the same scenes.
  abbrev pub inputs : ℕ → ℕ → Type 0
  inputs = Seen O C ord c w code table {{fuel}} {RESERVES} a pointed_at Theirs proofs

{{lemmas}}
  -- Whatever a call does, if it is to none of those left out, then once it ends the word of this asset is no less than it was. Or
  -- two different inputs of `inputs` have the same or almost the same hash, or one has a hash that is almost zero. The same is
  -- assumed of the calls that others make in between, and of the libraries, with what they hash by `Theirs`: that is `others`.
  pub never-falls : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Rises O growth a inputs c o
  never-falls = {{whole}}
"""


# The constructors of terms, and those that every proof brings in.
TERMS = set("num atom input code_at held kept got long reply recalled uno duo trio hashed asked named empty part slice fill sent coded answered theirs".split())


def known_terms():
    return set(legs.START.split("from lifter.Terms use ")[1].split("\n")[0].split(", "))


def truth(x):
    return str(x).lower()


def compiled(folder, change=None):
    """Compile the pool and its libraries, with each library at its own address, and give their functions."""
    original.build(folder, [f"contracts/protocol/{where}/{name}.sol" for name, where in FOLDERS.items()], change)
    named = {}
    for name in FOLDERS:
        built = json.loads((folder / f"out/{name}.sol/{name}.json").read_text())
        found = built["deployedBytecode"]
        code = list(found["object"].removeprefix("0x"))
        for libraries in found.get("linkReferences", {}).values():
            for library, places in libraries.items():
                for p in places:
                    code[2 * p["start"] : 2 * p["start"] + 40] = f"{AT[library]:040x}"
        code = bytearray.fromhex("".join(code))
        for places in (found.get("immutableReferences") or {}).values():
            for p in places:
                code[p["start"] : p["start"] + 32] = original.WRITTEN[1].to_bytes(32, "big")
        if name in AT:
            # A library's code begins with its own address, by which it tells who runs it.
            code[1:21] = AT[name].to_bytes(20, "big")
        (folder / f"{name}.hex").write_text(code.hex() + "\n")
        named[name] = {int(n, 16): signature.split("(")[0] for signature, n in built["methodIdentifiers"].items()}
    return named


def compiled_ours(folder):
    """The same for the pool in Rattle. A contract keeps the provider's address after its code, and a part its own."""
    folder.mkdir(parents=True)
    project = HERE.parent
    for command in (["build", project], ["link", project, *(f"{name.removeprefix(OURS)}={at:#042x}" for name, at in PARTS.items())]):
        made = subprocess.run([sys.executable, PERCH / "tool/perch.py", *command], capture_output=True, text=True)
        if made.returncode:
            raise ValueError((made.stdout + made.stderr)[-3000:])
    for name in (OURS, *PARTS):
        built = json.loads((project / f"out/{name}{'' if name in PARTS else '.linked'}.json").read_text())
        code = built["deployedBytecode"]["object"].removeprefix("0x")
        (folder / f"{name}.hex").write_text(f"{code}{PARTS.get(name, original.WRITTEN[1]):064x}\n")
        if name == OURS:
            own = {n: signature.split("(")[0] for signature, n, _ in functions(built["abi"])}
    # A part finds its caller's kept words before the input, so it is proved for all calls at once, whatever they name.
    return {OURS: own} | {name: {} for name in PARTS}


def numbers(name):
    return [(4 + 32 * i, x) for i, x in enumerate(GIVEN.get(name, ())) if not isinstance(x, bool)]


def pointers(name):
    return [(4 + 32 * i, x) for i, x in enumerate(GIVEN.get(name, ())) if isinstance(x, bool)]


def text(x):
    """A term as AnTT reads it."""
    if isinstance(x, int):
        return str(x)
    if isinstance(x, str):
        return x
    return " ".join(y if isinstance(y := text(a), str) and (isinstance(a, (int, str))) else f"({y})" for a in x)


def heads(x):
    """The constructors in a term."""
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for a in x.values():
            yield from heads(a)
    elif isinstance(x, (tuple, list)):
        for a in x:
            yield from heads(a)


def call_text(call):
    """A call and the chain before it, as AnTT reads them."""

    def writes(ws):
        return written(f"({text(k)}, {text(v)})" for k, v in ws) + "[]"

    request, chain = call
    asked = "; ".join(f"{k} = {text(request[k])}" for k in ("kind", "gas", "target", "value", "input", "salt"))
    logs = written(f"(record {{ topics = {written(f'({text(t)})' for t in x['topics'])}[]; bytes = {text(x['bytes'])} }})" for x in chain["logs"])
    before = f"epoch = {chain['epoch']}; stored = {writes(chain['stored'])}; passing = {writes(chain['passing'])}; logs = {logs}[]"
    return f"(record {{ {asked} }}, record {{ {before} }})"


def growth(behind, named, name=None, hashes=(), calls=()):
    def want(x):
        return f"points {truth(x)}" if isinstance(x, bool) else f"exactly {x}"

    links = written(
        f"(record {{ target = {AT[library]}; function = {n}; wants = {written(f'({want(x)})' for x in GIVEN[f])}[] }})"
        for library in LIBRARIES
        for n, f in named.get(library, {}).items()
        if f in GIVEN
    )
    args = written(f"({i}, {truth(x)})" for i, x in pointers(name))
    parts = written(PARTS.values() if OURS in named else ())
    return f"record {{ slot = {RESERVES}; behind = {behind}; args = {args}[]; libraries = {links}[]; parts = {parts}[]; hashes = {written(hashes)}[]; calls = {written(calls)}[] }}"


def some(x):
    return x[1] if isinstance(x, tuple) and x[0] == "some" else None


def word(e):
    """Which word on the stack this is."""
    return e[1] - 2 if isinstance(e, tuple) and e[0] == "got" and e[1] > 1 else None


def sayable(e):
    """This word as a post may name it, if it is on the stack there, or in memory at a number or behind a place on the stack,
    or if it is the low half of such a word."""
    if word(e) is not None:
        return f"got {e[1]}"
    if isinstance(e, tuple) and e[0] == "reply" and e[1] == 0 and isinstance(e[2], int):
        return f"reply 0 {e[2]}"
    if isinstance(e, tuple) and e[0] == "recalled" and e[1][:2] == ("duo", 1) and e[1][2][0] == "num" and word(e[1][3]) is not None:
        return f"recalled (duo 1 (num {e[1][2][1]}) (got {e[1][3][1]}))"
    if isinstance(e, tuple) and e[:3] == ("duo", 22, ("num", 2**128 - 1)) and not (isinstance(e[3], tuple) and e[3][0] == "duo"):
        return (inner := sayable(e[3])) and f"duo 22 (num {2**128 - 1}) ({inner})"
    return None


def grown_from(e):
    """What a word grows from: y in (half + x * y) / RAY, wherever that is in the word, or a word that a post may name."""
    if not isinstance(e, tuple):
        return None
    if e[:2] == ("duo", 4) and e[3] == ("num", 10**27) and e[2][:3] == ("duo", 1, ("num", 5 * 10**26)) and e[2][3][:2] == ("duo", 2):
        return sayable(e[2][3][3])
    if said := sayable(e):
        return said
    return next(filter(None, map(grown_from, e[2:])), None) if e[:2] in (("duo", 22), ("duo", 23)) else None


def copies(lists, some, places, stack):
    """What a post may say of copies of what came with the call: how long they are, and that what is written now is behind them."""
    if not places:
        return []
    long = [f"duo 17 (input (duo 1 (num 4) (input (num {i})))) (num {most})" for which, most in ((lists, 2**33), (some, 2**64 - 1)) for i in which]
    kept = [x.format(f"reply 0 {at}") for x in PLACES for at in places]
    behind = [f"duo 16 ({x}) (duo 1 (num 32) (reply 0 {at}))" for x in ("reply 0 64", *stack) for at in places]
    behind += [f"duo 16 (reply 0 {b}) (duo 1 (num 32) (reply 0 {a}))" for i, b in enumerate(places) for a in places[:i]]
    return [(x, 0) for x in (*long, *kept, *behind, *(f"duo 16 (reply 0 {at}) (num {FRAME['flashLoan']})" for at in places))]


def records(list_at, places, stack):
    """What a post may say of a record that is somewhere on the stack, and of bytes whose place is on the stack or in memory at
    one of `places`: that the list in the record and the bytes are no longer than gas can pay for, and what is behind them."""
    said = [f"duo 17 (recalled (duo 1 (num {list_at}) ({x}))) (num {2**42 - 1})" for x in stack[:9]]
    begins = [f"reply 0 {at}" for at in places]
    said += [f"duo 17 ({x}) (num {2**43 - 1})" for x in (*begins, *(f"recalled ({x})" for x in (*begins, *stack[:14])), *stack[:18])]
    said += [f"duo 17 (got 2) (num {2**45})"]
    said += [f"duo 16 ({x}) (duo 1 (num {SHORTEST}) ({y}))" for x in WRITTEN_AT for y in BYTES_AT]
    said += [f"duo 16 (reply 0 64) (duo 1 (num {n}) ({x}))" for x in stack[:16] for n in ((SHORTEST, *LONG) if x in stack[:12] else (SHORTEST,))]
    return [(x, 0) for x in said]


def write_at(code):
    """Which words of memory, at places that are numbers, say where something is written, such as where a list is. What is on the
    stack is a number here, or the words that were added up for it."""
    found = set()
    for b in certify.spans(code):
        stack = []

        def pop():
            return stack.pop() if stack else frozenset()

        for i in b.code:
            if i[0] in ("dup", "swap") and (short := i[1] + 1 + (i[0] == "swap") - len(stack)) > 0:
                stack[:0] = [frozenset()] * short
            if i[0] == "push":
                stack.append(i[2])
            elif i[0] == "dup":
                stack.append(stack[-1 - i[1]])
            elif i[0] == "swap":
                stack[-1], stack[-2 - i[1]] = stack[-2 - i[1]], stack[-1]
            elif i[0] == "counter":
                stack.append(b.at)
            elif i[0] in ("pop", "jump", "jumpi"):
                pop()
                if i[0] == "jumpi":
                    pop()
            elif i[0] == "op":
                if i[1] not in legs.TAKES:
                    break
                takes, gives = legs.TAKES[i[1]]
                args = [pop() for _ in range(takes)]
                words = frozenset().union(*(x for x in args if not isinstance(x, int)))
                if i[1] in WRITES and not isinstance(args[0], int):
                    found |= args[0]
                new = frozenset()
                if i[1] == 0x51 and isinstance(args[0], int):
                    new = frozenset({args[0]})
                elif i[1] == 1:
                    new = words or (sum(args) if all(isinstance(x, int) for x in args) else words)
                stack += [new] * gives
    return found


class Search:
    """What the posts of a contract have to say so that every leg keeps to the rule."""

    def __init__(self, name, folder, named, pool, rounds=ROUNDS):
        self.name, self.folder, self.named = name, folder, named
        out = folder / name
        self.certificate = out / "certificate"
        code = bytes.fromhex((folder / f"{name}.hex").read_text())
        certify.certify(code, None, self.certificate)
        self.names = named[name]
        self.open = {n for n, f in self.names.items() if f in LEFT_OUT}
        chosen = [n for n in self.names if n not in self.open]
        known = {n: [(f"input (num {i})", x) for i, x in numbers(self.names[n])] for n in chosen}
        stack = [f"got {j}" for j in range(2, 3 + DEPTH)]
        grown = [(x.format(*two), 0) for x in GROWN for two in zip(stack, stack[1:])]
        moved = [(x.format(e), 0) for x in PLACES for e in ("reply 0 64", *stack[:-1])]
        # Where they put together a call with a list, its words come first: what is written later is behind them.
        moved += [(x, 0) for x in COUNTED]
        ahead = {n: 4 + 32 * len(GIVEN.get(CALLS_WITH.get(self.names[n]), ())) for n in chosen}
        later = {n: [(f"duo 16 ({x}) (duo 1 (num {ahead[n]}) (reply 0 64))", 0) for x in stack[:-1]] for n in chosen if ahead[n] > 4}
        deep = ("reply 0 64", *(f"got {j}" for j in range(2, 45)))
        framed = {
            n: [(x.format(e), 0) for e in deep for x in (f"duo 16 ({{0}}) (num {FRAME[self.names[n]]})", *PLACES)]
            + [(f"reply 0 {at}", x) for at, x in HOLDS.get(self.names[n], {}).items()]
            for n in chosen
            if self.names[n] in FRAME
        }
        copied_to = {n: COPIED.get(self.names[n], ((), (), ())) for n in chosen}
        copied = {n: copies(*copied_to[n], stack[:12]) for n in chosen}
        listed = {n: records(RECORD[self.names[n]][1], copied_to[n][2], stack) for n in chosen if self.names[n] in RECORD}
        more = {n: grown + moved * (self.names[n] in MOVING) + later.get(n, []) + copied[n] + framed.get(n, []) + listed.get(n, []) for n in chosen if self.names[n] in {*GIVEN, *MOVING}}
        if not self.names:
            # A part has no functions with a name, and works out what an index has grown by in some call. It begins by saying where
            # free memory does, and all that has a place of its own is before that. The lists that it writes are behind that. It
            # sees whether an index fits into half a word long before it writes it.
            if (code[0], *code[3:6]) != (0x61, 0x60, 0x40, 0x52):
                raise ValueError(f"{name}: it isn't known where free memory begins")
            frame = int.from_bytes(code[1:3], "big")
            behind = [f"reply 0 {at}" for at in sorted({64} | {x for x in write_at(code) if x < frame})]
            more[legs.OTHERS] = grown + [(f"duo 28 (num 128) ({x})", 0) for x in stack]
            more[legs.OTHERS] += [(x.format(e), 0) for e in behind for x in (f"duo 16 ({{0}}) (num {frame})", *PLACES)]
        # Only who makes the copies has them in memory all along, so only then can what says where they are be kept.
        memory = {
            n: CALLED
            + [(32, f"reply 0 {at}", 0) for at in copied_to[n][2] if copied_to[n][0]]
            + [(32, x, RECORD[self.names[n]][0]) for x in stack[:9] if self.names[n] in RECORD]
            for n in chosen
            if self.names[n] in MOVING
        }
        self.legs = legs.Legs(self.certificate, out / "legs", code, list(self.names), pool, rest=True, known=known, but=self.open, more=more, memory=memory)
        self.pool, self.out = pool, out
        self.open |= set(self.legs.deep) - {*self.legs.rest}
        self.tags, self.into, self.lists = {}, collections.defaultdict(set), {}
        self.ties, self.wrong = ({b: collections.defaultdict(list) for b in WORDS}, {b: {} for b in WORDS})
        self.settle(chosen, rounds)

    def at(self, leg):
        return f"`{self.names.get(leg[-1], leg[-1])}`" + ("" if leg[0] == "call" else f", from {leg[0]} on,")

    def tags_of(self, leg):
        return written(f"({k}, {truth(x)})" for k, x in sorted(self.tags.get(leg, {}).items())) + "[]"

    def ask(self, behind, ties, only=None):
        """What is wrong with these legs."""

        def ties_of(leg):
            return written(f"({k}, {e})" for k, e in ties.get(leg, ())) + "[]"

        def one(leg, posts, tree):
            i = posts.removeprefix("posts")
            return f"(missing growth{i} ({self.tags_of(leg)}) ({ties_of(leg)}) {posts} ties{i} {int(leg[0] != 'call')} [] {tree})"

        def before(name, i):
            listed = written(f"({ties_of(p)})" for p in self.legs.posts_of(name))
            return f"growth{i} : Growth\ngrowth{i} = {growth(behind, self.named, self.names.get(name))}\nties{i} : Ties\nties{i} = {listed}[]\n"

        folder = Path(tempfile.mkdtemp(dir=self.out))
        asked = legs.Asked(self.legs, folder, self.pool, rising=RULE)
        found = asked.ask(HEAD, lambda x: f"found : List (List Found)\nfound = {x}[]\n", one, legs=only, before=before)
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in found.items() if ways is None]:
            raise ValueError(f"{self.name}: {self.at(lost[0])} takes too long")
        # The data and the calls of a leg are the same whatever its posts say.
        self.lists |= {leg: ([d for x in ways for d in x["hashes"]], [q for x in ways for q in x["calls"]]) for leg, ways in found.items()}
        return {leg: [(x["bads"], x["to"]) for x in ways] for leg, ways in found.items()}

    def pointers(self, found):
        """Which words on the stack at each post point at entries, by whatever way a run comes there."""
        came = collections.defaultdict(list)
        for leg, ways in found.items():
            posts = self.legs.posts_of(leg[-1])
            for x in (x for _, xs in ways for x in xs):
                if x["post"] < len(posts):
                    came[posts[x["post"]]].append((leg, x["points"]))
                    self.into[posts[x["post"]]].add(leg)
        # Nothing is said yet of a post that no run is known to come to.
        names = {leg[-1] for leg in found}
        points = {leg: ["unseen"] * len(stack) for leg, (stack, *_) in self.legs.posts.items() if leg[-1] in names}
        changed = True
        while changed:
            changed = False
            for to, ways in came.items():
                for leg, words in ways:
                    for k, x in enumerate(words):
                        new = None
                        if x[0] == "fixed":
                            new = x[1] == "true"
                        elif x[0] == "from_word" and leg in points and x[1] < len(points[leg]):
                            new = points[leg][x[1]]
                        old = points[to][k]
                        if new != "unseen" and new is not old and old is not None:
                            points[to][k] = new if old == "unseen" else None
                            changed = True
        return {leg: {k: x for k, x in enumerate(xs) if isinstance(x, bool)} for leg, xs in points.items()}

    def helps(self, leg, behind, bad):
        """What would help if it were known where the leg begins."""
        old, new = (bad[3], ("some", bad[2])) if bad[0] == "writes" else (bad[3], bad[4]) if bad[0] == "unties" else (None, None)
        old, new = some(old), some(new)
        if leg[0] == "call" or not old or not new:
            return None
        # What was there when the leg began.
        if old[:2] != ("held", 1) or old[2][:3] != ("duo", 1, ("num", behind)):
            return None
        k, y = word(old[2][3]), grown_from(new)
        size = len(self.legs.posts[leg][0])
        said = int(y.replace(")", "").split()[-1]) - 2 if y and "got" in y else 0
        return (k, y) if y and k is not None and k < size and said < size else None

    def solve(self, behind, todo):
        """What the posts of these legs have to say, and what is wrong nonetheless."""
        ties, wrong = self.ties[behind], self.wrong[behind]
        while todo:
            changed = set()
            wrong |= {leg: [b for bad, came in ways for b in [*bad, *(y for x in came for y in x["untied"])]] for leg, ways in self.ask(behind, ties, todo).items()}
            for leg in todo:
                for b in wrong[leg]:
                    tie = self.helps(leg, behind, b)
                    if tie and tie not in ties[leg]:
                        ties[leg].append(tie)
                        changed.add(leg)
            # Legs that rest on more now, and those that have to see to it.
            todo = changed | {leg for post in changed for leg in self.into[post]}

    def joined(self, leg, bad):
        """The posts that the leg can't satisfy, where runs come that went well and others."""
        posts = self.legs.posts_of(leg[-1])
        return {posts[b[1]] for b in bad if b[0] == "unties" and self.legs.ways_of(posts[b[1]])}

    def settle(self, names, rounds):
        """Find for these calls what the posts have to say. Where a leg begins between reading an index and writing the next,
        the first may be in memory at a place that no number says, of which a post can say little. Then cut elsewhere. And where
        a word is an index if all went well, and else where the error's reason is, tell these apart."""
        names = {*names, *self.legs.rest}
        for left in reversed(range(rounds)):
            todo = {leg for leg in self.legs.found if leg[-1] in names}
            for leg in todo:
                if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                    raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")
            for kept in (self.tags, self.into, *self.ties.values(), *self.wrong.values()):
                for leg in [leg for leg in kept if leg[-1] in names]:
                    del kept[leg]
            self.tags |= self.pointers(self.ask(1, {}, todo))
            with ThreadPoolExecutor(len(WORDS)) as both:
                list(both.map(lambda behind: self.solve(behind, todo), WORDS))
            if left and (joined := {post for wrong in self.wrong.values() for leg, bad in wrong.items() for post in self.joined(leg, bad)}):
                self.legs.tell_apart(joined)
                names = {post[-1] for post in joined}
                continue
            avoid = collections.defaultdict(set)
            for leg in (leg for wrong in self.wrong.values() for leg, bad in wrong.items() if bad and leg[0] != "call"):
                if leg[0] not in self.legs.graphs[leg[-1]][0].turns()[0] | self.legs.avoid[leg[-1]]:
                    avoid[leg[-1]].add(leg[0])
            if not avoid or not left:
                return
            self.legs.again(avoid)
            names = set(avoid)

    def prove(self, behind):
        """Write the proof and have both kernels check it."""
        ties, wrong = self.ties[behind], {leg: bad for leg, bad in self.wrong[behind].items() if bad}
        if wrong:
            leg, bad = next(iter(wrong.items()))
            others = ", ".join(sorted({f"`{self.names.get(x[-1], x[-1])}`" for x in wrong}))
            raise ValueError(f"{self.name}: {WORDS[behind]} may fall in {others}\n" + "\n".join(f"{self.at(x)} {shown(b)}" for x, bs in list(wrong.items())[:3] for b in bs[:2]))
        found = self.legs
        kept = [n for n in found.functions if n not in self.open]
        of_name = collections.defaultdict(lambda: ({}, {}))
        used = set()
        for leg in found.found:
            hashes, calls = of_name[leg[-1]]
            for d in self.lists[leg][0]:
                hashes[f"({text(d)})"] = d
            for q in self.lists[leg][1]:
                calls[call_text(q)] = q
            used |= set(heads(self.lists[leg]))

        def before(name, i):
            of = found.posts_of(name)
            tied = written("(" + written(f"({k}, {e})" for k, e in ties.get(p, ())) + "[])" for p in of)
            return (
                f"abbrev tags{i} : Tags\ntags{i} = {written(f'({self.tags_of(p)})' for p in of)}[]\n"
                f"abbrev ties{i} : Ties\nties{i} = {tied}[]\n"
                f"abbrev growth{i} : Growth\ngrowth{i} = {growth(behind, self.named, self.names.get(name), *of_name[name])}\n"
                f"abbrev numbers{i} : List (ℕ × ℕ)\nnumbers{i} = {written(f'({k}, {x})' for k, x in numbers(self.names.get(name)))}[]\n"
            )

        def rule(name, i):
            if GIVEN.get(self.names.get(name)):
                said = "given" + ".1" * [n for n in kept if GIVEN.get(self.names[n])].index(name) + ".0"
                known, pointed = f"(({said}) to).0", f"(({said}) to).1"
            else:
                known, pointed = "tt", f"no-pointers O growth{i} C refl"
            if pointers(self.names.get(name)):
                k = pointing.index(name)
                named = f"λ _ _ h. {'inr (' * k}inl (to, h){')' * k}"
            else:
                named = f"none-named O growth{i} C ({pointed}) refl pointed_at"
            return (
                f"λ to. rise-rule O C ord c w code table table-right closed posts{i} {found.fuel} growth{i} refl tags{i} ties{i} refl refl a ({pointed}) pointed_at ({named}) Theirs others proofs {i} "
                f"{found.calls(name)} numbers{i} refl refl to ({known})"
            )

        pointing = [n for n in kept if pointers(self.names[n])]
        parts = legs.by_calls(found, self.open, before, rule, "Rises O growth a inputs c o")
        numbered = {n: i for i, n in enumerate(n for n in (*found.functions, *found.rest) if n not in self.open)}
        given = "".join(f"(Among {found.calls(n)} C → Numbers C numbers{numbered[n]} × Pointed O growth{numbered[n]} C) × (" for n in kept if GIVEN.get(self.names[n]))
        said = {n: "given" + ".1" * [x for x in kept if GIVEN.get(self.names[x])].index(n) + ".0" for n in pointing}
        pointed = "".join(f"((to : Among {found.calls(n)} C) × Named_by O growth{numbered[n]} C (({said[n]} to).1) size bytes) ⊎ (" for n in pointing) + "⊥" + ")" * len(pointing)
        proofs = written(f"(record {{ posts = posts{i}; knows = with_numbers numbers{i} (facts_of {found.calls(n)}); rule = growth{i} }})" for n, i in numbered.items())
        parts["before"] = f"\nabbrev pub growth : Growth\ngrowth = {growth(behind, self.named)}\n" + parts["before"]
        named = "".join(f"\n--   {n} is {f}" for n, f in self.names.items() if n in self.open) or " none"
        whose = f", which the pool begins with a DELEGATECALL, or whoever else runs it, in the storage of whoever does" if self.name in AT or self.name in PARTS else ""
        given = given + "Unit" + ")" * given.count("× (")
        ways = ["inl"] * (len(pointing) > 0) + ["inr"] * (len(pointing) > 1) + ["◌⊎◌"] * (len(pointing) > 0)
        uses = USES + (f"from std.Logic use {', '.join(ways)}\n" if ways else "") + f"from lifter.Terms use {', '.join(sorted({'got', 'recalled'} | (used & TERMS) - known_terms()))}\n"
        source = PROOF.format(what=WORDS[behind], name=self.name, uses=uses, open=named, given=given, pointed=pointed, proofs=proofs, fuel=found.fuel, whose=whose, **parts)
        out = self.out / f"rising{behind}"
        certify.library(out, "proof", source, contract=self.certificate, rising=RULE)
        certify.elaborate(out)
        certify.judge(out, "Lib", self.out / f"rising{behind}.core.antt")
        return f"{self.name}: {WORDS[behind]} never falls, proved for all {len((self.folder / f'{self.name}.hex').read_text()) // 2:,} bytes, in {len(found.found)} legs"


def shown(bad):
    def term(x):
        return explain.term(x)[:300]

    if bad[0] == "writes":
        return f"stores at {term(bad[1])}\n  {term(bad[2])}\nwhere there was\n  {term(some(bad[3])) if some(bad[3]) else 'something unknown'}"
    if bad[0] == "calls":
        return f"runs code of {term(bad[1]['target'])}"
    if bad[0] == "unties":
        said = [term(some(x)) if some(x) else "something unknown" for x in bad[3:5]]
        return f"leaves at post {bad[1]}, for word {bad[2][0]} and {term(bad[2][1])},\n  {said[0]}\nwhich may be more than\n  {said[1]}"
    return "does something that no leg does"


def prove(folder, named, name, pool):
    """Whether both indexes are proved never to fall in this contract, and what to say of each."""

    def one(behind):
        try:
            return True, search.prove(behind)
        except ValueError as e:
            return False, f"NOT PROVED: {e}"

    try:
        search = Search(name, folder, named, pool)
    except ValueError as e:
        return [(False, f"NOT PROVED: {e}")]
    with ThreadPoolExecutor(len(WORDS)) as both:
        return list(both.map(one, WORDS))


def attempt(mistake, pool):
    """What comes of the proof for a library that this mistake changes."""
    _, name, behind, file, old, new = mistake
    with tempfile.TemporaryDirectory() as work:
        folder, there = Path(work) / "original", []
        try:
            named = compiled(folder, lambda source: there.append(refuse.replace(source / file, old, new)))
        except ValueError:
            return "compile"
        if there != [[]]:
            return "missing"
        # The original's libraries need no second round.
        search = Search(name, folder, named, pool, rounds=1)
        try:
            search.prove(behind)
        except ValueError as e:
            wrong = str(e).splitlines()[0]
            return f"refused, as {wrong}" if f": {WORDS[behind]} may fall in" in wrong else f"broken: {str(e)[-300:]}"
        return "accepted"


def plant(numbers, pool):
    mistakes = [MISTAKES[int(n)] for n in numbers] or MISTAKES
    missed = 0
    with ThreadPoolExecutor(3) as some:
        for mistake, result in zip(mistakes, some.map(lambda m: attempt(m, pool), mistakes), strict=True):
            missed += not result.startswith("refused")
            print(f"{result if result.startswith('refused') else result.upper()}: {mistake[0]}", flush=True)
    return missed > 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["original", "ours", "plant"])
    parser.add_argument("contracts", nargs="*", metavar="CONTRACT", help="or which mistakes, by number")
    parser.add_argument("--keep", type=Path, help="put everything in this new folder")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    certify.project(RULE, "rising")
    failed = False
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant(a.contracts, pool)
        folder = (a.keep or Path(t)).resolve() / a.what
        named = {"original": compiled, "ours": compiled_ours}[a.what](folder)
        if wrong := set(a.contracts) - set(named):
            parser.error(f"{', '.join(wrong)} is none of {', '.join(named)}")
        for name in a.contracts or named:
            for right, line in prove(folder, named, name, pool):
                failed |= not right
                print(line, flush=True)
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
