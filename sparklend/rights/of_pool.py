# SPDX-License-Identifier: Apache-2.0
"""What each function of SparkLend's pool and of its seven libraries may write and whom it may ask for what, and how the proofs of
the eight codes come together in one about the pool."""

import re
import shutil
import subprocess

import rights
from rights import ANY, RULE, address, caller, certify, entry_of, held, number, of_any, place, request, rising, says, text, word, write, written

RESERVES, USERS, LIST, CATEGORIES, CATEGORY_OF = 52, 53, 54, 55, 56
BURN, SEIZE, MINT, TRANSFER_FROM = 0xD7020D0A, 0xF866C319, 0xB3F1C93D, 0x23B872DD
# What a debt's tokens are asked to burn, at a variable rate and at a stable one, and what else a deposit's token is asked for.
BURN_DEBT, BURN_STABLE, PAY_OUT, REPAID = 0xF5298ACA, 0x9DC29FAC, 0x4EFECAA5, 0x6FD97676
# Where an asset's account says which contracts its tokens are.
DEPOSITS, STABLE, DEBTS = 4, 5, 6
# What an asset's account may have changed: its indexes and rates, the time, what the treasury has to get and what isn't backed.
ACCOUNT = [1, 2, 3, 8]


def account(base):
    return [write(base, j) for j in ACCOUNT]


def asset(i):
    """The account of the asset that word `i` of the input names."""
    return entry_of(RESERVES, address(i))


# How much is borrowed against an asset that counts as cover alone, of whichever asset that is.
ISOLATED = write(of_any(RESERVES), 9)
# What each function may write, and what it may ask others for: whom, for what, and whom it names. All else has to be a STATICCALL,
# which changes nothing. Words are numbered from the first one behind the selector. The first ones say where the pool keeps things.
RIGHTS = {
    # Whoever calls the pool chooses the category of nobody else.
    "executeSetUserEMode": ([write(entry_of(CATEGORY_OF, caller))], []),
    # Only for a bridge. It adds a deposit for whom it names, and may let that count as cover: their third word points at their uses.
    "executeMintUnbacked": (
        [*account(asset(3)), write(place(word(2)), 0, "more")],
        [request(MINT, held(asset(3), DEPOSITS), says(caller), says(address(5)), ANY, ANY)],
    ),
    # Only for a bridge, too. It pays for what isn't backed yet itself. The first word points at the asset's account.
    "executeBackUnbacked": (account(place(word(0))), [request(TRANSFER_FROM, says(address(1)), says(caller), held(place(word(0)), DEPOSITS), ANY)]),
    "executeSupply": (
        [*account(asset(3)), write(place(word(2)), 0, "more")],
        [request(TRANSFER_FROM, says(address(3)), says(caller), held(asset(3), DEPOSITS), ANY), request(MINT, held(asset(3), DEPOSITS), says(caller), says(address(5)), ANY, ANY)],
    ),
    "executeWithdraw": ([*account(asset(4)), write(place(word(3)))], [request(BURN, held(asset(4), DEPOSITS), says(caller), says(address(6)), ANY, ANY)]),
    "executeUseReserveAsCollateral": ([write(place(word(3)))], []),
    # Only an asset's own token may have this run, once it has moved a deposit.
    "executeFinalizeTransfer": ([write(entry_of(USERS, address(5))), write(entry_of(USERS, address(6)), 0, "more")], []),
    # The pool gives its caller as word 5. Whether the one in word 6 agreed is for the debt's token to say, by an allowance.
    "executeBorrow": (
        [*account(asset(4)), ISOLATED, write(place(word(3)), 0, "more")],
        [*(request(MINT, held(asset(4), t), says(address(5)), says(address(6)), ANY, ANY) for t in (DEBTS, STABLE)), request(PAY_OUT, held(asset(4), DEPOSITS), says(address(5)), ANY)],
    ),
    "executeRepay": (
        [*account(asset(3)), ISOLATED, write(place(word(2)))],
        [request(BURN_DEBT, held(asset(3), DEBTS), says(address(6)), ANY, ANY), request(BURN_STABLE, held(asset(3), STABLE), says(address(6)), ANY),
         request(BURN, held(asset(3), DEPOSITS), says(caller), held(asset(3), DEPOSITS), ANY, ANY),
         request(TRANSFER_FROM, says(address(3)), says(caller), held(asset(3), DEPOSITS), ANY), request(REPAID, held(asset(3), DEPOSITS), says(caller), says(address(6)), ANY)],
    ),
    # Anybody may do this to anybody: a stable debt gets the rate of today. The debt stays the same person's.
    "executeRebalanceStableBorrowRate": (
        account(place(word(0))),
        [request(BURN_STABLE, held(place(word(0)), STABLE), says(address(2)), ANY), request(MINT, held(place(word(0)), STABLE), says(address(2)), says(address(2)), ANY, ANY)],
    ),
    "executeSwapBorrowRateMode": (
        account(place(word(0))),
        [request(BURN_STABLE, held(place(word(0)), STABLE), says(caller), ANY), request(BURN_DEBT, held(place(word(0)), DEBTS), says(caller), ANY, ANY),
         *(request(MINT, held(place(word(0)), t), says(caller), says(caller), ANY, ANY) for t in (DEBTS, STABLE))],
    ),
    # The one in word 8 is liquidated. That this is only so if they weren't covered isn't said here. What the treasury gets goes to
    # whom the token names, so the second word of that isn't said.
    "executeLiquidationCall": (
        [*account(asset(6)), *account(asset(7)), ISOLATED, write(entry_of(USERS, address(8))), write(entry_of(USERS, caller), 0, "more")],
        [request(BURN_DEBT, held(asset(7), DEBTS), says(address(8)), ANY, ANY), request(BURN_STABLE, held(asset(7), STABLE), says(address(8)), ANY),
         request(BURN, held(asset(6), DEPOSITS), says(address(8)), says(caller), ANY, ANY), request(SEIZE, held(asset(6), DEPOSITS), says(address(8)), ANY, ANY),
         request(TRANSFER_FROM, says(address(7)), says(caller), held(asset(7), DEPOSITS), ANY), request(REPAID, held(asset(7), DEPOSITS), says(caller), says(address(8)), ANY)],
    ),
}
# Where the pool's libraries are, by the numbers in its code.
LIBRARIES = {
    "PoolLogic": 0xD072FF8184E873A938CB15B20F2AD5CC1A02D8BF,
    "EModeLogic": 0xC814B56BAAEE8574C169CC0226C97466DAB68C95,
    "BorrowLogic": 0x68FB4530E156ED17CB849D19102892B7AF8CBEEF,
    "BridgeLogic": 0x813C6C11AC19E7E8AA4148D5C6EDF31A4A160867,
    "SupplyLogic": 0x4C83D30CE4D0F92A867C2006B33D9B102D29F707,
    "FlashLoanLogic": 0xCC3037F5AEF5831730A9ACB1739D0562117314C0,
    "LiquidationLogic": 0xC0816EFC31779C697B18B3B68F1DFBEDE313E1FA,
}
MINT_TO_TREASURY, TRANSFER, PERMIT = 0x7DF5BD3B, 0xA9059CBB, 0xD505ACCF
OPERATION, OPERATION_SIMPLE = 0x920F5C84, 0x1B11D0FF


