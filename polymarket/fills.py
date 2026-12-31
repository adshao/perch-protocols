#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove of the bytecode of Polymarket's CTF exchange that its record of an order never goes back: once an order has begun, no call
makes what is left of it more, makes it look new again, or changes it once it is filled.

python3 polymarket/fills.py CODE.hex deployed [--only FUNCTION...] [--keep FOLDER]    the bytecode that is deployed
python3 polymarket/fills.py CODE.hex plant [NUMBER...]    mistakes in the source, one at a time

CODE.hex has the deployed bytecode, which also says what the constructor writes into the code. EXCHANGE, SOLADY and SOLC_0_8_34
name the sources and the compiler, see README.md.

The names of the functions are from the source, which `exchange.py` compiles with solc alone. Nothing of theirs is run. Nobody has to
trust what is found here: both kernels check the proof that comes out."""
import argparse, collections, difflib, json, os, pickle, shutil, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path[:0] = [str(HERE), *(str(PERCH / x) for x in ("tool", "compiler", "lifter", "prover"))]
import certify, exchange, explain, legs  # noqa: E402,E401
from legs import written  # noqa: E402
from score import functions  # noqa: E402

RULE, ROUNDS = HERE / "rule", 8
# `orderStatus` is mapping 8, and the contract has words of its own at 1, 3, 4 and 5.
# The search finds out which data the proof compares with the word of an order, and the proof lists them.
def desk(hashes=()):
    return f"record {{ orders = 8; others = {written([1, 3, 4, 5])}[]; hashes = {written(f'({text(d)})' for d in hashes)}[] }}"


def text(x):
    """A term as AnTT reads it."""
    if isinstance(x, int):
        return f"num {x}"
    if isinstance(x, str):
        return x
    return " ".join(str(a) if isinstance(a, int) else a if i == 0 else f"({text(a)})" for i, a in enumerate(x))
T, C = "src/exchange/mixins/Trading.sol", "src/exchange/CTFExchange.sol"
# In which function a mistake has to be found, what is wrong, in which file, what that says, and what it says instead.
FILLED = "        require(!filled, OrderAlreadyFilled());\n"
FITS = "        require(makingAmount <= remaining, MakingGtRemaining());\n"
PACK = "            let packed := or(shl(8, remaining), iszero(remaining))\n"
MISTAKES = [
    ("matchOrders", "a filled order can be filled again", T, FILLED, ""),
    ("matchOrders", "more can be taken than is left", T, FITS, ""),
    ("matchOrders", "one more can be taken than is left", T, "makingAmount <= remaining, Making", "makingAmount <= remaining + 1, Making"),
    ("matchOrders", "a filled order isn't marked as such", T, PACK, "            let packed := shl(8, remaining)\n"),
    ("matchOrders", "every fill starts from the whole order", T, "remaining = remaining == 0 ? order.makerAmount : remaining;", "remaining = order.makerAmount;"),
    ("matchOrders", "what is left goes up by the fill", T, "remaining = remaining - makingAmount;", "remaining = remaining + makingAmount;"),
    ("matchOrders", "what is left is written one bit too high", T, PACK, "            let packed := or(shl(9, remaining), iszero(remaining))\n"),
    ("matchOrders", "the mark is read from the wrong byte", T, "filled := and(packed, 0xff)", "filled := and(shr(8, packed), 0xff)"),
    ("matchOrders", "an order is marked as filled when it isn't", T, PACK, "            let packed := or(shl(8, remaining), gt(remaining, 0))\n"),
    ("invalidatePreapprovedOrder", "taking back an approval clears the order's status", C, "        _invalidatePreapprovedOrder(orderHash);\n", "        _invalidatePreapprovedOrder(orderHash);\n        delete orderStatus[orderHash];\n"),
    ("preapproveOrder", "approving an order again renews it", C, "        _preapproveOrder(orderHash, order);\n", "        _preapproveOrder(orderHash, order);\n        orderStatus[orderHash].filled = false;\n"),
    ("setMaxFeeRate", "an admin's setting can be put on any order", C, "        _setMaxFeeRate(rate);\n", "        _setMaxFeeRate(rate);\n        orderStatus[bytes32(rate)].remaining = uint248(rate);\n"),
]  # fmt: skip

HEAD = """from contract use table
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use atom, duo, got, input, num, recalled, reply, uno
from Prim.Native.Nat use ℕ
from latching.Latching use Desk
from latching.Unlatched use Found, unlatched
from std.List use List, [], ◌∷◌
from std.Option use none, some

