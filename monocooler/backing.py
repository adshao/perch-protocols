#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove of the bytecode of Olympus' MonoCooler that no call brings apart the collateral of its accounts, their total and what its
delegation module DLGTE holds for them, and that but for liquidations nobody's collateral is taken out without leave.

python3 monocooler/backing.py CODE.hex prove [--keep FOLDER]    the bytecode that is deployed
python3 monocooler/backing.py CODE.hex plant [NUMBER...]        mistakes in the source, one at a time

CODE.hex has the deployed bytecode. MONOCOOLER and SOLC_0_8_15 name the source and the compiler, see README.md.

The names of the functions are from the source, which `monocooler.py` compiles with solc alone. Nothing of theirs is run. This works
out how much is on its way at each place where the runs are cut. Nobody has to trust that, nor `hints.py`: both kernels check the
proof that comes out."""

import argparse
import collections
import difflib
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(HERE), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]

import certify  # noqa: E402
import explain  # noqa: E402
import hints  # noqa: E402
import legs  # noqa: E402
import monocooler  # noqa: E402
from keccak import keccak  # noqa: E402
from legs import written  # noqa: E402

RULE = HERE / "rule"


def selector(signature):
    return int.from_bytes(keccak(signature.encode())[:4], "big")


# The words of storage: the mapping of accounts, the word with both totals, and the one that says which contract DLGTE is.
MAPPING, TOTAL, SAFE = 8, 4, 3
NUMBERS = list(range(11))
PUTS, TAKES = "depositUndelegatedGohm(address,uint256)", "withdrawUndelegatedGohm(address,uint256,uint256)"
# Functions of DLGTE that change nothing of what is counted here, and in which nobody calls back.
QUIET = ["applyDelegations(address,(address,int256)[])", "rescindDelegations(address,uint256,uint256)", "setMaxDelegateAddresses(address,uint32)"]
# What else is called: of gOHM, of the staking contract, of the minter, and of the treasury borrower.
OTHERS = ["transfer(address,uint256)", "transferFrom(address,address,uint256)", "approve(address,uint256)", "unstake(address,uint256,bool,bool)", "burnOhm(address,uint256)",
          "borrow(uint256,address)", "repay()", "writeOffDebt(uint256)"]  # fmt: skip
CALLED = {selector(s): s for s in (PUTS, TAKES, *QUIET, *OTHERS)}


def vault(hashes=()):
    """The rules' record. The search finds out which data the proofs compare with keys of storage, and each proof lists its own."""
    return (
        f"record {{ mapping = {MAPPING}; total = {TOTAL}; safe = {SAFE}; numbers = {written(NUMBERS)}[]; puts = {selector(PUTS)}; takes = {selector(TAKES)}; "
        f"quiet = {written(map(selector, QUIET))}[]; others = {written(map(selector, OTHERS))}[]; hashes = {written(f'({text(d)})' for d in hashes)}[] }}"
    )


def text(x):
    """A term as AnTT reads it."""
    if isinstance(x, int):
        return f"num {x}"
    if isinstance(x, str):
        return x
    return " ".join(str(a) if isinstance(a, int) else a if i == 0 else f"({text(a)})" for i, a in enumerate(x))


def heads(x):
    """The constructors in a term."""
    if isinstance(x, str):
        yield x
    elif isinstance(x, tuple):
        yield x[0]
        for a in x[1:]:
            yield from heads(a)


# Who may take collateral out: the function for it, where its call names the address, and the mapping of who may act for whom.
OUT, NAMED, MAY = "withdrawCollateral", 36, 9
# This one takes collateral out of accounts that owe too much, so the second rule isn't about it.
SEIZES = "batchLiquidate"

