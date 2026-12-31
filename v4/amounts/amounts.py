#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove that no call leaves Uniswap v4's manager with less than it owes, in any currency, of the original's bytecode, as Solidity
makes it, for each function that isn't named in `LEFT`.

V4_CORE=path/to/v4-core SOLMATE=path/to/solmate python3 v4/amounts/amounts.py WHAT

original [--keep FOLDER]    the proof
look FUNCTION...            only ask whether all is booked in these functions
plant [NUMBER...]           plant mistakes in the original, one at a time, and see that the proof then fails
example                     a world in which all holds that the rule asks of others, and one in which its exception is false

The rule is in `rule/src/Booking.antt`. This script asks AnTT what each leg makes of the funds. Where a leg begins between two
halves of a booking, such as after a debt was raised and before the claims for it are burnt, it cuts elsewhere. It also finds out
which hashes the proof compares with other keys, and the proof lists what they are of. Nothing of this has to be trusted, as both
kernels check the proof that comes out.
"""

import argparse
import collections
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent))

import settling  # noqa: E402  (it adds Perch's folders to the path)
import certify  # noqa: E402
import explain  # noqa: E402
import legs  # noqa: E402
import refuse  # noqa: E402
from keccak import keccak  # noqa: E402
from legs import written  # noqa: E402

RULE = HERE / "rule"
COUNT, LOCK, (RESERVES, CURRENCY) = settling.COUNT, settling.LOCK, settling.OTHERS
# In storage, the owner is at 0, the controller of the fees at 2, the claims are in the mapping at 4 and the pools in that at 6.
CLAIMS, NUMBERS = 4, [0, 2, 4, 6, COUNT, LOCK, RESERVES, CURRENCY]
# The function by which `unlock` calls its caller back.
BACK = written([int.from_bytes(keccak(b"unlockCallback(bytes)")[:4], "big")]) + "[]"
# What the theorem leaves out: the pools' own functions, which change what the pools have.
LEFT = ["swap", "modifyLiquidity", "donate", "collectProtocolFees", "initialize"]
ROUNDS = 4


def desk(hashes=()):
    """The search finds out which data the proof compares with other keys, and the proof lists them."""
    return f"record {{ currency = {CURRENCY}; noted = {RESERVES}; claims = {CLAIMS}; numbers = {written(NUMBERS)}[]; hashes = {written(f'({text(d)})' for d in hashes)}[] }}"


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


HEAD = f"""from contract use table
from booking.Funds use Desk
from booking.Unbooked use Found, unbooked
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use atom, duo, got, input, num, recalled, reply, uno
from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌
from std.Option use none, some

desk : Desk
desk = {desk()}
back : List ℕ
back = {BACK}
"""
USES = """from booking.Booking use Keep_funds, Leaves, Seen, booking-rule, if_in
from booking.Funds use Desk, Everybody, Funded, View, claimed, due_at
from booking.Locked use from-start-to-end, view
from lifter.Entries use Odd_in
from lifter.Kept use facts_of
from lifter.Places use Facts
from lifter.World use W, gives_back
from Prim.Native.Nat use ◌+◌, ◌^◌, ◌<◌, ◌≤◌
from std.Logic use ◌⊎◌
"""

PROOF = f"""-- Made by `amounts.py`, of {{name}}: no call leaves the contract with less than it owes, unless it is to a function left out.
{legs.START}
abbrev pub desk : Desk
desk = {{desk}}
abbrev pub back : List ℕ
back = {BACK}

-- The posts of each part of the proof, with what it knows of the call.
abbrev pub proofs : List (List Post × Facts)
proofs = {{proofs}}[]

-- What the run hashes, of which the proof speaks: the data in `desk.hashes`, in the scenes of the legs of `proofs` where this run
-- comes.
abbrev pub inputs : {{{{Rest : Type 0}}}} → (O : Outside Rest) → (C : Call) → Ordinary O C → (c : Chain Rest) → Words c → ℕ → ℕ → Type 0
inputs O C ord c w = Seen O C ord c w code table {{fuel}} desk proofs

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c)
    (V : View Rest) (few : V.currency < 2 ^ 160) (others : Keep_funds O desk V back C.self) (before : Funded O desk V c (if_in V.currency 0 C.value)) where
{{lemmas}}
  -- Take any currency. If the contract has all of it that it owes to everybody and has to keep for others, besides the ether that
  -- comes with this call, and if what it noted of it is right, then so it is once the call ends without being undone. Or two
  -- different inputs, one of `inputs` and the other of `inputs` or of `Everybody` in this currency, have hashes that are the same or
  -- almost so, or one of these has a hash that is almost one of `desk.numbers`. The call may be to any function that `functions`
  -- doesn't mark as left out, or to none.
  pub funded : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves O desk V (inputs O C ord c w) o
  funded = {{whole}}