"""
USES = "from lifter.World use W\nfrom lifter.Kept use facts_of\nfrom lifter.Places use Facts\nfrom latching.Latching use Desk, Keep_down, Leaves, Seen, latch-rule\n"
PROOF = f"""-- Made by `fills.py`, of {{name}}: the record of how much of an order is left never goes back.
{legs.START}
abbrev pub desk : Desk
desk = {{desk}}

-- The posts of each part of the proof, with what it knows of the call.
abbrev pub proofs : List (List Post × Facts)
proofs = {{proofs}}[]

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (a : ℕ) (others : Keep_down O desk a) where
  -- What the run hashes, of which the proof speaks: the entry of the order `a` in the mapping, and the data in `desk.hashes` in
  -- the scenes of the legs of `proofs` where this run comes.
  abbrev pub inputs : ℕ → ℕ → Type 0
  inputs = Seen O C ord c w code table {{fuel}} desk a proofs
{{lemmas}}
  -- `a` is any order's hash. Whatever a call does, if the order had begun before it, then once the call ends without being undone
  -- the order still has, no more is left of it than was, and if it was filled its word is the same. Or two inputs of `inputs`
  -- that differ have hashes that are the same, or almost so, or one has a hash that is almost a word of the contract's own. Of an
  -- order that hasn't begun, this says nothing, nor does it say that all money that moves is taken off what is left. Calls that
  -- others make in between are such calls too, which is why that is asked of them.
  pub latched : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Leaves O desk a inputs c o
  latched = {{whole}}