HEAD = f"""from contract use table
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use Data, atom, duo, got, input, num, recalled, reply, uno
from Prim.Native.Nat use ℕ
from cooler.Backed use Truth, Vault, Way, at_entry, reads, to_safe
from cooler.Unbacked use Found, Where, backed_needs, unbacked
from cooler.Unlasting use Amiss, lasting_needs, unlasting
from std.List use List, [], ◌∷◌
from std.Option use Option, none, some

vault : Vault
vault = {vault()}
"""
USES = "from cooler.Backed use Leaves, Ran, Trust, Truth, Vault, Way, at_entry, back-rule, reads, to_safe\nfrom Prim.Native.Nat use ◌^◌, ◌<◌\nfrom lifter.Kept use facts_of\nfrom lifter.Places use Facts\n"
PROOF = f"""-- Made by `backing.py`: no call brings the collateral of the accounts, their total and what DLGTE holds
-- for them apart.
{legs.START}
abbrev pub vault : Vault
vault = {{vault}}

-- The posts of each part of the proof, with what it knows of the call.
abbrev pub proofs : List (List Post × Facts)
proofs = {{proofs}}[]

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (D : Rest → ℕ) (a : ℕ) (few : a < 2 ^ 160) (trust : Trust O vault D a) where
  -- The inputs of this run of which the proof speaks: the data in `vault.hashes`, each with the bytes that it has where a leg of
  -- `proofs` begins and this very run comes there.
  abbrev pub inputs : ℕ → ℕ → Type 0
  inputs = Ran O C ord c w code table {{fuel}} vault proofs
{{lemmas}}
  -- Whatever a call does, once it ends without being undone the sum of the collateral of all 2^160 addresses and the total have
  -- changed by the same amount, and so have the collateral of any address `a` and what DLGTE holds for it, `D`. Or
  -- two inputs that differ have hashes that are the same, or almost so, one of them of `inputs` and the other of `inputs` too or
  -- the entry of an address in the mapping; or one of these has a hash that is almost one of the numbers 0 to 10.
  pub backed : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves O vault D a inputs c o
  backed = {{whole}}
"""


USES_LAST = "from cooler.Backed use Trust, Truth, Vault, Way, at_entry, reads, to_safe\nfrom cooler.Lasting use Lasts, Nested, Seen, stays-rule, takes-rule\nfrom Prim.Native.Nat use ◌^◌, ◌<◌\nfrom lifter.Kept use facts_of\nfrom lifter.Places use Facts\n"
PROOF_LAST = f"""-- Made by `backing.py`: but for the one that takes it out of accounts that owe too much, no function makes the
-- collateral of an account less, unless the account itself asks for it or somebody that it let.
{legs.START}
abbrev pub vault : Vault
vault = {{vault}}

-- The posts of each part of the proof, with what it knows of the call.
abbrev pub proofs : List (List Post × Facts)
proofs = {{proofs}}[]

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (D : Rest → ℕ) (a : ℕ) (few : a < 2 ^ 160) (trust : Trust O vault D a) (E : Type 0) (nested : Nested O vault E a) where
  -- The inputs of this run of which the proof speaks: the data in `vault.hashes`, each with the bytes that it has where a leg of
  -- `proofs` begins and this very run comes there. And the entry of the address `a` in the mapping.
  abbrev pub inputs : ℕ → ℕ → Type 0
  inputs = Seen O C ord c w code table {{fuel}} vault a proofs
{{lemmas}}
  -- Once a call that isn't to {SEIZES} ends without being undone, any address `a` has no less collateral than before, or
  -- the call is one of {OUT} that names `a`, by `a` itself or by one that `a` let until then or later. Or a call that
  -- somebody else made while this one waited took it, `E`. Or two inputs of `inputs` that
  -- differ have hashes that are the same, or almost so, or one has a hash that is almost one of the numbers 0 to 10.
  pub lasting : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Lasts O vault E C {MAY} {{out}} {NAMED} a inputs c o
  lasting = {{whole}}
"""


def way(k):
    return "none" if k is None else f"(some {k})"


def told(truths):
    return f"({written(f'({x})' for x in truths)}[])"


def bare(signature):
    return signature.split("(")[0]