def within(i, j):
    """The address in a record of the input, `j` words behind where word `i` says."""
    return f"within {4 + 32 * i} {4 + 32 * j}"


# What a flash loan asks for: pay to a receiver, ask it whether it agrees, and take back what was paid and the fee from it.
def flash(base, receiver, operation, asset):
    return [
        request(PAY_OUT, held(base, DEPOSITS), says(receiver), ANY),
        request(operation, says(receiver)),
        request(TRANSFER_FROM, asset, says(receiver), held(base, DEPOSITS), ANY),
        request(REPAID, held(base, DEPOSITS), says(receiver), says(receiver), ANY),
    ]


RIGHTS |= {
    # Its assets are in a list, so nothing says which they are.
    "executeFlashLoan": (account(of_any(RESERVES)), flash(of_any(RESERVES), within(4, 0), OPERATION, ANY)),
    "executeFlashLoanSimple": (account(place(word(0))), flash(place(word(0)), within(1, 0), OPERATION_SIMPLE, says(within(1, 1)))),
    "executeGetUserAccountData": ([], []),
    # Anybody may have the treasury paid what the assets have set aside for it.
    "executeMintToTreasury": ([write(of_any(RESERVES), 8)], [request(MINT_TO_TREASURY, held(of_any(RESERVES), DEPOSITS), ANY, ANY)]),
    "executeResetIsolationModeTotalDebt": ([write(asset(1), 9)], []),
    "executeRescueTokens": ([], [request(TRANSFER, says(address(0)), says(address(1)), ANY)]),
}


