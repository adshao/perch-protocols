# SPDX-License-Identifier: Apache-2.0
"""The mistakes that `amounts.py plant` puts into a copy of the original's source, one at a time. The proof has to fail with each,
in the function where it is. Without one nothing may be refused, or a refusal says nothing."""

import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import amounts
import refuse
import settling

MANAGER, RESERVES, CLAIMS = "PoolManager.sol", "libraries/CurrencyReserves.sol", "ERC6909.sol"
BOOK = "            _accountDelta(currency, -(amount.toInt128()), msg.sender);\n            currency.transfer(to, amount);\n"
# In which function it has to be found, what is wrong, in which file, what that says, and what it says instead.
MISTAKES = [
    ("take", "take pays one more than it books", MANAGER, BOOK, BOOK.replace("transfer(to, amount)", "transfer(to, amount + 1)")),
    ("take", "take books one less than it pays", MANAGER, BOOK, BOOK.replace("-(amount.toInt128())", "1 - amount.toInt128()")),
    ("take", "take doesn't book ether", MANAGER, BOOK, BOOK.replace("            _acc", "            if (!currency.isAddressZero()) _acc")),
    ("take", "take cuts off a large amount where it books it", MANAGER, BOOK, BOOK.replace("amount.toInt128()", "int128(int256(amount))")),
    ("settle", "settle leaves the note, so the same money counts again", MANAGER, "            paid = reservesNow - reservesBefore;\n            CurrencyReserves.resetCurrency();\n", "            paid = reservesNow - reservesBefore;\n"),
    ("settle", "settle counts all that the manager has", MANAGER, "paid = reservesNow - reservesBefore;", "paid = reservesNow;"),
    ("settle", "settle counts a token as ether", MANAGER, "_accountDelta(currency, paid.toInt128(), recipient);", "_accountDelta(CurrencyLibrary.fromId(0), paid.toInt128(), recipient);"),
    ("settleFor", "settleFor counts the ether for two", MANAGER, "        return _settle(recipient);", "        _settle(msg.sender);\n        return _settle(recipient);"),
    ("sync", "sync notes half of what is there", MANAGER, "syncCurrencyAndReserves(currency, balance)", "syncCurrencyAndReserves(currency, balance / 2)"),
    ("sync", "sync leaves the old number in the note", RESERVES, "            tstore(RESERVES_OF_SLOT, value)\n", "            if iszero(tload(RESERVES_OF_SLOT)) { tstore(RESERVES_OF_SLOT, value) }\n"),
    ("clear", "clear doubles what it should forget", MANAGER, "_accountDelta(currency, -(amountDelta), msg.sender);", "_accountDelta(currency, amountDelta, msg.sender);"),
    ("mint", "mint gives claims for one more", MANAGER, "_mint(to, currency.toId(), amount);", "_mint(to, currency.toId(), amount + 1);"),
    ("burn", "burn takes only half of the claims", MANAGER, "_burnFrom(from, currency.toId(), amount);", "_burnFrom(from, currency.toId(), amount / 2);"),
    ("burn", "burn doesn't ask whether there are so many claims", CLAIMS, "internal virtual {\n        balanceOf[sender][id] -= amount;\n", "internal virtual {\n        unchecked { balanceOf[sender][id] -= amount; }\n"),
    ("transfer", "whoever sends claims to themselves gets them twice", CLAIMS, "        balanceOf[msg.sender][id] -= amount;\n\n        balanceOf[receiver][id] += amount;\n",
     "        uint256 had = balanceOf[receiver][id];\n        balanceOf[msg.sender][id] -= amount;\n        balanceOf[receiver][id] = had + amount;\n"),
]  # fmt: skip


def attempt(mistake, pool):
    only, _, file, old, new = mistake
    with tempfile.TemporaryDirectory() as work:
        folder, said = Path(work) / "original", []
        try:
            code, names = settling.compiled(folder, lambda source: said.append(refuse.replace(source / file, old, new)))
        except ValueError as e:
            return f"compile: {str(e)[-300:]}"
        if said != [[]]:
            return f"missing: {said}"
        try:
            search = amounts.Search("PoolManager", code, names, folder / "proof", pool, rounds=4, only={only})
        except ValueError as e:
            return f"broken: {str(e)[-300:]}"
        return "refused\n" + search.refusal(True) if search.wrong else f"not noticed in {only}"


def plant(numbers, pool, jobs=2):
    mistakes, start = [MISTAKES[int(n)] for n in numbers] or MISTAKES, time.time()
    with tempfile.TemporaryDirectory() as work:
        code, names = settling.compiled(Path(work) / "original")
        search = amounts.Search("PoolManager", code, names, Path(work) / "proof", pool, only={m[0] for m in mistakes})
        if search.wrong:
            print(f"REFUSED WITHOUT A MISTAKE: {search.refusal(True)}")
            return True
        print(f"control: nothing is refused in {', '.join(sorted({m[0] for m in mistakes}))}, {time.time() - start:.0f} s", flush=True)
    missed = 0
    with ThreadPoolExecutor(jobs) as some:
        for i, (mistake, result) in enumerate(zip(mistakes, some.map(lambda m: attempt(m, pool), mistakes), strict=True)):
            missed += not result.startswith("refused")
            print(f"{i} {mistake[1]}: {result if result.startswith('refused') else result.upper()}", flush=True)
    print(f"{len(mistakes) - missed} of {len(mistakes)} refused, {time.time() - start:.0f} s", flush=True)
    return missed > 0