"""


class Cut(legs.Legs):
    """The legs, cut from the start at these places, so that these need not be found out again."""

    first = None

    def __init__(self, *a, known_cuts=None, **k):
        self.first = known_cuts or {}
        super().__init__(*a, **k)

    def settle(self, todo):
        first, self.first = self.first, {}
        for name, labels in first.items():
            if name in self.graphs:
                self.cuts[name] = self.graphs[name][0].turns()[0] | labels
        super().settle(todo)


def shapes(code):
    """The blocks, each as where it is and what it does, but for the numbers that may be places."""
    return [(b.at, tuple((i[0], i[1], None if i[0] == "push" and i[1] == 2 else i[2:]) if len(i) > 2 else i for i in b.code)) for b in certify.spans(code)]


def moved(labels, old, new):
    """Where these blocks of one code are in another that differs little."""
    a, b = shapes(old), shapes(new)
    same = difflib.SequenceMatcher(None, [x[1] for x in a], [x[1] for x in b], autojunk=False)
    at = {a[m.a + i][0]: b[m.b + i][0] for m in same.get_matching_blocks() for i in range(m.size)}
    return {at[x] for x in labels if x in at}


class Search:
    def __init__(self, name, code, names, out, pool, rounds=ROUNDS, only=None, cuts=None):
        self.name, self.code, self.names, self.out, self.pool = name, code, names, out, pool
        self.certificate = out / "certificate"
        certify.certify(code, None, self.certificate)
        self.open = {n for n in names if only and names[n].split("(")[0] not in only}
        start = time.time()
        self.legs = Cut(self.certificate, out / "legs", code, list(names), pool, rest=True, but=self.open, known_cuts=cuts)
        if self.legs.deep:
            raise ValueError(f"{name}: {', '.join(names.get(n, n) for n in self.legs.deep)} can't be followed")
        self.found, self.wrong = {}, {}
        todo = {leg[-1] for leg in self.legs.found}
        for left in reversed(range(rounds)):
            self.ask(todo)
            self.wrong = {leg: bad for leg, ways in self.found.items() if (bad := [w for w in ways if w[0] == "nowhere" or w[1]])}
            pickle.dump(self.wrong, open(out / "wrong.pickle", "wb"))
            print(f"  {time.time() - start:.0f} s, {len(self.legs.found)} legs, not right in", dict(collections.Counter(f"{self.names.get(leg[-1], leg[-1])} {leg[0]}" for leg in self.wrong)), file=sys.stderr, flush=True)
            # A leg may begin where too little is known. Then the runs are cut elsewhere.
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
        chosen = {leg for leg in self.legs.found if leg[-1] in names}
        for leg in chosen:
            if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")
        folder = Path(tempfile.mkdtemp(dir=self.out))
        found = legs.Asked(self.legs, folder, self.pool, latching=RULE).ask(
            HEAD + f"desk : Desk\ndesk = {desk()}\n",
            lambda x: f"found : List (List Found)\nfound = {x}[]\n",
            lambda leg, posts, tree: f"(unlatched desk {posts} {int(leg[0] != 'call')} [] {tree})",
            legs=chosen,
        )
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in found.items() if ways is None]:
            raise ValueError(f"{self.name}: {self.at(lost[0])} takes too long")
        # Pairs of pairs come out one in the other.
        found = {leg: [flat(w) for w in ways] for leg, ways in found.items()}
        self.found = {leg: ways for leg, ways in self.found.items() if leg[-1] not in names} | found

    def refusal(self, full=False):
        out = [f"{self.name}: an order's word may be changed wrongly in " + ", ".join(sorted({f"`{self.names.get(leg[-1], leg[-1])}`" for leg in self.wrong}))]
        for leg, ways in list(self.wrong.items())[: None if full else 3]:
            for w in ways[: None if full else 1]:
                out.append(f"{self.at(leg)} {w[0]}")
                for x in w[1]:
                    out.append(f"    storage[{explain.term(x[1])[:300]}] = {explain.term(x[2])[:500]}, where there was {explain.term(x[3][1])[:300] if isinstance(x[3], tuple) and len(x[3]) > 1 else 'something unknown'}" if isinstance(x, tuple) and len(x) > 2 else f"    {x}")
                if full:
                    out += [f"      {'yes' if s[2] == 'true' else 'no '} {explain.term(s[1])[:220]}" if s[0] == "test" else f"      {s[0]}" for s in w[2]]
        return "\n".join(out)

    def prove(self):
        if self.wrong:
            raise ValueError(self.refusal())
        found = self.legs

        hashes = list({text(d): d for ways in self.found.values() for w in ways for d in (w[3] or [])}.values())
        names = [n for n in (*found.functions, *found.rest) if n not in self.open]
        proofs = written(f"(posts{i}, facts_of {found.calls(name)})" for i, name in enumerate(names))

        def rule(name, i):
            return f"latch-rule O C ord c w code table table-right closed posts{i} {found.fuel} desk a refl others proofs {i} {found.calls(name)} refl refl"

        parts = legs.by_calls(found, self.open, lambda name, i: "", rule, "Leaves O desk a inputs c o")
        out = self.out / "latched"
        said = " none" if not self.open else " " + ", ".join(sorted(self.names[n] for n in self.open))
        given = set(legs.START.split("from lifter.Terms use ")[1].split("\n")[0].split(", "))
        words = sorted({x for d in hashes for x in heads(d)} - given)
        uses = USES + (f"from lifter.Terms use {', '.join(words)}\n" if words else "")
        source = PROOF.format(name=self.name, desk=desk(hashes), uses=uses, open=said, proofs=proofs, fuel=found.fuel, **parts)
        certify.library(out, "proof", source, contract=self.certificate, latching=RULE)
        print(f"  {len(hashes)} data whose hashes the proof compares", file=sys.stderr, flush=True)
        certify.elaborate(out)
        certify.judge(out, "Lib", self.out / "latched.core.antt")
        return f"{self.name}: no call makes an order's record go back. Proved for all {len(self.code):,} bytes, in {len(found.found)} legs" + (f", BUT ONLY FOR CALLS THAT AREN'T TO {len(self.open)} FUNCTIONS" if self.open else "")


def heads(x):
    """The constructors in a term."""
    if isinstance(x, str):
        yield x
    elif isinstance(x, tuple):
        yield x[0]
        for a in x[1:]:
            yield from heads(a)


def flat(w):
    """Where a way goes, the wrong writes, the steps and the data: pairs of pairs come out one in the other."""
    to, rest = w[0], w[1:]
    while len(rest) < 3:
        rest = (*rest[:-1], *rest[-1])
    bad, way, data = rest
    return (to if isinstance(to, str) else to[0] if len(to) == 1 else to, bad, way, data)


def cuts_for(code, names, real):
    """The cuts that `cuts.json` has for the deployed code, where they are in this one."""
    known = json.loads((HERE / "cuts.json").read_text()) if (HERE / "cuts.json").exists() else {}
    return {n: moved(known[s.split("(")[0]], real, code) for n, s in names.items() if s.split("(")[0] in known}


def names_of(made):
    return {n: signature for signature, n, _ in functions(made["abi"])}


def attempt(mistake, pool, real):
    only, _, file, old, new = mistake
    hits = []

    def change(n, text):
        if n != file:
            return text
        hits.append(text.count(old))
        return text.replace(old, new)

    try:
        made = exchange.compiled(change)
    except ValueError as e:
        return "compile: " + str(e)[:300]
    if hits != [1]:
        return f"the text is there {hits} times"
    with tempfile.TemporaryDirectory() as t:
        try:
            code = bytes(filled(made, real))
            cuts = cuts_for(code, names_of(made), real)
            # With the cuts of the unchanged source one round says enough, if what is refused is a write over a word that is known.
            for rounds in (1, 3):
                s = Search("CTFExchange", code, names_of(made), Path(t) / str(rounds), pool, rounds=rounds, only={only}, cuts=cuts)
                known = [(leg, x) for leg, ways in s.wrong.items() for w in ways for x in w[1] if isinstance(x, tuple) and len(x) > 3 and isinstance(x[3], tuple) and len(x[3]) > 1]
                if known or not s.wrong:
                    break
            if known:
                leg, x = known[0]
                lost = sum(map(len, json.loads((HERE / "cuts.json").read_text()).values())) - sum(map(len, cuts.values()))
                return f"refused in `{only}`, from {leg[0]} on: storage[{explain.term(x[1])[:90]}] = {explain.term(x[2])[:260]}, where there was {explain.term(x[3][1])[:90]} ({lost} cuts not found again)"
        except ValueError as e:
            return f"broken: {str(e)[-300:]}"
        return "refused, as " + " | ".join(x.strip() for x in s.refusal().splitlines()[:3])[:420] if s.wrong else f"not noticed in {only}"


def filled(made, real):
    """The compiled code with the constructor's numbers. Their places differ from the deployed code's, so they are found by name."""
    import re
    base = exchange.compiled()["evm"]["deployedBytecode"]["immutableReferences"]
    code = bytearray.fromhex(re.sub("[^0-9a-f]", "0", made["evm"]["deployedBytecode"]["object"]))
    # A changed source has the same constructor's numbers in the same order, though the compiler counts them otherwise.
    mine = made["evm"]["deployedBytecode"]["immutableReferences"]
    for (_, a), (_, b) in zip(sorted(base.items(), key=lambda x: int(x[0])), sorted(mine.items(), key=lambda x: int(x[0])), strict=True):
        word = real[a[0]["start"] : a[0]["start"] + 32]
        for p in b:
            code[p["start"] : p["start"] + 32] = word
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("code", type=Path, metavar="CODE.hex")
    parser.add_argument("what", choices=["deployed", "plant"])
    parser.add_argument("more", nargs="*", metavar="NUMBER")
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--keep", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--full", action="store_true", help="show all of what isn't right")
    a = parser.parse_args()
    explain.STEPS, explain.SECONDS = 100_000_000, 1200
    certify.project(RULE, "latching")
    real = bytes.fromhex(a.code.read_text().strip().removeprefix("0x"))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(a.jobs) as pool:
        if a.what == "plant":
            mistakes = [MISTAKES[int(n)] for n in a.more] or MISTAKES
            made = exchange.compiled()
            assert filled(made, real) == exchange.like(real, made)
            s = Search("CTFExchange", bytes(filled(made, real)), names_of(made), Path(t), pool, rounds=3, only={m[0] for m in mistakes}, cuts=cuts_for(bytes(filled(made, real)), names_of(made), real))
            print("REFUSED WITHOUT A MISTAKE: " + s.refusal() if s.wrong else "The unchanged source isn't refused.", flush=True)
            missed = bool(s.wrong)
            for m in mistakes:
                said = attempt(m, pool, real)
                missed |= not said.startswith("refused")
                print(f"{said if said.startswith('refused') else said.upper()}: {m[1]}", flush=True)
            return missed
        code = real
        made = exchange.compiled()
        like = exchange.like(code, made)
        # The last 53 bytes are the compiler's note about the source, which is never run.
        print("The code is what the source compiles to, but for the hash in the note at its end" if like[:-53] == code[:-53] and len(like) == len(code) else "THE CODE ISN'T WHAT THE SOURCE COMPILES TO", flush=True)
        folder = (a.keep or Path(t)).resolve()
        try:
            s = Search("CTFExchange", code, names_of(made), folder / "proof", pool, only=set(a.only or ()) or None, cuts=cuts_for(code, names_of(made), real))
            (folder / "cuts.json").write_text(json.dumps({s.names[n].split("(")[0]: sorted(x) for n, x in s.legs.cuts.items() if n in s.names}))
            if s.wrong:
                print("NOT PROVED: " + s.refusal(a.full), flush=True)
                return True
            print(collections.Counter(s.names.get(leg[-1], leg[-1]) for leg in s.legs.found), flush=True)
            print(s.prove(), flush=True)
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