def steps(code):
    """Where each opcode is, and what it is, with the numbers behind it but for those that may be places."""
    at, out = 0, []
    while at < len(code):
        n = code[at] - 0x5F if 0x60 <= code[at] <= 0x7F else 0
        out.append((at, (code[at], code[at + 1 : at + 1 + n] if n != 2 else None)))
        at += 1 + n
    return out


def moved(places, old, new):
    """Where these places of one code are in another that differs little: by the place in the new one, that in the old one."""
    if old == new:
        return {p: p for p in places}
    a, b = steps(old), steps(new)
    blocks = difflib.SequenceMatcher(None, [x for _, x in a], [x for _, x in b], autojunk=False).get_matching_blocks()
    return {b[y + i][0]: a[x + i][0] for x, y, n in blocks for i in range(n) if a[x + i][0] in places}


class Search:
    """What is on its way at each post, so that every leg keeps to the rule. `real` is the code that the hints are about, and with
    `only`, calls to these functions alone are looked at."""

    def __init__(self, name, code, names, out, pool, real, only=()):
        self.name, self.code, self.names, self.out, self.pool = name, code, names, out, pool
        self.certificate = out / "certificate"
        self.by = {bare(s): n for n, s in names.items()}
        if only:
            # Nothing is proved then, so the kernels needn't check which program this is.
            (self.certificate / "src").mkdir(parents=True)
            certify.project(self.certificate, "contract")
            (self.certificate / "src/Lib.antt").write_text(certify.source(code, certify.spans(code), foreign=True))
        else:
            certify.certify(code, None, self.certificate)
        more, memory = ({self.by[f]: x for f, x in given.items()} for given in (hints.MORE, hints.MEMORY))
        self.legs = legs.Legs(self.certificate, out / "legs", code, list(names), pool, rest=not only, but={n for n, s in names.items() if only and bare(s) not in only}, more=more, memory=memory)
        avoid = {}
        for f in hints.ONLY_LOOPS:
            if not only or f in only:
                graph, order = self.legs.graphs[self.by[f]]
                avoid[self.by[f]] = {at[0] for at in order} - graph.turns()[0]
        if avoid:
            self.legs.again(avoid)
        if self.legs.deep:
            raise ValueError(f"{name}: {', '.join(names.get(n, n) for n in self.legs.deep)} can't be followed")
        self.was = moved({p for given in (hints.TRUTHS, hints.WAYS, hints.NAMES) for x in given.values() for p in x}, real, code)
        self.true = {leg: list(self.hint(hints.TRUTHS, leg) or []) for leg in self.legs.found}
        self.follow()
        self.look_who()

    def hint(self, given, leg):
        return given.get(bare(self.names.get(leg[-1], "")), {}).get(self.was.get(leg[0]))

    def at(self, leg):
        return f"`{self.names.get(leg[-1], leg[-1])}`" + ("" if leg[0] == "call" else f", from {leg[0]} on,")

    def truths(self, name):
        """What is true at each post of these calls."""
        return f"({written(told(self.true.get(leg, [])) for leg in self.legs.posts_of(name))}[])"

    def named(self, name):
        """Where the address that the call names is on the stack at each post."""
        return f"({written(way(self.hint(hints.NAMES, p)) for p in self.legs.posts_of(name))}[])"

    def asked(self, found, one, chosen):
        """What `one` gives for each of these legs, of the type `found`."""
        for leg in chosen:
            if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")
        folder = Path(tempfile.mkdtemp(dir=self.out))
        out = legs.Asked(self.legs, folder, self.pool, cooler=RULE).ask(HEAD, lambda x: f"found : List (List {found})\nfound = {x}[]\n", one, legs=set(chosen))
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in out.items() if ways is None]:
            raise ValueError(f"{self.name}: {self.at(lost[0])} takes too long")
        return out

    def ask(self, chosen, ways):
        """What each of these legs shows if so much is on its way where it begins."""
        return self.asked("Found", lambda leg, posts, tree: f"(unbacked vault {posts} {self.truths(leg[-1])} {told(self.true[leg])} {int(leg[0] != 'call')} {way(ways.get(leg))} [] {tree})", chosen)

    def follow(self):
        """Work out what is on its way at each post, from where the calls start."""
        self.found, chosen = {}, set(self.legs.found)
        given = {leg: self.hint(hints.WAYS, leg) for leg in chosen}
        ways, todo = {leg: k for leg, k in given.items() if leg[0] == "call" or k is not None}, {leg for leg in chosen if leg[0] == "call"}
        tried = collections.defaultdict(set)
        while todo:
            guessed = {leg: list(x) for leg, x in self.true.items()}
            self.found |= self.ask(todo, ways)
            new, todo = todo, set()
            for leg in new:
                posts = self.legs.posts_of(leg[-1])
                for where, (may, (so, _)) in self.found[leg]:
                    if not isinstance(where, tuple) or where[1] >= len(posts) or not may:
                        continue
                    to, may = posts[where[1]], [None if x == "none" else x[1] for x in may]
                    for x, y in zip(guessed[to], so):
                        if y != "true" and x in self.true[to]:
                            # It isn't so there, so what was found from there on no longer counts.
                            self.true[to].remove(x)
                            if to in ways:
                                todo.add(to)
                    # Nothing on its way is the first guess. Where another way comes with something, that is right.
                    if to not in ways:
                        ways[to] = may[0]
                    elif given[to] is not None:
                        if to in self.found or to in new:
                            continue
                    elif ways[to] in may:
                        continue
                    elif len(tried[to]) < 4 and (more := [x for x in may if x not in tried[to]]):
                        ways[to] = more[0]
                    else:
                        continue
                    tried[to].add(ways[to])
                    todo.add(to)
            # No run comes to the other posts, but the check asks of them too.
            if not todo and (left := chosen - self.found.keys()):
                ways |= dict.fromkeys(left)
                todo = left
        self.way = ways
        self.wrong = {leg: said for leg in chosen if (said := self.said(leg))}

    def said(self, leg):
        posts, out = self.legs.posts_of(leg[-1]), []
        for where, (may, (_, wrongs)) in self.found[leg]:
            if where == "nowhere" or isinstance(where, tuple) and where[1] >= len(posts):
                out.append("goes where nothing is known")
                continue
            want = None if where == "ended" else self.way.get(posts[where[1]])
            if want not in [None if x == "none" else x[1] for x in may]:
                out += [self.tell(x) for x in wrongs] or ["comes to a post with another amount on its way than is said there"]
        return list(dict.fromkeys(out))

    def tell(self, x):
        def terms(xs):
            return " + ".join(explain.term(y)[:300] for y in xs) or "0"

        if x[0] == "asks":
            return f"makes a call of which nothing is known: {explain.NAMES.get(x[1]['kind'], x[1]['kind'])} to {explain.term(x[1]['target'])[:120]}, {explain.data(x[1]['input'])[:300]}"
        if x[0] == "another":
            return f"calls DLGTE for another address than {explain.term(x[1])[:200]}: {explain.data(x[2]['input'])[:300]}"
        if x[0] == "puts":
            return f"writes, for {explain.term(x[1])[:100]}:" + "".join(f" [{explain.term(k)[:200]}] = {explain.term(v)[:200]}" for k, v in reversed(x[2]))
        what = "the sum over all accounts and the total" if x[0] == "sums" else "the collateral of an account and what DLGTE has for it"
        return f"lets {what} differ, by {terms(x[1])} against {terms(x[2])}"

    def look_who(self):
        """What there is to say against the second rule, with what is true at each post by now."""

        def one(leg, posts, tree):
            i = 0 if leg[0] == "call" else 1 + self.legs.posts_of(leg[-1]).index(leg)
            return f"(unlasting vault {posts} {self.truths(leg[-1])} {told(self.true[leg])} {MAY} {f'(some {NAMED})' if leg[-1] == self.by[OUT] else 'none'} {self.named(leg[-1])} {i} [] {tree})"

        found = self.asked("(Where × List Amiss)", one, [leg for leg in self.legs.found if leg[-1] != self.by[SEIZES]])
        self.amiss = {leg: said for leg, ways in found.items() if (said := list(dict.fromkeys(self.tell_who(x) for _, xs in ways for x in xs)))}

    def tell_who(self, x):
        if x == "untrue":
            return "comes to a post where something isn't true"
        if x[0] == "less":
            return f"may make an account's collateral less by [{explain.term(x[1])[:200]}] = {explain.term(x[2])[:300]}"
        if x[0] == "asks":
            return f"makes a call of which nothing is known, to {explain.term(x[1]['target'])[:120]}"
        if x[0] == "lost_name":
            return "comes to a post where the address that the call names isn't where it should be"
        seen = [f"{'yes' if s[2] == 'true' else 'no'} {t[:300]}" for s in x[1] if s[0] == "test" and "caller" in (t := explain.term(s[1]))]
        return "lets anyone go on" + (f", after no more than: {'; '.join(seen)}" if seen else ", and never asks who calls")

    def refusal(self):
        """What is wrong, if anything is."""
        return [f"{self.at(leg)} {x}" for found in (self.wrong, self.amiss) for leg, xs in found.items() for x in xs]

    def needs(self):
        """The data whose hashes each of the proofs compares with keys: of each way so few that its check goes through."""

        def one(rule, leg, posts, tree):
            if rule == "backed":
                ways = f"({written(way(self.way[p]) for p in self.legs.posts_of(leg[-1]))}[])"
                return f"(backed_needs vault {posts} {ways} {self.truths(leg[-1])} {told(self.true[leg])} {int(leg[0] != 'call')} {way(self.way[leg])} [] {tree})"
            i = 0 if leg[0] == "call" else 1 + self.legs.posts_of(leg[-1]).index(leg)
            return f"(lasting_needs vault {posts} {self.truths(leg[-1])} {MAY} {f'(some {NAMED})' if leg[-1] == self.by[OUT] else 'none'} {self.named(leg[-1])} {i} {told(self.true[leg])} [] {tree})"

        out = {}
        for rule in ("backed", "lasting"):
            legs_ = [leg for leg in self.legs.found if rule == "backed" or leg[-1] != self.by[SEIZES]]
            found = self.asked("(Option (List Data))", lambda *x: one(rule, *x), legs_)
            if lost := [leg for leg, ways in found.items() if "none" in ways]:
                raise ValueError(f"{self.name}: which data {self.at(lost[0])} compares isn't clear")
            out[rule] = list({text(d): d for ways in found.values() for x in ways for d in x[1]}.values())
            print(f"  {len(out[rule])} data whose hashes the proof `{rule}` compares", file=sys.stderr, flush=True)
        return out

    def prove(self):
        """Write both proofs and have both kernels check them, and the examples of the rules."""
        found, needs = self.legs, self.needs()
        certify.judge(RULE, "Examples", self.out / "examples.core.antt")

        def lists(ways, name, i):
            return f"abbrev ways{i} : List Way\nways{i} = {ways}\nabbrev truths{i} : List (List Truth)\ntruths{i} = {self.truths(name)}\n"

        def sums(name, i):
            return f"back-rule O C ord c w code table table-right closed posts{i} {found.fuel} vault ways{i} truths{i} refl refl D a few trust proofs {i} {found.calls(name)} refl refl"

        def who(name, i):
            rest = f"-rule O C ord c w code table table-right closed posts{i} {found.fuel} vault {MAY} ways{i} truths{i}"
            if name == self.by[OUT]:
                return f"takes{rest} {name} {NAMED} refl refl D a few trust E nested proofs {i} refl refl"
            return f"stays{rest} refl refl D a few trust E nested {self.by[OUT]} {NAMED} proofs {i} {found.calls(name)} refl refl"

        def check(proof, name, uses, left_out, ways, rule, goal):
            parts = legs.by_calls(found, left_out, lambda name, i: lists(ways(name), name, i), rule, goal)
            given = set(legs.START.split("from lifter.Terms use ")[1].split("\n")[0].split(", "))
            words = sorted({"got", *(x for d in needs[name] for x in heads(d))} - given)
            uses += f"from lifter.Terms use {', '.join(words)}\n" if words else ""
            listed = [n for n in (*found.functions, *found.rest) if n not in left_out]
            proofs = written(f"(posts{i}, facts_of {found.calls(n)})" for i, n in enumerate(listed))
            source = proof.format(vault=vault(needs[name]), uses=uses, proofs=proofs, fuel=found.fuel, open=" " + (", ".join(self.names[n] for n in left_out) or "none"), out=self.by[OUT], **parts)
            certify.library(self.out / name, "proof", source, contract=self.certificate, cooler=RULE)
            certify.elaborate(self.out / name)
            certify.judge(self.out / name, "Lib", self.out / f"{name}.core.antt")

        check(PROOF, "backed", USES, set(), lambda name: f"{written(way(self.way[p]) for p in found.posts_of(name))}[]", sums, "Leaves O vault D a inputs c o")
        check(PROOF_LAST, "lasting", USES_LAST, {self.by[SEIZES]}, self.named, who, f"Lasts O vault E C {MAY} {self.by[OUT]} {NAMED} a inputs c o")
        n = f"all {len(self.code):,} bytes, {len(self.names)} functions and all other calls, in {len(found.found)} legs"
        return f"{self.name}: no call brings apart the collateral of the accounts, their total and what DLGTE holds for them.\nBut for {SEIZES}, nobody's collateral is taken out without leave.\nBoth are proved for {n}."