def users(a):
    return f"points_to ({entry_of(USERS, a)})"


def pools(named):
    """What each function of the pool does itself: it runs its libraries, in its own storage. `named` has the libraries' functions."""

    def runs(library, function, *words):
        """That the pool runs a library's function, and what it gives it first."""
        selector = next(n for n, f in named[library].items() if f == function)
        return request(selector, says(number(LIBRARIES[library])), *words, kind=244)

    kept = [says(number(n)) for n in (RESERVES, LIST, CATEGORIES)]
    two, three, own = kept[:2], kept, f"points_to ({asset(0)})"
    who = [says(address(i)) for i in range(5)]
    supply = runs("SupplyLogic", "executeSupply", *two, users(address(2)), who[0], ANY, who[2])
    repay = runs("BorrowLogic", "executeRepay", *two, users(address(3)), who[0], ANY, ANY, who[3])
    permit = request(PERMIT, who[0], says(caller), ANY, ANY)
    return {
        "initialize": ([write(place(number(0))), write(place(number(1))), write(place(number(59)))], []),
        "mintUnbacked": ([], [runs("BridgeLogic", "executeMintUnbacked", *two, users(address(2)), who[0], ANY, who[2])]),
        "backUnbacked": ([], [runs("BridgeLogic", "executeBackUnbacked", own, who[0], ANY)]),
        "deposit": ([], [supply]),
        "supply": ([], [supply]),
        "supplyWithPermit": ([], [supply, permit]),
        "withdraw": ([], [runs("SupplyLogic", "executeWithdraw", *three, users(caller), who[0], ANY, who[2])]),
        "borrow": ([], [runs("BorrowLogic", "executeBorrow", *three, users(address(4)), who[0], says(caller), who[4], ANY)]),
        "repay": ([], [repay]),
        "repayWithPermit": ([], [repay, permit]),
        "repayWithATokens": ([], [runs("BorrowLogic", "executeRepay", *two, users(caller), who[0], ANY, ANY, says(caller))]),
        "swapBorrowRateMode": ([], [runs("BorrowLogic", "executeSwapBorrowRateMode", own, users(caller), who[0])]),
        "rebalanceStableBorrowRate": ([], [runs("BorrowLogic", "executeRebalanceStableBorrowRate", own, who[0], who[1])]),
        "setUserUseReserveAsCollateral": ([], [runs("SupplyLogic", "executeUseReserveAsCollateral", *three, users(caller), who[0])]),
        "setUserEMode": ([], [runs("EModeLogic", "executeSetUserEMode", *three, says(number(CATEGORY_OF)), users(caller))]),
        "liquidationCall": ([], [runs("LiquidationLogic", "executeLiquidationCall", *two, says(number(USERS)), says(number(CATEGORIES)), ANY, ANY, *who[:3])]),
        "finalizeTransfer": ([], [runs("SupplyLogic", "executeFinalizeTransfer", *three, says(number(USERS)), *who[:3])]),
        # The record is right behind the words, so it begins at byte 160, or 64, behind the selector.
        "flashLoan": ([], [runs("FlashLoanLogic", "executeFlashLoan", *three, users(address(4)), says(number(160)), who[0])]),
        "flashLoanSimple": ([], [runs("FlashLoanLogic", "executeFlashLoanSimple", f"points_to ({asset(1)})", says(number(64)), who[0], who[1])]),
        "mintToTreasury": ([], [runs("PoolLogic", "executeMintToTreasury", says(number(RESERVES)))]),
        "getUserAccountData": ([], [runs("PoolLogic", "executeGetUserAccountData", *three)]),
        # The rest is for those who govern the pool.
        "resetIsolationModeTotalDebt": ([], [runs("PoolLogic", "executeResetIsolationModeTotalDebt", says(number(RESERVES)), who[0])]),
        "rescueTokens": ([], [runs("PoolLogic", "executeRescueTokens", *who[:2])]),
        "setReserveInterestRateStrategyAddress": ([write(asset(0), 7)], []),
        "setConfiguration": ([write(asset(0), 0)], []),
        "updateBridgeProtocolFee": ([write(place(number(57)))], []),
        "updateFlashloanPremiums": ([write(place(number(58)))], []),
    }


