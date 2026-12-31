# SPDX-License-Identifier: Apache-2.0
"""What each function of SparkLend's two kinds of tokens may write and whom it may ask for what, and what that means for one person,
with the proofs about the pool."""

import re
import shutil
from types import SimpleNamespace

import rights
from rights import ANY, PARTS, RULE, address, caller, certify, entry_of, number, of_any, place, request, says, signed, under, word, write

# The pool, whose address the constructor wrote into the code, and the kinds of messages that somebody can sign.
POOL = 0xC13E21B648A5EE794902342038FF3ADAB66BE987
PERMIT, DELEGATION = 0x6E71EDAE12B1B97F4D1F60370FEF10105FA2FAAE0126114A169C64845D6126C9, 0x323DB0410FECC107E39E2AF5908671F4C8D106123B35A51501BB805C5FA36AA0
HANDLE, SEND, FINALIZE = 0x31873E2E, 0xA9059CBB, 0xD5ED3933


def note(who):
    """The controller of rewards is told of a change, with the total and what this user had."""
    return request(HANDLE, ANY, who, ANY, ANY)


def tokens(users, total, controller):
    """What both tokens do. An amount of shares is in the low half of the user's word."""

    def change(who, how):
        return write(entry_of(users, who), 0, how)

    return change, write(place(number(total))), ([write(place(number(controller)))], [])


def deposit_token():
    change, total, reward = tokens(52, 54, 57)
    a, b, me = address(0), address(1), caller
    leave = signed(a, says(number(PERMIT)), says(a), says(b), says(word(2)), ANY, says(word(3)))
    done = request(FINALIZE, ANY, ANY, says(a), says(b), ANY, ANY, ANY)
    return {
        # Only the pool may ask for these.
        "mint": ([change(b, "rises"), total], [note(says(b))]),
        "burn": ([change(a, "falls"), total], [note(says(a)), request(SEND, ANY, says(b), says(word(2)))]),
        "mintToTreasury": ([write(of_any(52), 0, "rises"), total], [note(ANY)]),
        "transferOnLiquidation": ([change(a, "falls"), change(b, "rises")], [note(says(a)), note(says(b))]),
        "transferUnderlyingTo": ([], [request(SEND, ANY, says(a), says(word(1)))]),
        "handleRepayment": ([], []),
        # Whoever calls sends their own, or what they were allowed to, and then may send that much less.
        "transfer": ([change(me, "falls"), change(a, "rises")], [note(says(me)), note(says(a)), request(FINALIZE, ANY, ANY, says(me), says(a), ANY, ANY, ANY)]),
        "transferFrom": ([write(under(53, a, me), 0, f"lowered_by ({word(2)})"), change(a, "falls"), change(b, "rises")], [note(says(a)), note(says(b)), done]),
        "approve": ([write(under(53, me, a))], []),
        "increaseAllowance": ([write(under(53, me, a))], []),
        "decreaseAllowance": ([write(under(53, me, a), 0, f"lowered_by ({word(1)})")], []),
        "permit": ([write(under(53, a, b), 0, leave), write(entry_of(58, a), 0, leave)], []),
        # For those who govern the pool.
        "setIncentivesController": reward,
        "rescueTokens": ([], [request(SEND, says(a), says(b), says(word(2)))]),
    }


def debt_token():
    change, total, reward = tokens(56, 58, 61)
    a, b, me = address(0), address(1), caller
    leave = signed(a, says(number(DELEGATION)), says(b), says(word(2)), ANY, says(word(3)))
    return {
        # Only the pool may ask for these. Whoever borrows for someone else uses up what that one allowed.
        "mint": ([change(b, "rises"), total, write(under(54, b, a), 0, f"lowered_by ({word(2)})")], [note(says(b))]),
        "burn": ([change(a, "falls"), total], [note(says(a))]),
        "approveDelegation": ([write(under(54, me, a))], []),
        "delegationWithSig": ([write(under(54, a, b), 0, leave), write(entry_of(52, a), 0, leave)], []),
        "setIncentivesController": reward,
    }


RIGHTS = {"AToken": deposit_token(), "VariableDebtToken": debt_token()}
# Whose calls alone aren't undone, and what is said only for chain 1, whose number the constructor wrote into the code: elsewhere the
# message that is signed is made in another way.
ONLY_POOL = {"mint", "burn", "mintToTreasury", "transferOnLiquidation", "transferUnderlyingTo", "handleRepayment"}
# What is asked of the world: which chain this is, where a signature is for one, or that two places aren't one.
MASKED = lambda i: f"(duo 22 (num {2**160 - 1}) (input (num {i})))"  # noqa: E731
ENTRY = lambda x, m: f"(hashed (part 32 {x} (part 32 {m} empty)))"  # noqa: E731
THEIRS, LEAVE = ENTRY(MASKED(36), "(num 52)"), ENTRY("(atom 0)", ENTRY(MASKED(4), "(num 53)"))
CHAIN = "on_chain 1", [("asked 70 (num 0) 0 0", 1)]
ON_CHAIN = {
    "permit": CHAIN,
    "delegationWithSig": CHAIN,
    "transferFrom": ("two_places (entry_of (number 52) (address 36)) (entry_under (number 53) (address 4) caller)", [(f"duo 20 {THEIRS} {LEAVE}", 0), (f"duo 20 {LEAVE} {THEIRS}", 0)]),
}