-- The same for a whole transaction that is one such call, together with the rule in `v4/rule/src/Settling.antt`, which says that no
-- address gets or owes anything when it ends. If the contract had all claims to a currency before, what belongs to others and
-- the ether that came, but for some `lack`, then it has all claims and what belongs to others after, but for as much. The exception
-- is that of `funded`, of the same inputs.
pub transaction : {{{{Rest : Type 0}}}} → (O : Outside Rest) → (C : Call) → (ord : Ordinary O C) → (c : Chain Rest) → (w : Words c) → (X : ℕ) → X < 2 ^ 160 → (wealth theirs : Rest → ℕ) → (lack : ℕ) →
  Keep_funds O desk (view X wealth theirs lack) back C.self → ((i : ℕ) → c.transient i ≡ 0) →
  theirs c.rest + claimed O desk.claims X c.storage + if_in X 0 C.value ≤ wealth c.rest + lack →
  To_none (left_out functions) C → (m n b : ℕ) → (d : Chain Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended (gives_back n b d) →
  ((a : ℕ) → a < 2 ^ 160 → Odd_in O (inputs O C ord c w) (Everybody O desk.claims X) desk.numbers ⊎ (d.transient (due_at O X a) ≡ 0)) →
  Odd_in O (inputs O C ord c w) (Everybody O desk.claims X) desk.numbers ⊎ (theirs d.rest + claimed O desk.claims X d.storage ≤ wealth d.rest + lack)
transaction O C ord c w X few wealth theirs lack others blank enough fine m n b d ran unowed =
  from-start-to-end O desk X wealth theirs lack c d (Odd_in O (inputs O C ord c w) (Everybody O desk.claims X) desk.numbers) blank (if_in X 0 C.value) enough
    (λ before. funded O C ord c w (view X wealth theirs lack) few others before fine m (gives_back n b d) ran) unowed
"""


class Search:
    """Where to cut the runs of each function so that all is booked at each post."""

    def __init__(self, name, code, names, out, pool, rounds=ROUNDS, only=None):
        self.name, self.code, self.names, self.out, self.pool = name, code, names, out, pool
        self.certificate = out / "certificate"
        certify.certify(code, None, self.certificate)
        self.open = {n for n, x in names.items() if (x.split("(")[0] in LEFT if only is None else x.split("(")[0] not in only)}
        self.legs = legs.Legs(self.certificate, out / "legs", code, list(names), pool, rest=only is None, but=self.open)
        self.found, self.wrong = {}, {}
        todo = {leg[-1] for leg in self.legs.found}
        for left in reversed(range(rounds)):
            if set(self.legs.deep) - self.open:
                raise ValueError(f"{name}: {', '.join(names.get(n, str(n)) for n in set(self.legs.deep) - self.open)} can't be followed")
            self.ask(todo)
            avoid = self.settle()
            if not avoid or not left:
                return
            if left < rounds - 1:
                # One cut less didn't do. Then follow all of the function at once, but for its loops.
                avoid = {name: {label for label, _ in self.legs.graphs[name][1]} - self.legs.graphs[name][0].turns()[0] for name in avoid}
            self.legs.again(avoid)
            todo = set(avoid)

    def at(self, leg):
        return f"`{self.names.get(leg[-1], leg[-1])}`" + ("" if leg[0] == "call" else f", from {leg[0]} on")

    def ask(self, names):
        chosen = {leg for leg in self.legs.found if leg[-1] in names}
        for leg in chosen:
            if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")
        folder = Path(tempfile.mkdtemp(dir=self.out))
        found = legs.Asked(self.legs, folder, self.pool, booking=RULE).ask(
            HEAD, lambda x: f"found : List (List Found)\nfound = {x}[]\n", lambda leg, posts, tree: f"(unbooked desk back {posts} {int(leg[0] != 'call')} [] {tree})", legs=chosen
        )
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in found.items() if ways is None]:
            raise ValueError(f"{self.name}: {self.at(lost[0])} takes too long")
        self.found = {leg: ways for leg, ways in self.found.items() if leg[-1] not in names} | found

    def settle(self):
        """Which legs aren't right, and which cuts may be why."""
        self.wrong, avoid = {}, collections.defaultdict(set)
        for leg, ways in self.found.items():
            posts, bad = self.legs.posts_of(leg[-1]), []
            for where, then in ways:
                known = where == "ended" or where[0] == "post" and where[1] < len(posts)
                if then[0] == "right" and known:
                    continue
                bad.append((where, then))
                for cut in {leg[0], where[2] if known and where != "ended" else "call"} - {"call"}:
                    if cut not in self.legs.graphs[leg[-1]][0].turns()[0] | self.legs.avoid[leg[-1]]:
                        avoid[leg[-1]].add(cut)
            if bad:
                self.wrong[leg] = bad
        return avoid

    def told(self, way):
        """A way that isn't right, for a reader."""
        where, then = way
        lines = [f"  a run {'ends' if where == 'ended' else f'goes on at {where[2]}' if where[0] == 'post' else 'goes where nothing is known'}"]
        if then == "lost" or then[0] == "right":
            return lines
        for step in reversed(then[1]):
            if step[0] == "test":
                lines.append(f"    {explain.term(step[1])[:240]} is {'not ' if step[2] == 'true' else ''}zero")
            elif step[0] == "call":
                q = step[2]
                lines += self.writes(step[3]) + [f"    calls {explain.term(q['target'])[:90]} with {explain.term(q['value'])[:60]} wei, {str(q['input'])[:200]}"]
        return lines + self.writes(then[2])

    def writes(self, chain):
        return [f"    {kind}[{explain.term(k)[:160]}] = {explain.term(v)[:240]}" for kind, xs in (("transient", chain["passing"]), ("storage", chain["stored"])) for k, v in reversed(xs)]

    def refusal(self, long=False):
        who = ", ".join(sorted({f"`{self.names.get(leg[-1], leg[-1])}`" for leg in self.wrong}))
        return f"{self.name}: money may go unbooked in {who}" + ("\n" + "\n".join(line for leg, bad in list(self.wrong.items())[:3] for line in [f"{self.at(leg)}:", *self.told(bad[0])]) if long else "")

    def prove(self):
        """Write the proof and have both kernels check it."""
        if self.wrong:
            raise ValueError(self.refusal(True))
        found = self.legs
        hashes = list({text(d): d for ways in self.found.values() for _, then in ways for d in then[1]}.values())
        names = [n for n in (*found.functions, *found.rest) if n not in self.open]
        proofs = written(f"(posts{i}, facts_of {found.calls(name)})" for i, name in enumerate(names))

        def rule(name, i):
            return f"booking-rule O C ord c w code table table-right closed posts{i} {found.fuel} desk omega omega omega back refl V few others before proofs {i} {found.calls(name)} refl refl"

        parts = legs.by_calls(found, self.open, lambda name, i: "", rule, "Leaves O desk V (inputs O C ord c w) o")
        given = set(legs.START.split("from lifter.Terms use ")[1].split("\n")[0].split(", "))
        words = sorted({x for d in hashes for x in heads(d)} - given)
        uses = USES + (f"from lifter.Terms use {', '.join(words)}\n" if words else "")
        out = self.out / "funded"
        left = ", ".join(self.names[n].split("(")[0] for n in self.names if n in self.open)
        certify.library(out, "proof", PROOF.format(name=self.name, desk=desk(hashes), uses=uses, open=f" {left}", proofs=proofs, fuel=found.fuel, **parts), contract=self.certificate, booking=RULE)
        certify.elaborate(out)
        certify.judge(out, "Lib", self.out / "funded.core.antt")
        return f"{self.name}: no call leaves less than is owed. Proved for all {len(self.code):,} bytes but {left}, in {len(found.found)} legs, with {len(hashes)} data whose hashes it compares"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["original", "look", "plant", "example"])
    parser.add_argument("some", nargs="*", help="which mistakes, or for `look` which functions")
    parser.add_argument("--keep", type=Path, help="put everything in this new folder")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    certify.project(RULE, "booking")
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            import planted

            return planted.plant(a.some, pool)
        if a.what == "example":
            for module in ("Example", "Apart"):
                certify.judge(RULE, module, Path(t) / f"{module.lower()}.core.antt")
                print(f"both kernels accept `{module}.antt`", flush=True)
            return False
        folder, start = (a.keep or Path(t)).resolve() / a.what, time.time()
        try:
            code, names = settling.compiled(folder)
            search = Search("PoolManager", code, names, folder / "proof", pool, only=set(a.some) or None)
            print(f"{len(search.legs.found)} legs, {time.time() - start:.0f} s", flush=True)
            print(search.refusal(True) if search.wrong else "all is booked", flush=True) if a.what == "look" else print(search.prove(), f"{time.time() - start:.0f} s", flush=True)
        except ValueError as e:
            print(f"NOT PROVED: {e}", flush=True)
            return True
    return False


if __name__ == "__main__":
    # The terms are deep.
    sys.setrecursionlimit(1_000_000)
    threading.stack_size(512 << 20)
    result = []
    thread = threading.Thread(target=lambda: result.append(main()))
    thread.start()
    thread.join()
    sys.exit(not result or bool(result[0]))
