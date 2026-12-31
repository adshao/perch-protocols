# SPDX-License-Identifier: Apache-2.0
"""What a call may write and whom it may ask for what, by a list for each function: finds the proof that a contract does nothing
else, and has both kernels check it. The rule is in `rule/src/Rights.antt`, and the lists are in `of_pool.py` and `of_tokens.py`.

Nothing here has to be trusted but the lists, which the statement of the proof repeats."""

import collections
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "aave-v3/pool"))
import rising  # noqa: E402
from rising import certify, legs, text, written  # noqa: E402

RULE, PARTS = HERE / "rule", HERE / "parts"
ANY = "anything"


# How AnTT writes the names of `Rights.antt`.
def number(n):
    return f"number {n}"


def address(i):
    return f"address {4 + 32 * i}"


def word(i):
    return f"word {4 + 32 * i}"


caller = "caller"


def place(n):
    return f"place ({n})"


def entry_of(m, a):
    return f"entry_of ({number(m)}) ({a})"


def of_any(m):
    return f"entry_of_any ({number(m)})"


def write(base, behind=0, how="anyhow"):
    return f"record {{ base = {base}; behind = {behind}; how = {how} }}"


def request(function, to, *words, kind=241):
    return f"record {{ kind = {kind}; to = {to}; function = {function}; words = {written(f'({w})' for w in words)}[] }}"


def says(n):
    return f"says ({n})"


def held(base, j):
    """The address that the storage holds so far behind a place."""
    return f"held_at ({base}) {j}"


def under(m, a, b):
    """What `a` lets `b` do."""
    return f"entry_under ({number(m)}) ({a}) ({b})"


def signed(who, *words):
    return f"signed_by ({who}) ({written(f'({w})' for w in words)}[])"


legs.SOURCE = legs.SOURCE.replace("from lifter.Terms use atom, duo, got, input, num, recalled, reply, uno", "from lifter.Terms use asked, atom, duo, empty, got, hashed, input, num, part, recalled, reply, uno")
HEAD = """from contract use table
from Prim.Native.Nat use ℕ
from lifter.Kept use any_to, calls_to, facts_of, no_bytes, to_others, too_short
from lifter.Legs use Post, first_leg, leg_from
from lifter.Terms use Exp, asked, atom, duo, empty, got, hashed, input, num, part, recalled, reply, uno
from rights.Rights use Given, Rights, Tags, address, anyhow, anything, caller, entry_of, entry_of_any, entry_under, falls, held_at, lowered_by, more, number, no_more, on_chain, place, points_to, rises, says, signed_by, within, word
from rights.Wanting use Found, wanting
from std.Bool use Bool, false, true
from std.List use List, [], ◌∷◌
from std.Option use Option, none, some

"""
USES = """from lifter.Kept use facts_of
from rights.Rights use By, Ends, Goes, Kept_by, Holds, Numbers, Rights, Tags, address, anyhow, anything, caller, entry_of, entry_of_any, entry_under, falls, for-caller, goes, held_at, lowered_by, more, number, no_more, only-rule, on_chain, place, points_to, right-rule, rises, says, signed_by, two_places, within, word
from lifter.Terms use got, long, recalled
"""
PROOF = f"""-- Made by `sparklend/rights/rights.py`: all that a call of {{name}} may write or ask for.
{legs.START}
-- What has to be so of the calls to some functions: what their first words are, such as the numbers of the pool's mappings, which
-- whoever runs a library has to give it, and that this is the chain for which a token was made, or that two places aren't one.
abbrev pub Given : {{{{Rest : Type 0}}}} → Outside Rest → Call → Chain Rest → Type 0
Given O C c = {{given}}

-- For each kind of calls: that each listed write and each listed request keeps to the relation, if the call isn't undone for its caller.
abbrev pub Kept : {{{{Rest : Type 0}}}} → Outside Rest → Call → Chain Rest → (Chain Rest → Chain Rest → Type 0) → Type 0
Kept O C c Fine = {{kept}}

mod _ {{{{Rest : Type 0}}}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (given : Given O C c) (Fine : Chain Rest → Chain Rest → Type 0) (keeps : Kept O C c Fine) where
{{lemmas}}
  -- A call that ends does nothing but what is listed for it, one after the other: it keeps to every relation to which that keeps.
  -- Left out:{{open}}
  pub by-right : {{but}}To_none (left_out functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → Goes O C Fine c o
  by-right = {{whole}}
"""