# Behind what number free memory begins once a function has made its records, so that nothing new is written over what they say.
FRAME = {
    **dict.fromkeys(("executeMintUnbacked", "executeBackUnbacked", "executeRebalanceStableBorrowRate", "executeSwapBorrowRateMode"), 1504),
    "executeSupply": 1632,
    "executeFinalizeTransfer": 416,
    "executeWithdraw": 1696,
    "executeRepay": 1664,
    "executeBorrow": 1888,
    "executeLiquidationCall": 2848,
    "flashLoan": 608,
    "executeFlashLoan": 608,
    "executeFlashLoanSimple": 384,
}


class Search(rights.Search):
    """`rights.Search` for these eight codes."""

    frame = FRAME


CODES = ("Pool", *(n for n in LIBRARIES))
AT_EXPENSE = {BURN, SEIZE, MINT, TRANSFER_FROM}
# Whom a call may name at whose expense something is asked, besides whoever calls: by which word, and what that means.
NAMED_SO = {"liquidationCall": 68, "rebalanceStableBorrowRate": 36, "flashLoan": 4, "flashLoanSimple": 4}
WORDS = "address, anyhow, anything, caller, entry_of, entry_of_any, held_at, more, number, place, points_to, says, within, word"


def low(name):
    return name.lower()


def as_antt(x):
    """A list of rights as AnTT reads it."""
    if isinstance(x, dict):
        return "record { " + "; ".join(f"{k} = {as_antt(v)}" for k, v in x.items()) + " }"
    if isinstance(x, list):
        return written(f"({as_antt(a)})" for a in x) + "[]"
    return text(x)


def part(value, i, last=False):
    return value + ".1" * i + ("" if last else ".0")


