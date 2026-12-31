# SPDX-License-Identifier: GPL-3.0-or-later
"""Plant mistakes in Uniswap v2, one at a time, and see whether the comparison with the original finds each.

V2_CORE=path/to/v2-core python3 uniswap-v2/plant.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402

POOL, CLAIMS, MATH, FACTORY = (
    "pair/src/contract.rt",
    "pair/src/claims.rt",
    "pair/src/math.rt",
    "factory/src/contract.rt",
)
MISTAKES = [
    (MATH, "while x < z {", "while x <= z && x != z {"),  # The same.
    (MATH, "if y <= U256::from(3) {", "if y <= U256::from(4) {"),
    (MATH, "if x < y { x } else { y }", "if x < y { y } else { x }"),
    (MATH, "if z < x { Err(reasons::add_overflow()) } else { Ok(z) }", "Ok(z)"),
    (CLAIMS, "if left.get() != U256::MAX {", "if true {"),
    (CLAIMS, "if deadline < env.time() {", "if deadline <= env.time() {"),
    (CLAIMS, "if found.bits() == U256::ZERO || found != owner {", "if found != owner {"),
    (CLAIMS, "    next.set(nonce.wrapping_add(U256::ONE));\n", ""),
    (CLAIMS, "    let held = state.balance_of.at_mut(to.bits());\n    held.set(add(held.get(), value)?);\n    events::transfer(env, from,", "    let held = state.balance_of.at_mut(to.bits());\n    held.set(held.get().wrapping_add(value));\n    events::transfer(env, from,"),  # The same: nobody has more than there is.
    (POOL, "if env.caller() != factory_of(state) {", "if false {"),
    (POOL, "    state.unlocked.set(U256::ZERO);\n", ""),
    (POOL, "    if env.answered() == 0 {\n        return Ok(());", "    if env.answered() == 0 {\n        return Err(reasons::transfer_failed());"),
    (POOL, "if first > most() || second > most() {", "if first >= most() || second > most() {"),
    (POOL, "let elapsed = now.wrapping_sub(reserves(state).time);", "let elapsed = if now < reserves(state).time { 0 } else { now - reserves(state).time };"),
    (POOL, "(before.first << 112).over(before.second)", "(first << 112).over(second)"),
    (POOL, "        if last != U256::ZERO {\n            state.k_last.set(U256::ZERO);\n        }", ""),
    (POOL, "mul(root, U256::from(5))?", "mul(root, U256::from(6))?"),
    (POOL, "if root > root_last {", "if root >= root_last {"),  # The same: no shares come of it.
    (POOL, "    let supply = state.total_supply.get();\n    let shares = if", "    let supply = state.total_supply.get();\n    let fees = fees && supply != U256::from(1000);\n    let shares = if"),
    (POOL, "        claims::mint(env, state, Address::of(U256::ZERO), minimum)?;\n", ""),
    (POOL, "    if amount0 == U256::ZERO || amount1 == U256::ZERO {", "    if amount0 == U256::ZERO && amount1 == U256::ZERO {"),
    (POOL, "if amount0_out >= before.first || amount1_out >= before.second {", "if amount0_out > before.first || amount1_out > before.second {"),
    (POOL, "if to == first || to == second {", "if to == first {"),
    (POOL, "mul(received, U256::from(3))?", "mul(received, U256::from(2))?"),
    (POOL, "if after < mul(mul(before.first, before.second)?, U256::from(1_000_000))? {", "if after <= mul(mul(before.first, before.second)?, U256::from(1_000_000))? {"),
    (POOL, "    if amount0_in == U256::ZERO && amount1_in == U256::ZERO {\n        return Err(reasons::insufficient_input_amount());\n    }\n", ""),
    (POOL, "    let more = sub(balance, reserves(state).second)?;", "    let more = sub(balance, reserves(state).first)?;"),
    (FACTORY, "if first.bits() == U256::ZERO {", "if false {"),
    (FACTORY, "    state.pairs.at_mut(second.bits()).at_mut(first.bits()).set(pair.bits());\n", ""),
    (FACTORY, "if state.pairs.at(first.bits()).at(second.bits()).get() != U256::ZERO {", "if false {"),
    (FACTORY, "salt.set_word(8, second.bits());", "salt.set_word(8, first.bits());"),
]  # fmt: skip

if __name__ == "__main__":
    parts = {"pair": ["--match-contract", "PairTest"], "factory": ["--match-contract", "FactoryTest"]}
    sys.exit(mistakes.main(HERE, MISTAKES, {0, 8, 17}, parts, runs=600))