class Search(rights.Search):
    """`rights.Search` for the two tokens. What `rising.py` knows of the pool's functions doesn't concern them, though some have the same names."""

    about = SimpleNamespace(MOVING=set(), HOLDS={}, LEFT_OUT={"initialize"}, COPIED={}, RECORD={}, numbers=lambda function: [])

    def known(self, function):
        return ON_CHAIN[function][1] if function in ON_CHAIN else []

    def who(self, function):
        return f"some {POOL}" if function in ONLY_POOL else "none"

    def ground(self, function):
        return ON_CHAIN[function][0] if function in ON_CHAIN else "no_more"


KINDS = {
    # The word that is meant, by the mapping's number, what may be done to it, and how a list has to write there to be good for it.
    "deposit": ("AToken", "entry_of", 52, "rises", "(Its_entry 52 u C) for_deposit (entry O 52 u)", "No_fewer", "deposit-stays O C u {R} c"),
    "debt": ("VariableDebtToken", "entry_of", 56, "falls", "(Its_entry 56 u C) for_debt (entry O 56 u)", "No_more", "debt-stays O C u {R} c"),
    "leave": ("VariableDebtToken", "entry_under", 54, "lowered_by", "(Its_leave 54 u b C) for_giver (under O 54 u b)", "No_larger", "leave-stays O C u {R} c b"),
}


def parsed(source):
    """The kinds of calls, in the proof's order, with what each may do."""
    line = re.search(r"^Kept O C c Fine = (.*)$", source, re.M)[1]
    kinds = re.findall(r"\(Among (.*?) C → By (who\S*) C → Kept_by O C (rights\S*) Fine c\)", line)
    return [(calls, who, right, re.findall(r"record \{ base = (.*?); behind = \d+; how = (\w+)", re.search(rf"^{right} = (.*)$", source, re.M)[1].split("requests =")[0])) for calls, who, right in kinds]


def kept(kind, source, low):
    """That a call leaves one word of `u` as good as it was, but where it is at the expense of `u`."""
    token, base, slot, good, its, goes, stays = KINDS[kind]
    free, around, hurts = [], [], []
    for calls, who, right, writes in parsed(source):
        proofs = []
        for at, how in writes:
            found = re.fullmatch(rf"{base} \(number (\d+)\) \((.*?)\)(?: \((.*?)\))?", at)
            if how == good:
                proofs.append("tt")
            elif found and int(found[1]) == slot:
                name = f"(address {found[2].split()[1]})" if " " in found[2] else found[2]
                hurts.append(f"(Among {calls} C → named C {name} ≡ u → ⊥)")
                proofs.append(f"(λ h. hurts{'.1' * (len(hurts) - 1)}.0 to {'h' if kind != 'leave' else '(h.0)'})")
            else:
                proofs.append("(λ h. h)")
        text = "tt"
        for p in reversed(proofs):
            text = f"({p}, {text})"
        i = len(free)
        free.append(f"(λ to who. {stays.format(R=right)} {text} (around{'.1' * i}.0 to who))")
        around.append(f"(Among {calls} C → By {who} C → Around O C {its} {goes} {right} c)")
    over = " (b : ℕ)" if kind == "leave" else ""
    use = " b" if over else ""
    conj = lambda xs: " × (".join(xs) + " × Unit" + ")" * (len(xs) - 1)  # noqa: E731
    tail = "tt"
    for f in reversed(free):
        tail = f"({f}, {tail})"
    word = {"deposit": "(entry O 52 u)", "debt": "(entry O 56 u)", "leave": "(under O 54 u b)"}[kind]
    at = f"At_word {goes} {word}"
    return f"""
-- When a call is at the expense of `u`: who is named so there.
abbrev pub Not_{kind} : Call → ℕ → Type 0
Not_{kind} C u = {conj(hurts)}
-- What is left to ask of the call's own world, for each function: that the places which it names are apart, and that those whom it
-- asks for something leave the word no worse.
abbrev pub Calm_{kind} : {{Rest : Type 0}} → Outside Rest → Call → Chain Rest → (u : ℕ) →{over + ' →' if over else ''} Type 0
Calm_{kind} O C c u{use} = {conj(around)}
pub {kind}-kept : {{Rest : Type 0}} → (O : Outside Rest) → (C : Call) → Ordinary O C → (c : Chain Rest) → Words c → {low}.Given O C c → (u : ℕ) →{over + ' →' if over else ''} Not_{kind} C u → Calm_{kind} O C c u{use} →
  To_none (left_out {low}.functions) C → (m : ℕ) → (o : Ending Rest) → run (evm O C) {low}.code m (at 0 [] (begun O C c)) ≡ ended o → Goes O C ({at}) c o
{kind}-kept O C ord c w given u{use} hurts around = by-right O C ord c w given ({at}) {tail}
"""


