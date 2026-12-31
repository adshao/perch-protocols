# SPDX-License-Identifier: GPL-2.0-or-later
"""Plant mistakes in Uniswap v3, one at a time, and see whether the comparison with the original finds each.

V3_CORE=path/to/@uniswap/v3-core python3 uniswap-v3/plant.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402

POOL, ORACLE, PRICE, RANGE, STEP, TICK, BITMAP, SLOT0, FULL, FACTORY = (
    *(f"pool/src/{n}.rt" for n in ("contract", "oracle", "price", "range", "step", "tick", "bitmap", "slot0", "full")),
    "factory/src/contract.rt",
)
MISTAKES = [
    (POOL, "    state.slot0.set(start.with_open(false).word());\n", ""),
    (POOL, "limit < start.price() && limit > min_price()", "limit <= start.price() && limit > min_price()"),
    (POOL, "limit > start.price() && limit < max_price()", "limit > start.price() && limit <= max_price()"),
    (POOL, "let share = if down { start.fees() & 15 } else { start.fees() >> 4 };", "let share = if down { start.fees() >> 4 } else { start.fees() & 15 };"),
    (POOL, "if down { net.wrapping_neg() } else { net }", "net"),
    (POOL, "at.tick = if down { tick - 1 } else { tick };", "at.tick = tick;"),
    (POOL, "        } else if at.price != from {\n", "        } else {\n"),  # 6
    (POOL, "if at.tick != start.tick() {", "if at.price != start.price() {"),
    (POOL, "                    has_sums = true;\n", ""),  # The same: it only reads them again.
    (POOL, "            earned = earned.wrapping_sub(part);\n", ""),
    (POOL, "if add(before, paid.bits())? > balance(env, state, token_in)? {", "if add(before, paid.bits())? > add(balance(env, state, token_in)?, U256::ONE)? {"),
    (POOL, "    if amount1 != U256::ZERO && add(before1, amount1)? >", "    if amount1 != U256::ZERO && add(before0, amount1)? >"),
    (POOL, "if amount > 0 && amount == there { amount - 1 } else { amount }", "amount"),
    (POOL, "x == 0 || (x >= 4 && x <= 10)", "x == 0 || (x >= 4 && x <= 11)"),
    (POOL, "    only_owner(env, state)?;\n    let (there0", "    let (there0"),
    (POOL, "        if flips_upper {\n            state.ticks.at_mut(word_of(upper)).clear();\n        }\n", ""),
    (POOL, "update(lower <= tick, by, &seen, false, most)", "update(lower < tick, by, &seen, false, most)"),
    (POOL, "    } else if tick < upper {\n        let liquidity", "    } else if tick <= upper {\n        let liquidity"),
    (POOL, "let part = paid.over(U256::from(share as u128));", "let part = if share == 0 { U256::ZERO } else { paid / U256::from(share as u128 + 1) };"),
    (POOL, "    if env.answered() < 32 {\n        return Err(silent());\n    }\n    if env.answer()", "    if env.answered() < 32 {\n        return Err(reasons::transfer_failed());\n    }\n    if env.answer()"),
    (POOL, "        low.less(high)\n", "        high.less(low)\n"),
    (POOL, "with_part(0, 32, U256::ONE)", "with_part(0, 32, U256::ZERO)"),
    (ORACLE, "if liquidity > 0 { liquidity } else { 1 }", "liquidity"),
    (ORACLE, "start.next_count() > count && i + 1 == count", "start.next_count() > count"),
    (ORACLE, "    if a <= now && b <= now {\n        return a <= b;\n    }\n", "    if true {\n        return a <= b;\n    }\n"),
    (ORACLE, "let each = short(after.ticks - before.ticks) / whole as i64;\n    let ticks = short(before.ticks.wrapping_add(each.wrapping_mul(part as i64)));", "let each = short(after.ticks - before.ticks) * part as i64;\n    let ticks = short(before.ticks.wrapping_add(each / whole as i64));"),
    (ORACLE, "let oldest = if oldest.is_written { oldest } else { read(all, 0) };", ""),
    (PRICE, "Ok(div_up(mul_div_up(worth, width, high)?, low))", "Ok(mul_div_up(worth, width, high)?.over(low))"),
    (PRICE, "if fits && by >= worth {", "if fits {"),
    (PRICE, "let change = mul_div_up(amount, one(), by)?;", "let change = mul_div(amount, one(), by)?;"),
    (RANGE, "let net = if upper { net.wrapping_sub(change) } else { net.wrapping_add(change) };", "let net = net.wrapping_add(change);"),
    (RANGE, "if after > most {", "if after >= most {"),
    (RANGE, "MAX_TICK / spacing - MIN_TICK / spacing + 1", "MAX_TICK / spacing - MIN_TICK / spacing"),
    (RANGE, "    } else if now >= upper {", "    } else if now > upper {"),
    (STEP, "(next, if gives > wanted { wanted } else { gives })", "(next, gives)"),
    (STEP, "given.wrapping_sub(takes) };", "given.wrapping_sub(less) };"),
    (TICK, "|| price_at(high)? > price", "|| price_at(high)? >= price"),
    (BITMAP, "if tick % spacing < 0 { tick / spacing - 1 }", "if tick < 0 { tick / spacing - 1 }"),
    (FACTORY, "fee >= 1_000_000", "fee > 1_000_000"),
    (FACTORY, "spacing >= 16384", "spacing > 16384"),
    (FACTORY, "    state.pools.at_mut(token1).at_mut(token0).at_mut(rate).set(pool.bits());\n", ""),
    (FACTORY, "    state.terms.set(U256::ZERO);\n", ""),
]  # fmt: skip
SAME = {8}

if __name__ == "__main__":
    parts = {"pool": ["--match-contract", "PoolTest"], "factory": ["--match-contract", "FactoryTest"]}
    sys.exit(mistakes.main(HERE, MISTAKES, SAME, parts, 500))
