# SPDX-License-Identifier: MIT
"""Plant mistakes about money in Aave v3's pool, one at a time, and see whether the test of the rules finds each. This tells
how good the test is, which is all that there is for most of the pool.

AAVE=path/to/aave-v3-core python3 aave-v3/plant_rules.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402

SUPPLYING, BORROWING, FLASHING, LIQUIDATING, RESERVE = (
    f"src/{n}.rt" for n in ("supplying", "borrowing", "flashing", "liquidating", "reserve")
)
MISTAKES = [
    # Somebody can leave a debt with too little collateral.
    (SUPPLYING, "    if was_collateral && borrows_any(state.uses_of(caller)) {", "    if false {"),
    (SUPPLYING, "        if borrows_any(uses) {\n            check_leaving", "        if false {\n            check_leaving"),
    (SUPPLYING, "    check_leaving(env, state, asset, caller, &by)?;\n    events", "    events"),
    (BORROWING, "    require(needed <= found.collateral, COLLATERAL_CANNOT_COVER_NEW_BORROW)", "    require(needed <= found.collateral << 1, COLLATERAL_CANNOT_COVER_NEW_BORROW)"),
    # A sale takes what it shouldn't.
    (LIQUIDATING, "    require(health < WAD, HEALTH_FACTOR_NOT_BELOW_THRESHOLD)?;\n", ""),
    (LIQUIDATING, "if health > BAD_HEALTH { 5000 }", "if health > BAD_HEALTH { 8000 }"),
    (LIQUIDATING, "(price * debt_one), bonus)?;", "(price * debt_one), bonus + U256::from(300))?;"),
    (LIQUIDATING, "collateral: amount - fee, debt, fee", "collateral: amount, debt, fee"),
    (LIQUIDATING, "        amount = balance;\n", "        amount = balance;\n        debt = pays;\n        return Ok(Sale { collateral: balance, debt: debt >> 1, fee: U256::ZERO });\n"),
    # Somebody doesn't pay.
    (SUPPLYING, "cache.a_token, amount)?;\n    mint(", "cache.a_token, amount - (amount >> 4))?;\n    mint("),
    (BORROWING, "        tokens::take(env, state, asset, caller, cache.a_token, paid)?;\n", ""),
    (LIQUIDATING, "    tokens::take(env, state, given.debt, caller, cache.a_token, sale.debt)?;\n", ""),
    (FLASHING, "    tokens::take(env, state, asset, receiver, cache.a_token, sum)?;", "    tokens::take(env, state, asset, receiver, cache.a_token, due.amount)?;"),
    # What somebody owes or has isn't written down.
    (BORROWING, "    if is_first {", "    if false {"),
    (BORROWING, "    if stable + variable - paid == U256::ZERO {", "    if debt == paid {"),
    (BORROWING, "    if stable + variable - paid == U256::ZERO {", "    if false {"),
    (SUPPLYING, "    if was_collateral && amount == balance {", "    if false {"),
    # The treasury gets the lenders' part too.
    (RESERVE, "reserve.accrue(ray_div(part, cache.next_income)?)?;", "reserve.accrue(ray_div(part << 1, cache.next_income)?)?;"),
    (FLASHING, "let for_lenders = due.premium - for_treasury;", "let for_lenders = due.premium << 1;"),
]  # fmt: skip
TEST = {"name": "testRulesOurs", "says": ["emit Broken"], "env": {"HISTORIES": "25"}}

if __name__ == "__main__":
    sys.exit(mistakes.main(HERE, MISTAKES, test=TEST))
