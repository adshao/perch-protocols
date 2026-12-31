#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove that once Uniswap v4's manager is locked no debt is open, of the original's bytecode, as Solidity makes it, or of the
manager in Rattle.

V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/settling.py original [--keep FOLDER]
V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/settling.py ours [--keep FOLDER]        (needs Rattle's compiler)
V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/settling.py plant [NUMBER...]    plant mistakes in the original,
                                                                                               one at a time, and see that the
                                                                                               proofs then fail

The rule is in `rule/src/Settling.antt`. A leg may rest on what is known where it begins: that the lock is as it was and all is
settled, or that the contract is unlocked. This script asks AnTT what each leg makes of that, and works out what is known at each
post. Where a leg begins between working out a debt's place and writing it, it cuts elsewhere. Nothing of this has to be trusted,
as both kernels check the proof that comes out.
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
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover")]

import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import refuse  # noqa: E402
import rules  # noqa: E402
from keccak import keccak  # noqa: E402
from legs import written  # noqa: E402
from score import functions  # noqa: E402

RULE = HERE / "rule"
# The original's own settings, in its foundry.toml.
SETTINGS = """[profile.default]
src = "src"
libs = []
solc = "0.8.26"
evm_version = "cancun"
via_ir = true
optimizer = true
optimizer_runs = 44444444
bytecode_hash = "none"
remappings = ["solmate/=solmate/"]
"""
# The manager's address on Ethereum, which the constructor writes into the code to tell a DELEGATECALL.
ADDRESS = 0x000000000004444C5DC75CB358380D2E3DE08A90


def slot(name):
    return int.from_bytes(keccak(name.encode()), "big") - 1


# The words of transient storage that aren't debts.
COUNT, LOCK, OTHERS = slot("NonzeroDeltaCount"), slot("Unlocked"), [slot("ReservesOf"), slot("Currency")]
DESK = f"record {{ count = {COUNT}; lock = {LOCK}; others = {written(OTHERS)}[] }}"
MODES = ["as_before", "inside", "let_in"]
# How often to cut the runs of a function anew before giving up.
ROUNDS = 8

MANAGER, DELTAS, COUNTER, LOCKS = "PoolManager.sol", "libraries/CurrencyDelta.sol", "libraries/NonzeroDeltaCount.sol", "libraries/Lock.sol"
# In which function a mistake has to be found, what is wrong, in which file, what that says, and what it says instead. The others
# aren't followed then.
MISTAKES = [
    ("unlock", "unlock doesn't ask whether all is settled", MANAGER, "        if (NonzeroDeltaCount.read() != 0) CurrencyNotSettled.selector.revertWith();\n", ""),
    ("unlock", "unlock lets one debt stay", MANAGER, "NonzeroDeltaCount.read() != 0", "NonzeroDeltaCount.read() > 1"),
    ("unlock", "unlock asks before the callback", MANAGER, "        result = IUnlockCallback(msg.sender).unlockCallback(data);\n\n        if (NonzeroDeltaCount.read() != 0) CurrencyNotSettled.selector.revertWith();\n",
     "        if (NonzeroDeltaCount.read() != 0) CurrencyNotSettled.selector.revertWith();\n        result = IUnlockCallback(msg.sender).unlockCallback(data);\n"),
    ("unlock", "unlock can be called in the middle of another", MANAGER, "        if (Lock.isUnlocked()) AlreadyUnlocked.selector.revertWith();\n", ""),
    ("unlock", "unlock leaves the contract unlocked", MANAGER, "        Lock.lock();\n", ""),
    ("take", "take works while locked", MANAGER, "function take(Currency currency, address to, uint256 amount) external onlyWhenUnlocked", "function take(Currency currency, address to, uint256 amount) external"),
    ("settleFor", "settleFor works while locked", MANAGER, "function settleFor(address recipient) external payable onlyWhenUnlocked", "function settleFor(address recipient) external payable"),
    ("take", "a new debt isn't counted", MANAGER, "        } else if (previous == 0) {\n            NonzeroDeltaCount.increment();\n        }", "        }"),
    ("burn", "a closed debt is still counted", MANAGER, "        if (next == 0) {\n            NonzeroDeltaCount.decrement();\n        } else if", "        if"),
    ("mint", "each change of a debt is counted", MANAGER, "} else if (previous == 0) {", "} else {"),
    ("settle", "a change of nothing is counted", MANAGER, "        if (delta == 0) return;\n", ""),
    ("take", "the counter goes down by two", COUNTER, "count := sub(count, 1)", "count := sub(count, 2)"),
    ("clear", "clear writes the debt off without counting", MANAGER, "        unchecked {\n            _accountDelta(currency, -(amountDelta), msg.sender);\n        }", "        currency.applyDelta(msg.sender, -(amountDelta));"),
    ("mint", "a debt is written twice, and counted once", DELTAS, "            tstore(hashSlot, next)\n", "            tstore(hashSlot, next)\n            tstore(add(hashSlot, 1), next)\n"),
    ("unlock", "the lock is at the counter's place", LOCKS, "0xc090fc4683624cfc3884e9d8de5eca132f2d0ec062aff75d43c0465d5ceeab23", "0x7d4b3164c6e45b97e7d87b7125a44c5828d005af88f9d751cfd78729c5d99a0b"),
]  # fmt: skip

HEAD = """from contract use table
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use atom, duo, got, input, num, recalled, reply, uno
from Prim.Native.Nat use ℕ
from settling.Settling use Desk
from settling.Unsettled use Found, unsettled
from std.List use List, [], ◌∷◌
from std.Option use none, some

"""
USES = "from lifter.Kept use facts_of\nfrom lifter.Legs use Hashed_any\nfrom lifter.Places use Facts\nfrom lifter.Terms use Data\nfrom lifter.World use W\nfrom settling.Settling use Desk, Keep_settled, Leaves, Mode, Settled, as_before, inside, let_in, settle-rule\n"
# What else a rule may assume of a call, as `(name : what)`, and these names.
ASSUMED, NAMED = "", ""

PROOF = f"""-- Made by `v4/settling.py`, of {{name}}: once a call ends no debt is open, unless the contract was unlocked before it.
{legs.START}
abbrev pub desk : Desk
desk = {{desk}}

-- The data whose hashes the proof may take for inputs of the run, of all its legs.
abbrev pub hashable : List Data
hashable = {{data}}[]

-- The posts of each part of the proof, with what it knows of the call.
abbrev pub proofs : List (List Post × Facts)
proofs = {{proofs}}[]

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) {{assumed}}(others : Keep_settled O desk) (before : Settled desk c.transient) where
  -- What the run hashes, of which the proof speaks: the data in `hashable` in the scenes of the legs of `proofs` where this run
  -- comes.
  abbrev pub inputs : ℕ → ℕ → Type 0
  inputs = Hashed_any O C ord c w code table {{fuel}} hashable proofs
{{lemmas}}
  -- Whatever a call does, if all is settled before it, as when a transaction begins, then once it ends without being undone all
  -- is settled and the lock is as it was, or the run gives an example of an input of `inputs` whose hash is almost the number of
  -- one of the few words that aren't debts. Calls that others make in between are such calls too, which is why that is asked of them.
  pub settled : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves O inputs desk c o
  settled = {{whole}}
"""


def there(name):
    return Path(os.environ.get(name) or sys.exit(f"{name} has to name a copy of the original's sources, see README.md")).resolve()


def compiled(folder, change=None):
    """Compile the original in this new folder, after this change of its source."""
    folder.mkdir(parents=True)
    core = there("V4_CORE")
    shutil.copytree(core / "src", folder / "src", ignore=shutil.ignore_patterns("test"))
    solmate = Path(os.environ.get("SOLMATE") or core / "lib/solmate").resolve()
    shutil.copytree(solmate / "src", folder / "solmate/src", ignore=shutil.ignore_patterns("test"))
    (folder / "foundry.toml").write_text(SETTINGS)
    if change:
        change(folder / "src")
    environment = os.environ | {"FOUNDRY_DISABLE_NIGHTLY_WARNING": "1"}
    made = subprocess.run(["forge", "build", "--offline", "src/PoolManager.sol"], cwd=folder, env=environment, capture_output=True, text=True)
    if made.returncode:
        raise ValueError((made.stdout + made.stderr)[-3000:])
    built = json.loads((folder / "out/PoolManager.sol/PoolManager.json").read_text())
    code = bytearray.fromhex(built["deployedBytecode"]["object"].removeprefix("0x"))
    for places in built["deployedBytecode"]["immutableReferences"].values():
        for p in places:
            code[p["start"] : p["start"] + 32] = ADDRESS.to_bytes(32, "big")
    return bytes(code), {n: signature for signature, n, _ in functions(built["abi"])}


def compiled_ours(folder):
    """The same for the manager in Rattle, which has the original's interface. It keeps its own address behind its code."""
    _, names = compiled(folder)
    for command in (
        ["bash", PERCH / "compiler/mir.sh", folder / "mir", "evm", f"v4={HERE}"],
        [sys.executable, PERCH / "compiler/build.py", "v4::manager::main", *(folder / f"mir/{x}.rtm" for x in ("core", "evm", "v4")), "--output", folder / "manager.hex"],
    ):
        made = subprocess.run(command, capture_output=True, text=True)
        if made.returncode:
            raise ValueError((made.stdout + made.stderr)[-3000:])
    return bytes.fromhex((folder / "manager.hex").read_text()) + ADDRESS.to_bytes(32, "big"), names


class Search:
    """What is known at each post of the manager, so that every leg keeps to the rule."""

    def __init__(self, name, code, names, out, pool, rounds=ROUNDS, only=None):
        self.name, self.code, self.names, self.out, self.pool = name, code, names, out, pool
        self.certificate = out / "certificate"
        certify.certify(code, None, self.certificate)
        self.legs = legs.Legs(self.certificate, out / "legs", code, list(names), pool, rest=not only, but={n for n in names if only and names[n].split("(")[0] not in only})
        if self.legs.deep:
            raise ValueError(f"{name}: {', '.join(names.get(n, n) for n in self.legs.deep)} can't be followed")
        self.found, self.data, self.mode, self.wrong, self.open = {}, {}, {}, {}, set()
        todo = {leg[-1] for leg in self.legs.found}
        for left in reversed(range(rounds)):
            self.ask(todo)
            self.settle()
            avoid = collections.defaultdict(set)
            for leg in self.wrong:
                if leg[0] != "call" and leg[0] not in self.legs.graphs[leg[-1]][0].turns()[0] | self.legs.avoid[leg[-1]]:
                    avoid[leg[-1]].add(leg[0])
            if not avoid or not left:
                return
            self.legs.again(avoid)
            todo = set(avoid)

    def at(self, leg):
        return f"`{self.names.get(leg[-1], leg[-1])}`" + ("" if leg[0] == "call" else f", from {leg[0]} on,")

    def ask(self, names):
        """What each leg of these calls makes of what may be known where it begins."""
        chosen = {leg for leg in self.legs.found if leg[-1] in names}
        for leg in chosen:
            if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")
        folder = Path(tempfile.mkdtemp(dir=self.out))
        found = legs.Asked(self.legs, folder, self.pool, settling=RULE).ask(
            HEAD + f"desk : Desk\ndesk = {DESK}\n",
            lambda x: f"found : List (List Found)\nfound = {x}[]\n",
            lambda leg, posts, tree: f"(unsettled desk {posts} {int(leg[0] != 'call')} [] {tree})",
            legs=chosen,
        )
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in found.items() if ways is None]:
            raise ValueError(f"{self.name}: {self.at(lost[0])} takes too long")
        self.found = {leg: ways for leg, ways in self.found.items() if leg[-1] not in names} | {leg: [(where, after) for where, (after, _) in ways] for leg, ways in found.items()}
        self.data = {leg: data for leg, data in self.data.items() if leg[-1] not in names} | {leg: [d for _, (_, data) in ways for d in data] for leg, ways in found.items()}

    def settle(self):
        """Work out what is known at each post, whichever way a run comes there, and which legs aren't right then."""
        self.mode, self.wrong = self.follow({}, [leg for leg in self.found if leg[0] == "call"], "as_before")
        # No run comes to the other posts, but the check asks of them too that something is known there with which all is right.
        for leg in self.found:
            if leg not in self.mode:
                tried = [self.follow(self.mode, [leg], mode) for mode in MODES]
                self.mode, wrong = next((x for x in tried if not x[1].keys() - self.wrong.keys()), tried[0])
                self.wrong |= wrong

    def follow(self, known, starts, mode):
        """The same, if besides what is known already this mode is known at these starts."""
        known, bad = known | dict.fromkeys(starts, mode), {}
        todo = list(starts)
        while todo:
            leg = todo.pop()
            posts, wrong = self.legs.posts_of(leg[-1]), []
            for where, after in self.found[leg]:
                then = after[MODES.index(known[leg])] if after else None
                if then == "never":
                    continue
                if then is None or where == "nowhere" or where[0] == "post" and where[1] >= len(posts):
                    wrong.append("goes where nothing is known")
                elif then[0] == "wrong":
                    wrong.append("\n".join(["doesn't count this:", *(f"  transient[{explain.term(k)[:200]}] = {explain.term(v)[:300]}" for k, v in reversed(then[1]))]))
                elif where == "ended":
                    if then[1] == "let_in":
                        wrong.append("ends with the contract unlocked")
                else:
                    to, new = posts[where[1]], then[1]
                    old = known.get(to, new)
                    if old != new:
                        if "let_in" in (old, new):
                            wrong.append("may leave the contract unlocked or not")
                            continue
                        new = "as_before"
                    if known.get(to) != new:
                        known[to] = new
                        todo.append(to)
            bad[leg] = wrong
        return known, {leg: wrong for leg, wrong in bad.items() if wrong}

    def refusal(self):
        who = ", ".join(sorted({f"`{self.names.get(leg[-1], leg[-1])}`" for leg in self.wrong}))
        return f"{self.name}: a debt may be left in {who}\n" + "\n".join(f"{self.at(leg)} {x}" for leg, xs in list(self.wrong.items())[:3] for x in xs[:1])

    def prove(self):
        """Write the proof and have both kernels check it."""
        if self.wrong:
            raise ValueError(self.refusal())
        found = self.legs
        # The data whose hashes the proof may take for inputs of the run, and the parts of the proof.
        data = list({rules.written(d): d for ds in self.data.values() for d in ds}.values())
        proofs = written(f"(posts{i}, facts_of {found.calls(name)})" for i, name in enumerate(n for n in (*found.functions, *found.rest) if n not in self.open))

        def before(name, i):
            return f"abbrev modes{i} : List Mode\nmodes{i} = {written(self.mode[p] for p in found.posts_of(name))}[]\n"

        def rule(name, i):
            return f"settle-rule O C ord c w code table table-right closed posts{i} {found.fuel} desk omega omega hashable modes{i} refl {NAMED}others before proofs {i} {found.calls(name)} refl refl"

        parts = legs.by_calls(found, self.open, before, rule, "Leaves O inputs desk c o")
        text = PROOF.format(
            name=self.name, assumed=ASSUMED, desk=DESK, uses=USES + rules.brought(data), open=" none",
            data=rules.listing(data), proofs=proofs, fuel=found.fuel, **parts,
        )  # fmt: skip
        out = self.out / "settled"
        certify.library(out, "proof", text, contract=self.certificate, settling=RULE)
        certify.elaborate(out)
        certify.judge(out, "Lib", self.out / "settled.core.antt")
        return f"{self.name}: once a call ends all is settled, or the contract was unlocked before. Proved for all {len(self.code):,} bytes, in {len(found.found)} legs, with {len(data)} data that the run hashes"