def plant(real, base, numbers, pool):
    """Refuse the source with each of these mistakes, but not without one."""
    chosen, missed = [monocooler.MISTAKES[n] for n in numbers] or monocooler.MISTAKES, False
    for only, what, *change in [(sorted({m[0] for m in chosen}), "no mistake", "", ""), *(([m[0]], *m[1:]) for m in chosen)]:
        start = time.time()
        with tempfile.TemporaryDirectory() as t:
            try:
                made = monocooler.compiled(*change)
                said = Search(monocooler.NAME, monocooler.filled(made, base, real), monocooler.functions(made), Path(t).resolve(), pool, real, only).refusal()
                right = bool(said) == bool(change[0])
            except ValueError as e:
                said, right = [str(e)], False
        missed |= not right
        print(f"{'' if right else 'WRONG: '}{'refused' if said else 'not refused'}: {what}, in {', '.join(only)} ({time.time() - start:.0f} s)" + (f"\n    {said[0][:400]}" if said else ""), flush=True)
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("code", type=Path, metavar="CODE.hex")
    parser.add_argument("what", choices=["prove", "plant"])
    parser.add_argument("numbers", type=int, nargs="*", metavar="NUMBER")
    parser.add_argument("--keep", type=Path, help="keep the proof in this new folder")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    certify.project(RULE, "cooler")
    start = time.time()
    real, base = bytes.fromhex(a.code.read_text().strip().removeprefix("0x")), monocooler.compiled()
    if not monocooler.same(monocooler.filled(base, base, real), real):
        print("The code isn't what the source compiles to.")
        return True
    print("The code is what the source compiles to, but for the hash in the note at its end.", flush=True)
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            return plant(real, base, a.numbers, pool)
        try:
            search = Search(monocooler.NAME, real, monocooler.functions(base), (a.keep or Path(t)).resolve(), pool, real)
            if said := search.refusal():
                raise ValueError("\n".join(said))
            print(search.prove())
        except ValueError as e:
            print(f"NOT PROVED: {e}")
            return True
    print(f"{time.time() - start:.0f} seconds")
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