def join(folder, named, out):
    """The library in which the eight proofs in this folder come together, and in terms what each function of the pool may do."""
    pool = pools(named)
    shutil.rmtree(out, ignore_errors=True)
    mounts, uses = {"rights": RULE}, []
    for n in CODES:
        code, right = out / f"{low(n)}_code", out / f"{low(n)}_right"
        shutil.copytree(folder / n / "certificate/src", code / "src")
        certify.project(code, code.name)
        (right / "src").mkdir(parents=True)
        source = (folder / n / "rights/src/Lib.antt").read_text()
        (right / "src/Lib.antt").write_text(source.replace("from contract use", f"from {code.name} use").replace("from lifter.Machine use at,", "from lifter.Machine use Code, at,") + f"""
-- What runs at this contract's address.
abbrev pub {low(n)}_runs : Code
{low(n)}_runs = code
""")
        certify.project(right, right.name, rights=RULE, **{code.name: code})
        mounts |= {code.name: code, right.name: right}
    source = (out / "pool_right/src/Lib.antt").read_text()
    order = re.findall(r"^pub alone_(\w+) : .*Among (\S.*?) C → Numbers", source, re.M)
    rest = re.findall(r"^pub alone(\d+) : .*Among (\S.*?) C → Numbers", source, re.M)
    selector = {f: n for n, f in named["Pool"].items()}
    head = ["-- Made by `sparklend/rights/of_pool.py`: what a call of SparkLend's pool may do, with the code of its libraries.", "from Prim.Native.Nat use ℕ, ◌*◌, ◌^◌, ◌<◌"]
    libraries, tables, at = {}, [], list(LIBRARIES)
    for f, _ in order:
        writes, requests = pool.get(f, ([], []))
        run = [q for q in requests if "kind = 244" in q]
        own = f"record {{ writes = {written(f'({w})' for w in writes)}[]; requests = {written(f'({q})' for q in requests if q not in run)}[] }}"
        if run:
            library = next(n for n in at if f"number {LIBRARIES[n]})" in run[0])
            function = named[library][int(re.search(r"; function = (\d+)", run[0])[1])]
            libraries[f] = (library, function)
            words = run[0].split("words = ")[1].removesuffix(" }")
            tables.append(f"abbrev libs_{f} : List Library\nlibs_{f} = record {{ target = {LIBRARIES[library]}; function = {re.search(r'; function = (.*?);', run[0])[1]}; given = {words}; numbers = numbers_{function}; rights = rights_{function} }} ∷ []")
        else:
            tables.append(f"abbrev libs_{f} : List Library\nlibs_{f} = []")
        tables.append(f"abbrev own_{f} : Rights\nown_{f} = {own}")
    uses += [f"from pool_code use code\nfrom pool_right use functions, {', '.join([f'alone_{f}' for f, _ in order] + [f'alone{i}' for i, _ in rest] + [f'rights{i}' for i, _ in rest])}"]
    for n in sorted({x for x, _ in libraries.values()}):
        used = sorted({g for x, g in libraries.values() if x == n})
        uses.append(f"from {low(n)}_right use {low(n)}_runs, {', '.join(f'{k}_{g}' for g in used for k in ('alone', 'numbers', 'rights'))}")
    uses.append(f"""from lifter.Kept use Among, To_none, any_to, calls_to, each-call, left_out, names_of, no_bytes, to_others, too_short
from lifter.Machine use at, ended, run
from lifter.Terms use Ordinary, Words
from lifter.World use Call, Chain, Ending, Outside, begun, evm
from rights.Joined use Delegated, Library, joined, whole
from rights.Rights use Goes, Kept_by, Rights, named, {WORDS}
from rights.Spared use Accounts, No_worse, Nobody_else, listed_for, spared
from std.List use List, [], ◌∷◌
from std.Option use Option, none, some
from std.Path use refl, ◌≡◌""")
    # First what the libraries' lists are in the pool's words.
    first = "\n".join([*head, *uses, "", *tables, "found : List (Option Rights)", f"found = {written(f'(whole own_{f} libs_{f})' for f, _ in order)}[]", ""])
    whole = out / "whole"
    certify.library(whole, "whole", first, **mounts)
    p = subprocess.run([rising.explain.TOOLS / "antt", "nf", "--whole", "--step-limit", str(certify.STEPS), "src/Lib.antt", "found"], cwd=whole, capture_output=True, text=True)
    if p.returncode:
        raise ValueError((p.stdout + p.stderr)[:3000])
    lists = rising.explain.Reader(p.stdout).whole()
    lists = {f: x[1] for (f, _), x in zip(order, lists, strict=True)}
    lines = [*head, *uses, "", *tables]
    allowed = [n for n in at if any(x == n for x, _ in libraries.values())]
    lines += ["\n-- That a DELEGATECALL to the address of each library runs this library's code, in the pool's storage.",
              "abbrev pub Libraries_run : {Rest : Type 0} → Outside Rest → Call → Type 0",
              "Libraries_run O C = " + "".join(f"Delegated O C {LIBRARIES[n]} {low(n)}_runs × (" for n in allowed) + "Unit" + ")" * len(allowed)]
    end = "(m : ℕ) → (o : Ending Rest) → run (evm O C) code m (at 0 [] (begun O C c)) ≡ ended o"
    for f, calls in order:
        lines.append(f"\n-- All that `{f}` does.\nabbrev pub all_{f} : Rights\nall_{f} = {as_antt(lists[f])}")
        given = "tt"
        runs = f"(alone_{libraries[f][1]} O Fine, ({part('runs', allowed.index(libraries[f][0]))}, tt))" if f in libraries else "tt"
        codes = f"({low(libraries[f][0])}_runs ∷ [])" if f in libraries else "[]"
        lines.append(f"pub {f} : {{Rest : Type 0}} → (O : Outside Rest) → (Fine : Chain Rest → Chain Rest → Type 0) → (C : Call) → Ordinary O C → Among {calls} C → (c : Chain Rest) → Words c → Libraries_run O C →\n"
                     f"  Kept_by O C all_{f} Fine c → {end} → Goes O C Fine c o\n"
                     f"{f} O Fine C ord to c w runs keeps = alone_{f} O Fine C ord to {given} c w (joined O C Fine c ord.caller own_{f} all_{f} libs_{f} {codes} {runs} refl keeps)")
    lines.append("\n-- All of them, by the number of the function.\nabbrev pub table_of : List (ℕ × Rights)\ntable_of = " + written(f"({selector[f]}, all_{f})" for f, _ in order) + "[]")

    def unnamed(f):
        """That nobody but the caller, and whom the call names, is named by a request at their expense."""
        out = "tt"
        for q in reversed(lists[f]["requests"]):
            free = "tt"
            if q["function"] in AT_EXPENSE:
                first = text(q["words"][0])
                if first == "says caller":
                    free = "me"
                elif f in NAMED_SO and first == f"says (address {NAMED_SO[f]})":
                    free = f"(not_{f} to)"
                else:
                    raise ValueError(f"{f} asks {q['function']:#x} at the expense of {first}")
            out = f"(refl, ({free}, {out}))"
        return out

    # The functions that are left out, in the order of the pool's proof.
    but = "To_none (left_out functions) C"
    each = "tt"
    listed = re.search(r"^functions = (.*)\[\]$", source, re.M)[1]
    everything = [(int(n), o == "true") for n, o in re.findall(r"\((\d+), (true|false)\)", listed)]
    for n, o in reversed(everything):
        f = named["Pool"][n]
        each = each if o else f"(by_{f}, {each})"
    short = next(i for i, c in rest if "too_short" in c)
    other = next(i for i, c in rest if "to_others" in c)
    lines.append(f"""
-- The main result for one person `u`. Somebody else calls the pool, whatever for. It isn't a liquidation of `u`, nor does it rebalance
-- a stable debt of `u`, nor is `u` the receiver of its flash loan. Then `u` has no smaller deposit after it, and no greater debt, but
-- by what `u` allowed the caller, if the tokens and all others that are asked keep to `Nobody_else`.
mod _ {{Rest : Type 0}} (O : Outside Rest) (C : Call) (ord : Ordinary O C) (c : Chain Rest) (w : Words c) (runs : Libraries_run O C) (A : Accounts Rest) (u : ℕ)
    (me : C.caller ≡ u → ⊥)
{chr(10).join(f"    (not_{f} : Among (calls_to {selector[f]}) C → named C (address {i}) ≡ u → ⊥)" for f, i in NAMED_SO.items())}
    (others : (f : ℕ) → (S : Rights) → Among (calls_to f) C → listed_for table_of f ≡ some S → Nobody_else O C A u c S) where""")
    goal = f"{end} → Goes O C (No_worse A u C.caller) c o"
    for f, calls in order:
        lines.append(f"  by_{f} : Among {calls} C → {goal}\n  by_{f} = λ to. {f} O (No_worse A u C.caller) C ord to c w runs (spared O C A u all_{f} {unnamed(f)} c (others {selector[f]} all_{f} to refl))")
    for i, calls in rest:
        lines.append(f"  by{i} : Among {calls} C → {goal}\n  by{i} = λ to. alone{i} O (No_worse A u C.caller) C ord to tt c w (spared O C A u rights{i} tt c (λ d wd now r h free. absurd h))")
    lines.append(f"  pub no-worse : {but} → {goal}\n  no-worse = each-call C functions by{short} {each} by{other}\n")
    certify.library(whole, "whole", "\n".join(lines), **mounts)
    return whole, lists