HEAD = """-- Made by `sparklend/rights/of_tokens.py`: what a call of a token makes of somebody's {what}.
from Prim.Native.Nat use ℕ
from {right} use {names}
from lifter.Kept use Among, To_none, calls_to, left_out, to_others, too_short
from lifter.Machine use at, ended, run
from lifter.Terms use Ordinary, Words
from lifter.World use Call, Chain, Ending, Outside, begun, evm
from rights.Held use Around, At_word, {held}
from rights.Rights use By, Goes, address, caller, named
from std.List use List, [], ◌∷◌
from std.Path use ◌≡◌
"""


def join(folder, exact, pool, out):
    """The library in which all comes together: the proofs of the tokens' lists in this folder, the exact proofs about the debts' token,
    and what `of_pool.join` made."""
    shutil.rmtree(out, ignore_errors=True)
    mounts = {"rights": RULE}
    whole = out / "tokens"
    (whole / "src").mkdir(parents=True)
    modules = []
    for token in RIGHTS:
        low = token.lower()
        code, right = out / f"{low}_code", out / f"{low}_right"
        shutil.copytree(folder / token / "certificate/src", code / "src")
        certify.project(code, code.name)
        (right / "src").mkdir(parents=True)
        source = (folder / token / "rights/src/Lib.antt").read_text()
        (right / "src/Lib.antt").write_text(source.replace("from contract use", f"from {code.name} use"))
        certify.project(right, right.name, rights=RULE, **{code.name: code})
        mounts |= {code.name: code, right.name: right}
        for kind, spec in KINDS.items():
            if spec[0] != token:
                continue
            text = kept(kind, source, low).replace(f"{low}.", "")
            used = sorted(set(re.findall(r"\b(?:who|rights)(?:\d+\b|_\w+)", text)))
            held = {"deposit": "Its_entry, No_fewer, deposit-stays, entry, for_deposit", "debt": "Its_entry, No_more, debt-stays, entry, for_debt", "leave": "Its_leave, No_larger, for_giver, leave-stays, under"}[kind]
            module = kind.capitalize()
            head = HEAD.format(what={"deposit": "deposit", "debt": "debt", "leave": "leave to borrow for them"}[kind], right=right.name, names=", ".join(["Given", "by-right", "functions", *used]), held=held)
            head += f"from {code.name} use code\n"
            (whole / f"src/{module}.antt").write_text(head + text)
            modules.append(module)
    # The exact proofs, about the same code.
    here = "variabledebttoken_code"
    if (exact / "certificate/src/Lib.antt").read_bytes() != (out / here / "src/Lib.antt").read_bytes():
        raise ValueError("the exact proofs are about another code")
    names = {"contract": here, "loops": "debt_loops", "reading": "debt_reading", "package.proofs": "debt_exact"}
    done = {here: out / here}
    for old, new in (("loops", "debt_loops"), ("reading", "debt_reading"), ("proofs", "debt_exact")):
        shutil.copytree(exact / old / "src", out / new / "src")
        for path in (out / new / "src").glob("*.antt"):
            path.write_text(re.sub(r"^((?:pub )?from )(contract|loops|reading|package\.proofs)\b", lambda m: m[1] + names[m[2]], path.read_text(), flags=re.M))
        certify.project(out / new, new, **done)
        done[new] = out / new
    mounts |= done
    for path in sorted(p for p in PARTS.glob("*.antt") if p.stem != "Whole"):
        shutil.copy(path, whole / "src")
        modules.append(path.stem)
    (whole / "src/Lib.antt").write_text("".join(f"pub mod {m}\n" for m in modules))
    certify.project(whole, "tokens", **mounts)
    # The pool, with its tokens.
    last = out / "all"
    mounts["tokens"] = whole
    mounts |= {("pool_whole" if p.name == "whole" else p.name): p for p in sorted(pool.iterdir()) if p.is_dir()}
    return certify.library(last, "all", (PARTS / "Whole.antt").read_text(), **mounts)
