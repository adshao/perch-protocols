# SPDX-License-Identifier: GPL-2.0-or-later
"""Plant mistakes in Morpho, one at a time, and see whether the comparison with the original finds each.

MORPHO=path/to/morpho-blue python3 morpho/plant.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402

MISTAKES = [
    ("src/math.rt", "(x * y + (d - U256::ONE)) / d", "x * y / d"),
    ("src/math.rt", "first + second + third", "first + second"),
    ("src/math.rt", "U256::from(1_000_000)\n", "U256::from(1_000_001)\n"),
    ("src/math.rt", "if x.high() != 0 {", "if false {"),
    ("src/tokens.rt", "if env.answered() == 0 {\n        return Ok(true);", "if env.answered() == 0 {\n        return Ok(false);"),
    ("src/tokens.rt", "if env.answered() < 32 {", "if false {"),
    ("src/contract.rt", "if lltv >= wad() {", "if lltv > wad() {"),
    ("src/contract.rt", "if new_fee > U256::from(250_000_000_000_000_000) {", "if new_fee >= U256::from(250_000_000_000_000_000) {"),
    ("src/contract.rt", "    accrue(env, state, &params, id)?;\n    state.market.at_mut(id).terms.set_second", "    state.market.at_mut(id).terms.set_second"),
    ("src/contract.rt", "market.supplied() - fee_amount", "market.supplied()"),
    ("src/contract.rt", "events::accrue_interest(env, id, rate, interest, fee_shares);", "events::accrue_interest(env, id, rate, interest, U256::ZERO);"),
    ("src/contract.rt", "(assets, to_shares_up(assets, total, count))\n    } else {\n        (to_assets_down(shares, total, count), shares)\n    };\n    let held", "(assets, to_shares_down(assets, total, count))\n    } else {\n        (to_assets_down(shares, total, count), shares)\n    };\n    let held"),
    ("src/contract.rt", "check_authorized(env, state, on_behalf)?;\n    accrue(env, state, &params, id)?;\n\n    let taken", "accrue(env, state, &params, id)?;\n\n    let taken"),
    ("src/contract.rt", "    check_healthy(env, state, &params, id, on_behalf)?;\n    state.market.at(id).check_liquidity()?;", "    state.market.at(id).check_liquidity()?;"),
    ("src/contract.rt", "if self.borrow.first() > self.supply.first() {", "if self.borrow.first() >= self.supply.first() {"),
    ("src/contract.rt", "to_u128(zero_floor_sub(market.borrowed(), assets))?", "to_u128(market.borrowed() - assets)?"),
    ("src/contract.rt", "least(most, w_div_down", "least(w_div_down(most, wad()), w_div_down"),  # The same, so it may not be found.
    ("src/contract.rt", "let worth = mul_div_up(seized_assets, price, price_scale());", "let worth = mul_div_down(seized_assets, price, price_scale());"),
    ("src/contract.rt", "        market.supply.set_first(supplied);\n        let count", "        let count"),
    ("src/contract.rt", "bad_assets = least(market.borrowed(), to_assets_up(bad_shares, market.borrowed(), market.borrow.second()));", "bad_assets = to_assets_up(bad_shares, market.borrowed(), market.borrow.second());"),
    ("src/contract.rt", "    if left == 0 {", "    if left <= 1 {"),
    ("src/contract.rt", "    most >= owed\n", "    most > owed\n"),
    ("src/contract.rt", "if env.time() > authorization.deadline {", "if env.time() >= authorization.deadline {"),
    ("src/contract.rt", "next.set(authorization.nonce + U256::ONE);", ""),
    ("src/contract.rt", "tokens::send(env, state, params.collateral_token, caller, seized)?;\n    if data.len() > 0 {\n        i_callbacks::on_morpho_liquidate(env, state, caller, repaid, &data)?;\n    }", "if data.len() > 0 {\n        i_callbacks::on_morpho_liquidate(env, state, caller, repaid, &data)?;\n    }\n    tokens::send(env, state, params.collateral_token, caller, seized)?;"),
]  # fmt: skip

if __name__ == "__main__":
    # Number 16 changes nothing.
    sys.exit(mistakes.main(HERE, MISTAKES, {16}))