FUNCTIONS = {BURN: "burn a deposit", SEIZE: "transferOnLiquidation", MINT: "mint", TRANSFER_FROM: "transferFrom", BURN_DEBT: "burn a debt", BURN_STABLE: "burn a stable debt", PAY_OUT: "transferUnderlyingTo",
             REPAID: "handleRepayment", MINT_TO_TREASURY: "mintToTreasury", TRANSFER: "transfer", PERMIT: "permit", OPERATION: "executeOperation", OPERATION_SIMPLE: "executeOperation"}
KEPT = {52: "the asset {}", 53: "whose uses {}", 56: "whose category {}"}


def said(x):
    """A name, a place or a word in English. Word 1 of the call is the first behind the selector."""
    if x == "anything":
        return "?"
    if x == "caller":
        return "caller"
    kind, *a = x
    if kind in ("says", "place", "points_to"):
        return said(a[0])
    if kind == "number":
        return f"slot {a[0]}"
    if kind in ("word", "address"):
        return f"word {(a[0] - 4) // 32 + 1}"
    if kind == "entry_of":
        return f"{ {52: 'asset', 53: 'uses', 56: 'category'}[a[0][1]] } of {said(a[1])}"
    if kind == "entry_of_any":
        return "any asset"
    if kind == "held_at":
        return f"{ {4: 'aToken', 5: 'stableDebt', 6: 'variableDebt'}[a[1]] } of [{said(a[0])}]"
    raise ValueError(x)


def told(lists):
    """The same in words."""
    for f, x in lists.items():
        if x["writes"] or x["requests"]:
            print(f)
        writes = {}
        for w in x["writes"]:
            writes.setdefault((said(w["base"]), w["how"]), []).append(w["behind"])
        for (b, how), n in writes.items():
            print(f"   writes {b} +{','.join(map(str, n))}{' (bits only go on)' if how == 'more' else ''}")
        for q in x["requests"]:
            print(f"   asks {said(q['to'])}: {FUNCTIONS[q['function']]}({', '.join(map(said, q['words']))})")