def attempt(mistake, pool):
    """What comes of the proof if the original has this mistake."""
    only, _, file, old, new = mistake
    with tempfile.TemporaryDirectory() as work:
        folder, said = Path(work) / "original", []
        try:
            code, names = compiled(folder, lambda source: said.append(refuse.replace(source / file, old, new)))
        except ValueError:
            return "compile"
        if said != [[]]:
            return "missing"
        try:
            search = Search("PoolManager", code, names, folder / "proof", pool, rounds=3, only={only})
        except ValueError as e:
            return f"broken: {str(e)[-300:]}"
        return f"refused, as {search.refusal().splitlines()[0]}" if search.wrong else f"not noticed in {only}"


def plant(numbers, pool):
    mistakes = [MISTAKES[int(n)] for n in numbers] or MISTAKES
    # Without a mistake nothing may be refused, or a refusal says nothing.
    with tempfile.TemporaryDirectory() as work:
        code, names = compiled(Path(work) / "original")
        if (search := Search("PoolManager", code, names, Path(work) / "proof", pool, rounds=3, only={m[0] for m in mistakes})).wrong:
            print(f"REFUSED WITHOUT A MISTAKE: {search.refusal()}")
            return True
    missed = 0
    with ThreadPoolExecutor(3) as some:
        for mistake, result in zip(mistakes, some.map(lambda m: attempt(m, pool), mistakes), strict=True):
            missed += not result.startswith("refused")
            print(f"{result if result.startswith('refused') else result.upper()}: {mistake[1]}", flush=True)
    return missed > 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["original", "ours", "plant"])
    parser.add_argument("mistakes", nargs="*", metavar="NUMBER", help="which mistakes")
    parser.add_argument("--keep", type=Path, help="put everything in this new folder")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    certify.project(RULE, "settling")
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant(a.mistakes, pool)
        folder = (a.keep or Path(t)).resolve() / a.what
        try:
            code, names = {"original": compiled, "ours": compiled_ours}[a.what](folder)
            print(Search({"original": "PoolManager", "ours": "manager"}[a.what], code, names, folder / "proof", pool).prove(), flush=True)
        except ValueError as e:
            print(f"NOT PROVED: {e}", flush=True)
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