def shown(b):
    """A write or a request as it is in the code."""
    if b[0] == "requests":
        q = b[1]
        return f"asks {q['kind']}, to {text(q['target'])[:300]}, with {text(q['input'])[:900]}"
    return " ".join(text(x) for x in b)[:900]


def spoken(x):
    """The words in a term of which a post might speak: of the stack, by a number from 0 on, and of memory."""
    if isinstance(x, dict):
        for a in x.values():
            yield from spoken(a)
    elif isinstance(x, (tuple, list)):
        if x and x[0] == "got" and isinstance(x[1], int):
            yield x
        elif x[:2] == ("reply", 0) and isinstance(x[2], int) and x[2] != 64:
            yield x
        elif x and x[0] == "recalled" and x[1][0] == "got":
            yield ("recalled", ("duo", 1, ("num", 0), x[1]))
        elif x and x[0] == "recalled" and x[1][:2] == ("duo", 1) and x[1][2][0] == "num" and (x[1][3][0] == "got" or x[1][3][:2] == ("reply", 0)):
            yield x
        else:
            for a in x:
                yield from spoken(a)


class TooLong(ValueError):
    """A leg that AnTT can't say anything of in the steps that it has."""


class Search:
    """The legs of a contract, what words are at its posts, and what is wrong with each leg by the rule."""

    # What `rising.py` knows of the functions, and behind what number free memory begins once a function has made its records, so
    # that nothing new is written over what they say.
    about, frame = rising, {}

    def known(self, function):
        """The facts with which a call begins."""
        return [(f"input (num {i})", x) for i, x in self.about.numbers(function)]

    def who(self, function):
        """Whose calls alone aren't undone."""
        return "none"

    def ground(self, function):
        """What has to be known of the world."""
        return "no_more"

    def __init__(self, name, folder, named, pool, rights, only=None, rounds=rising.ROUNDS):
        # With `only`, the proof leaves out all functions but these, by name.
        self.name, self.folder, self.names, self.rights = name, folder, named, rights
        self.out, self.pool = folder / name, pool
        self.certificate = self.out / "certificate"
        code = bytes.fromhex((folder / f"{name}.hex").read_text())
        certify.certify(code, None, self.certificate)
        self.code = code
        about = self.about
        known = {n: self.known(f) for n, f in named.items()}
        # Where a request's words are written, so that they can be read again: free memory begins behind what has a place of its own.
        stack = [f"got {j}" for j in range(2, 2 + rising.DEPTH)]
        # A liquidation has more words on the stack than others.
        deep = {n: ("reply 0 64", *(f"got {j}" for j in range(2, 45 if f in ("executeLiquidationCall", "executeFlashLoan") else 2 + rising.DEPTH))) for n, f in named.items()}
        more = {n: [(x.format(e), 0) for x in rising.PLACES for e in deep[n]] + [(f"duo 16 ({e}) (num {self.frame[f]})", 0) for e in deep[n] if f in self.frame]
                + [(f"reply 0 {at}", x) for at, x in about.HOLDS.get(f, {}).items()] for n, f in named.items() if self.rights.get(f, ([], []))[1] or f in self.frame}
        # The debt's record in a liquidation is read by its place, which is in memory: what is written before it and behind it is elsewhere.
        for n, f in named.items():
            for at, x in about.HOLDS.get(f, {}).items():
                more[n] += [(f"duo 16 (reply 0 {at}) (num {x})", 0), (f"duo 16 (reply 0 64) (duo 1 (num 576) (reply 0 {at}))", 0)]
        # Behind a request's first words these write a list, or bytes, of any length. Then a post has to say that the words are there.
        ahead, memory = {}, {}
        for n, f in named.items():
            if f in about.MOVING:
                ahead[n] = 4 + 32 * max((q.split("words = ")[1].count(" ∷ ") for q in self.rights[f][1]), default=0)
                more[n] += [(x, 0) for x in rising.COUNTED] + [(f"duo 16 ({x}) (duo 1 (num {ahead[n]}) (reply 0 64))", 0) for x in stack]
                more[n] += rising.copies(*about.COPIED.get(f, ((), (), ())), stack[:12])
                # A record that is worked with, somewhere on the stack: free memory begins behind it.
                if f in ("executeFlashLoan", "executeFlashLoanSimple"):
                    # Where it says in memory that the bytes are which the loan passes on: in the last word but one or in the fourth.
                    at = 288 if f == "executeFlashLoan" else 224
                    more[n] += rising.records(about.RECORD["executeFlashLoan"][1], (at,), stack)
                    more[n] += [(f"duo 16 (reply 0 64) (duo 1 (num {k}) ({x}))", 0) for x in stack for k in (192, 544)]
                    more[n] += [("reply 0 224", 352)] * (f == "executeFlashLoanSimple")
                    # What the repayment works with, in the order in which it is made: the loan's record, the asset's, and that for the treasury.
                    more[n] += [(f"duo 16 (got {i}) (duo 1 (num 192) (got {i + 4}))", 0) for i in range(2, 24)]
                    more[n] += [(f"duo 16 (got 3) (duo 1 (num {k}) (got {j}))", 0) for j, k in ((4, 576), (10, 576), (8, 192), (14, 192))]
                    more[n] += [("duo 16 (got 12) (duo 1 (num 0) (got 6))", 0), ("duo 16 (got 6) (duo 1 (num 192) (got 16))", 0)]
                memory[n] = [(4, "reply 0 64", 0), *((32, "reply 0 64", at) for at in range(4, ahead[n], 32))]
                memory[n] += [(32, x, about.RECORD[f][0]) for x in stack[:9] if f in about.RECORD]
                memory[n] += [(32, f"reply 0 {at}", 0) for at in about.COPIED.get(f, ((), (), ()))[2] if about.COPIED[f][0]]
        self.open = {n for n, f in named.items() if f in about.LEFT_OUT or only and f not in only}
        self.legs = legs.Legs(self.certificate, self.out / "legs", code, list(named), pool, rest=True, known=known, more=more, memory=memory, but=self.open)
        # Of which words each post speaks, what these are, and what is found of each leg.
        self.of, self.tags, self.found, self.called = collections.defaultdict(list), {}, {}, {}
        names = {leg[-1] for leg in self.legs.found}
        for left in reversed(range(rounds)):
            self.settle(names)
            # Where a leg begins between writing a request's words to memory and making it, nothing says what they are. Then cut elsewhere.
            avoid = collections.defaultdict(set)
            for leg in (leg for leg, bad in self.wrong.items() if bad and leg[0] != "call"):
                if leg[0] not in self.legs.graphs[leg[-1]][0].turns()[0] | self.legs.avoid[leg[-1]]:
                    avoid[leg[-1]].add(leg[0])
            if not avoid or not left:
                break
            self.legs.again(avoid)
            names = set(avoid)

    @property
    def wrong(self):
        said = self.said()
        return {leg: [b for bads, _ in ways for b in bads if text(b) != text("uncalled") or not said.get(leg)] for leg, ways in self.found.items()}

    def said(self):
        """Which posts can say that only the one comes there who may call."""
        said = {post: True for ways in self.called.values() for post, _ in ways}
        while lost := {post for leg, ways in self.called.items() for post, known in ways if said[post] and not known and not said.get(leg)}:
            said |= dict.fromkeys(lost, False)
        return said

    def at(self, leg):
        return f"`{self.names.get(leg[-1], leg[-1])}`" + ("" if leg[0] == "call" else f", from {leg[0]} on,")

    def right(self, name):
        writes, requests = self.rights.get(self.names.get(name), ([], []))
        return f"record {{ writes = {written(f'({w})' for w in writes)}[]; requests = {written(f'({q})' for q in requests)}[] }}"

    def givens(self, name):
        """What a word may be that a post has to know of: whom or what the list for this function names."""
        writes, requests = self.rights.get(self.names.get(name), ([], []))
        found = [f"says (number {x})" for x in self.about.HOLDS.get(self.names.get(name), {}).values()]

        def base(b):
            if b.startswith("place"):
                found.append("says " + b.removeprefix("place "))
            else:
                found.append(f"points_to ({b})")
                if b.startswith("entry_of ("):
                    found.append("says (" + b.split(") (")[1])

        for w in writes:
            base(w.split("base = ")[1].split("; behind")[0])
        for q in requests:
            for w in [q.split("to = ")[1].split("; function")[0], *(w.strip()[1:-1] for w in q.split("words = ")[1].removesuffix("[] }").split(" ∷ ")[:-1])]:
                if w != ANY:
                    found.append(w)
                if w.startswith("held_at"):
                    base(w.removeprefix("held_at (").rsplit(")", 1)[0])
        return list(dict.fromkeys(found))

    def tags_of(self, leg):
        return written(f"({y}, {g})" for y, g in sorted(self.tags.get(leg, {}).items())) + "[]"

    def before(self, name, i, pub=""):
        tags = written(f"({self.tags_of(p)})" for p in self.legs.posts_of(name))
        said = self.said()
        flags = written(str(said.get(p, False)).lower() for p in self.legs.posts_of(name))
        return f"abbrev {pub}said{i} : List Bool\nsaid{i} = {flags}[]\nabbrev {pub}who{i} : Option ℕ\nwho{i} = {self.who(self.names.get(name))}\nabbrev {pub}rights{i} : Rights\nrights{i} = {self.right(name)}\nabbrev tags{i} : List Tags\ntags{i} = {tags}[]\n"

    def ask(self, only):
        for leg in only:
            if (ways := self.legs.found[leg]) is None or any(x[0] == "stuck" for x in ways):
                raise ValueError(f"{self.name}: in {self.at(leg)} a run can't be followed")

        def one(leg, posts, tree):
            i = posts.removeprefix("posts")
            return f"(wanting who{i} rights{i} ({self.tags_of(leg)}) givens{i} {posts} tags{i} words{i} {int(leg[0] != 'call')} [] {tree})"

        def before(n, i):
            words = written(f"({written(f'({y})' for y in self.of[p])}[])" for p in self.legs.posts_of(n))
            return self.before(n, i) + f"givens{i} : List Given\ngivens{i} = {written(f'({g})' for g in self.givens(n))}[]\nwords{i} : List (List Exp)\nwords{i} = {words}[]\n"

        folder = Path(tempfile.mkdtemp(dir=self.out))
        found = legs.Asked(self.legs, folder, self.pool, rights=RULE).ask(HEAD, lambda x: f"found : List (List Found)\nfound = {x}[]\n", one, legs=only, before=before)
        shutil.rmtree(folder)
        if lost := [leg for leg, ways in found.items() if ways is None]:
            raise TooLong(f"{self.name}: {self.at(lost[0])} takes too long")
        for leg, ways in found.items():
            posts = self.legs.posts_of(leg[-1])
            self.found[leg] = [(x["bads"], [(posts[y["post"]], y["words"]) for y in x["to"]]) for x in ways]
            self.called[leg] = [(posts[y["post"]], y["called"] is True or y["called"] == "true") for x in ways for y in x["to"]]

    def settle(self, names):
        """Find what the posts of these calls have to say. A leg that doesn't know whom a request names, or where a write goes, asks at
        the post where it begins, and that one asks at those before it."""
        for kept in (self.of, self.tags, self.found, self.called):
            for leg in [leg for leg in kept if leg[-1] in names]:
                del kept[leg]
        # The words that a leg would like to know of, of the stack too.
        needs = collections.defaultdict(set)
        todo = {leg for leg in self.legs.found if leg[-1] in names}
        while todo:
            self.ask(todo)
            ours = {leg: ways for leg, ways in self.found.items() if leg[-1] in names}
            size = {leg: len(stack) for leg, (stack, *_) in self.legs.posts.items()}

            def need(leg, xs):
                if leg[0] != "call":
                    # What is behind a place that a post gives as a number is there by that number.
                    fixed = {e: n for (e, n), h in zip(self.legs.claims(leg[-1]), self.legs.posts[leg][1]) if h and e.startswith("reply 0 ")}
                    # A leg that ends has it from the post's words, for the facts of the post aren't given to it.
                    xs = list(xs)
                    xs = [*xs, *(y[1][3] for y in xs if y[0] == "recalled" and text(y[1][3]) in fixed)]
                    xs = [("reply", 0, y[1][2][1] + fixed[text(y[1][3])]) if y[0] == "recalled" and text(y[1][3]) in fixed else y for y in xs]
                    xs = [y for y in xs if y[0] != "recalled" or y[1][3][0] == "got"]
                    needs[leg] |= {text(y) for y in xs if y[0] == "reply" or (y if y[0] == "got" else y[1][3])[1] in range(2, 2 + size[leg])}

            for leg, ways in ours.items():
                for b in (b for bads, _ in ways for b in bads):
                    need(leg, spoken(b[1] if b[0] == "writes" else (b[1]["target"], b[1]["input"]) if b[0] == "requests" else ()))
            came = collections.defaultdict(list)
            for leg, ways in ours.items():
                for _, xs in ways:
                    for post, words in xs:
                        names_of = [f"got {k + 2}" for k in range(size[post])] + self.of[post]
                        came[post].append((leg, dict(zip(names_of, words))))
            more = True
            while more:
                before = sum(map(len, needs.values()))
                for post, ways in came.items():
                    for leg, words in ways:
                        need(leg, [words[y][1] for y in needs[post] if y in words and words[y][0] == "same_as"])
                more = sum(map(len, needs.values())) > before
            # What the words are, by whatever way a run comes there.
            is_at = {post: dict.fromkeys(needs[post], "unseen") for post in size if post[-1] in names}
            more = True
            while more:
                more = False
                for post, ways in came.items():
                    givens = self.givens(post[-1])
                    for leg, words in ways:
                        for y, old in is_at[post].items():
                            x = words.get(y, ("nowhere",))
                            new = givens[x[1]] if x[0] == "which" else is_at.get(leg, {}).get(text(x[1])) if x[0] == "same_as" else None
                            if new != "unseen" and new != old and old is not None:
                                is_at[post][y] = new if old == "unseen" else None
                                more = True
            tags = {post: {y: g for y, g in xs.items() if g not in (None, "unseen")} for post, xs in is_at.items()}
            of = {post: sorted(y for y in needs[post] if not y.startswith("got")) for post in is_at}
            changed = {post for post in is_at if tags[post] != self.tags.get(post, {}) or of[post] != self.of[post]}
            todo = {leg for leg in ours if leg in changed or any(post in changed for _, xs in ours[leg] for post, _ in xs)}
            self.tags |= tags
            for post in of:
                self.of[post] = of[post]

    def prove(self):
        if wrong := {leg: bad for leg, bad in self.wrong.items() if bad}:
            raise ValueError(f"{self.name}: what isn't listed\n" + "\n".join(f"  {self.at(x)} {shown(b)}" for x, bs in list(wrong.items())[:4] for b in bs[:2]))
        return self.judge()

    def judge(self):
        """Write the proof and have both kernels check it, whatever this script found wrong."""
        found = self.legs
        order = [n for n in (*found.functions, *found.rest) if n not in self.open]
        # Of which functions only one may ask, or for which something has to be known of the world.
        special = {n for n in order if self.who(self.names.get(n)) != "none" or self.ground(self.names.get(n)) != "no_more"}
        given = [n for n in order if n in special or self.about.numbers(self.names.get(n))]

        def part(value, i, last):
            return value + ".1" * i + ("" if last else ".0")

        def before(name, i):
            on, holds = ("on ", f"Holds O C c ({self.ground(self.names.get(name))}) → ") if name in special else ("", "")
            end, how = (f"Ends O C who{i}", "only-rule") if name in special else ("Goes O C", "right-rule")
            only, ground = (f"who{i} said{i} ", f"({self.ground(self.names.get(name))}) ") if name in special else ("", "")
            about = f"""abbrev pub numbers{i} : List (ℕ × ℕ)
numbers{i} = {written(f'({k}, {x})' for k, x in self.about.numbers(self.names.get(name)))}[]
-- That a call does nothing but what is listed: it keeps to every relation to which that keeps{', and is undone for all others if only one may call' if special & {name} else ''}.
pub alone{i} : {{Rest : Type 0}} → (O : Outside Rest) → (Fine : Chain Rest → Chain Rest → Type 0) → (C : Call) → Ordinary O C → Among {found.calls(name)} C → Numbers C numbers{i} →
  (c : Chain Rest) → Words c → {holds}Kept_by O C rights{i} Fine c → (m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o → {end} Fine c o
unfolding {legs.UNFOLD}
alone{i} O Fine C ord to given c w {on}keeps = {how} O C ord c w code table table-right closed posts{i} {found.fuel} {only}rights{i} tags{i} refl refl Fine keeps {found.calls(name)} numbers{i} {ground}refl to given{' on' if on else ''}
"""
            return self.before(name, i, "pub ") + about

        def rule(name, i):
            known = f"({part('given', given.index(name), False)} to)" if name in given else "tt"
            if name not in special:
                return f"λ to. alone{i} O Fine C ord to {known} c w ({part('keeps', i, False)} to tt)"
            return f"λ to m o e. goes O C who{i} Fine c o (for-caller O C who{i} rights{i} c o (λ F k. alone{i} O F C ord to ({known}.0) c w ({known}.1) k m o e) Fine ({part('keeps', i, False)} to))"

        def asked(n):
            numbers = f"Numbers C numbers{order.index(n)}"
            return f"({numbers} × Holds O C c ({self.ground(self.names.get(n))}))" if n in special else numbers

        parts = legs.by_calls(found, self.open, before, rule, "Goes O C Fine c o")
        givens = "".join(f"(Among {found.calls(n)} C → {asked(n)}) × (" for n in given) + "Unit" + ")" * len(given)
        kept = "".join(f"(Among {found.calls(n)} C → By who{i} C → Kept_by O C rights{i} Fine c) × (" for i, n in enumerate(order)) + "Unit" + ")" * len(order)
        named = "".join(f"\n  --   {n:#010x} is {self.names[n]}" for n in sorted(self.open)) or " none"
        source = PROOF.format(name=self.name, uses=USES, open=named, given=givens, kept=kept, **parts)
        # What is about a function has its name.
        for i, n in enumerate(order):
            if n in self.names:
                source = re.sub(rf"\b(posts|who|said|rights|tags|numbers|alone){i}\b", rf"\1_{self.names[n]}", source)
        source = source.replace("from std.Option use none, some", "from std.Option use Option, none, some")
        out = self.out / "rights"
        certify.library(out, "proof", source, contract=self.certificate, rights=RULE)
        certify.elaborate(out)
        certify.judge(out, "Lib", self.out / "rights.core.antt")
        return f"{self.name}: does only what is listed, proved for all {len(self.code):,} bytes, in {len(found.found)} legs"
