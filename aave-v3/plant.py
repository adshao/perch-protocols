# SPDX-License-Identifier: MIT
"""Plant mistakes in Aave v3's pool, one at a time, and see whether the comparison with the original finds each.

AAVE=path/to/aave-v3-core python3 aave-v3/plant.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402

MATH, USER, RESERVE, ACCOUNT, CHECKS, TOKENS, SUPPLYING, BORROWING, FLASHING, LIQUIDATING, CONTRACT = (
    f"src/{n}.rt"
    for n in (
        "math", "user", "reserve", "account", "checks", "tokens",
        "supplying", "borrowing", "flashing", "liquidating", "contract",
    )
)  # fmt: skip
MISTAKES = [
    (MATH, "Ok(a.wrapping_mul(b).wrapping_add(half).over(one))", "Ok(a.wrapping_mul(b).over(one))"),
    (MATH, "let less_two = if seconds > U256::from(2)", "let less_two = if seconds > U256::from(200000000)"),
    (MATH, "let second = (pairs * squared) >> 1;", "let second = pairs * squared;"),
    (MATH, "if x.high() == 0 { Ok(x.low()) }", "if true { Ok(x.low()) }"),
    (USER, "x != U256::ZERO && x & x.wrapping_sub", "x & x.wrapping_sub"),
    (USER, "if state.reserve(asset).terms().is_siloed() { Some(asset) }", "if false { Some(asset) }"),
    (RESERVE, "if cache.scaled_debt != U256::ZERO {", "if cache.debt_rate != U256::ZERO {"),  # 6
    (RESERVE, "if cache.income_rate != U256::ZERO {", "if true {"),  # The same: without a rate, nothing grows.
    (RESERVE, "- variable_before - stable_before;", "- variable_before - cache.stable_principal;"),
    (RESERVE, "reserve.accrue(ray_div(part, cache.next_income)?)?;", "reserve.accrue(ray_div(part, cache.income)?)?;"),
    (RESERVE, "compound_interest(cache.debt_rate, env.time() - cache.updated)?", "linear_interest(cache.debt_rate, env.time() - cache.updated)"),
    (RESERVE, "average_stable_borrow_rate: cache.next_stable_rate,", "average_stable_borrow_rate: cache.stable_rate,"),
    (RESERVE, "ray_mul(cache.next_scaled_debt, cache.next_debt)?,", "ray_mul(cache.scaled_debt, cache.next_debt)?,"),
    (ACCOUNT, "let same = by.category == terms.category();", "let same = true;"),
    (ACCOUNT, "if in_mode { mode_threshold } else { terms.threshold() }", "terms.threshold()"),
    (ACCOUNT, "out.has_zero_ltv = true;", ""),
    (ACCOUNT, "if terms.threshold() != zero && is_collateral", "if is_collateral"),
    (ACCOUNT, "Ok((price * debt).over(one))", "Ok((price * debt).over(one) + U256::ONE)"),
    (CHECKS, "found.health >= WAD", "found.health > WAD"),
    (CHECKS, "require(!terms.is_frozen(), RESERVE_FROZEN)", "Ok(())"),
    (CHECKS, "        Some(_) => false,\n", "        Some(_) => true,\n"),
    (CHECKS, "None => terms.debt_ceiling() == U256::ZERO,", "None => true,"),
    (CHECKS, "            return Ok(false);\n", ""),
    (TOKENS, "0 => if env.code_size(token) == 0 { Err(reasons::no_token()) } else { Ok(true) },", "0 => Ok(true),"),
    (TOKENS, "Ok(env.answer().word(0) != U256::ZERO)", "Ok(env.answer().word(0) == U256::ONE)"),
    (SUPPLYING, "ray_mul(scaled + U256::from(reserve.claims.first()), cache.next_income)?", "ray_mul(scaled, cache.next_income)?"),
    (SUPPLYING, "require(total <= cap *", "require(total < cap *"),
    (SUPPLYING, "    if was_collateral && borrows_any(state.uses_of(caller)) {", "    if false {"),
    (SUPPLYING, "        if from_before == amount {", "        if from_before <= amount + U256::ONE {"),
    (SUPPLYING, "    if to_before == U256::ZERO {", "    if true {"),
    (BORROWING, "let total = cache.stable_debt + ray_mul", "let total = ray_mul"),
    (BORROWING, "require(terms.is_for_isolated(), ASSET_NOT_BORROWABLE_IN_ISOLATION)?;", ""),
    (BORROWING, "require(U256::from(total) <= ceiling", "require(U256::from(total) < ceiling"),
    (BORROWING, "            Some(asset) => asset == loan.asset,\n", "            Some(_) => true,\n"),
    (BORROWING, "None => !terms.is_siloed(),", "None => true,"),
    (BORROWING, "require(needed <= found.collateral,", "require(needed <= found.collateral + U256::ONE,"),
    (BORROWING, "    require(loan.amount <= most, AMOUNT_BIGGER_THAN_MAX_LOAN_SIZE_STABLE)", "    Ok(())"),
    (BORROWING, "    require(given.amount != U256::MAX || caller == user, NO_EXPLICIT_AMOUNT_TO_REPAY_ON_BEHALF)?;\n", ""),
    (BORROWING, "    if stable + variable - paid == U256::ZERO {", "    if debt == paid {"),
    (BORROWING, "let added = if given.burns { U256::ZERO } else { paid };", "let added = paid;"),
    (BORROWING, "let after = if before <= less { 0 } else { before - less };", "let after = before - less;"),
    (BORROWING, "percent_mul(income, U256::from(9000))?", "percent_mul(income, U256::from(9500))?"),
    (BORROWING, "require(cache.terms.has_stable_rate(), STABLE_BORROWING_NOT_ENABLED)?;\n        check_other", "check_other"),
    (FLASHING, "reserve.accrue(ray_div(for_treasury, cache.next_income)?)?;", "reserve.accrue(ray_div(for_treasury, cache.income)?)?;"),
    (FLASHING, "minted + ray_mul(U256::from(reserve.claims.first()), cache.next_income)?", "minted"),
    (FLASHING, "        (U256::ZERO, U256::ZERO)\n", "        (U256::from(state.premiums.first()), U256::ZERO)\n"),
    (LIQUIDATING, "if health > BAD_HEALTH { 5000 }", "if health < BAD_HEALTH { 5000 }"),
    (LIQUIDATING, "    if owed == sale.debt {", "    if given.amount >= sale.debt {"),
    (LIQUIDATING, "if sale.collateral + sale.fee == balance {", "if sale.collateral == balance {"),
    (LIQUIDATING, "    less_isolated(env, state, user, &cache, sale.debt)?;\n", ""),
    (LIQUIDATING, "        || health < BAD_HEALTH\n", ""),
    (LIQUIDATING, "            bonus = category.bonus();\n", ""),
    (LIQUIDATING, "let first = if variable >= amount { amount } else { variable };", "let first = variable;"),
    (LIQUIDATING, "if ray_div(fee, income)? > scaled { ray_mul(scaled, income)? } else { fee }", "fee"),
    (LIQUIDATING, "    if before != 0 {\n        check_health", "    if before != 0 && category != 0 {\n        check_health"),
    (CONTRACT, "require(number(unbacked) <= cap, UNBACKED_MINT_CAP_EXCEEDED)?;", ""),
    (CONTRACT, "    while id < count && state.asset(id) != zero() {", "    while id < count {"),
    (CONTRACT, "require(lent == U256::ZERO && reserve.claims.first() == 0,", "require(lent == U256::ZERO,"),
    (CONTRACT, "            reserve.claims.set_first(0);\n", ""),
    (BORROWING, "require(total <= cap.wrapping_mul(one)", "require(total < cap.wrapping_mul(one)"),
]  # fmt: skip
SAME = {7}

if __name__ == "__main__":
    sys.exit(mistakes.main(HERE, MISTAKES, SAME, runs=150))
