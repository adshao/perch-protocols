# SPDX-License-Identifier: GPL-2.0-or-later
"""Plant mistakes in Morpho, one at a time, and see that the proofs about its money then fail.

python3 morpho/plant_proofs.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import refuse  # noqa: E402

MARKETS, MATH = "contract.rt", "math.rt"
SUPPLIED = """(assets, to_shares_down(assets, total, count))
    } else {
        (to_assets_up(shares, total, count), shares)
    };
    let held"""
WITHDRAWN = """(assets, to_shares_up(assets, total, count))
    } else {
        (to_assets_down(shares, total, count), shares)
    };
    let held"""
BORROWED = """(assets, to_shares_up(assets, total, count))
    } else {
        (to_assets_down(shares, total, count), shares)
    };
    let added"""
REPAID = """(assets, to_shares_down(assets, total, count))
    } else {
        (to_assets_up(shares, total, count), shares)
    };
    // `assets`"""
MISTAKES = [
    ("a supplier gets the shares rounded up", MARKETS, SUPPLIED, SUPPLIED.replace("to_shares_down", "to_shares_up")),
    ("shares are sold for too little", MARKETS, SUPPLIED, SUPPLIED.replace("to_assets_up", "to_assets_down")),
    ("too few shares are taken for a withdrawal", MARKETS, WITHDRAWN, WITHDRAWN.replace("to_shares_up", "to_shares_down")),
    ("too much is paid for shares", MARKETS, WITHDRAWN, WITHDRAWN.replace("to_assets_down", "to_assets_up")),
    ("a borrower owes too few shares", MARKETS, BORROWED, BORROWED.replace("to_shares_up", "to_shares_down")),
    ("too much is lent for shares", MARKETS, BORROWED, BORROWED.replace("to_assets_down", "to_assets_up")),
    ("too many shares of a debt are paid off", MARKETS, REPAID, REPAID.replace("to_shares_down", "to_shares_up")),
    ("too little pays off shares of a debt", MARKETS, REPAID, REPAID.replace("to_assets_up", "to_assets_down")),
    ("anybody may withdraw", MARKETS, "    check_authorized(env, state, on_behalf)?;\n    accrue(env, state, &params, id)?;\n\n    let market = state.market.at(id);\n    let (total, count) = (market.supplied()", "    accrue(env, state, &params, id)?;\n\n    let market = state.market.at(id);\n    let (total, count) = (market.supplied()"),
    ("anybody may take the collateral", MARKETS, "check_authorized(env, state, on_behalf)?;\n    accrue(env, state, &params, id)?;\n\n    let taken", "accrue(env, state, &params, id)?;\n\n    let taken"),
    ("a loan needs no collateral", MARKETS, "    check_healthy(env, state, &params, id, on_behalf)?;\n    state.market.at(id).check_liquidity()?;", "    state.market.at(id).check_liquidity()?;"),
    ("the collateral of a debt may be taken", MARKETS, "    check_healthy(env, state, &params, id, on_behalf)?;\n\n    let caller = env.caller();\n    events::withdraw_collateral", "\n    let caller = env.caller();\n    events::withdraw_collateral"),
    ("anybody can be liquidated", MARKETS, "if healthy_at(state, &params, id, borrower, price) {", "if false {"),
    ("a bad debt stays with the suppliers' assets", MARKETS, "        market.supply.set_first(supplied);\n        let count", "        let count"),
    ("a debt is dropped while there is collateral", MARKETS, "    if left == 0 {", "    if left <= 1 {"),
    ("more may be lent than there is", MARKETS, "if self.borrow.first() > self.supply.first() {", "if false {"),
    ("the fee may be half of the interest", MARKETS, "if new_fee > U256::from(250_000_000_000_000_000) {", "if new_fee > U256::from(500_000_000_000_000_000) {"),
    ("the fee is paid at a price without its own part", MARKETS, "market.supplied() - fee_amount", "market.supplied() - fee_amount - fee_amount"),
    ("the fee's shares aren't in the total", MARKETS, "            market.supply.set_second(total);\n", ""),
    ("suppliers get no interest", MARKETS, "        market.supply.set_first(supplied);\n        let fee", "        let fee"),
    ("a supply takes one token less", MARKETS, "tokens::take(env, state, params.loan_token, caller, assets)?;\n    Ok((assets, shares))\n}\n\npub fn withdraw", "tokens::take(env, state, params.loan_token, caller, assets - U256::ONE)?;\n    Ok((assets, shares))\n}\n\npub fn withdraw"),
    ("a flash loan needn't come back", MARKETS, "    i_callbacks::on_morpho_flash_loan(env, state, caller, assets, &data)?;\n    tokens::take(env, state, token, caller, assets)", "    i_callbacks::on_morpho_flash_loan(env, state, caller, assets, &data)"),
    ("the interest leaves out a term", MATH, "first + second + third", "first + second"),
    ("the interest counts a second too much", MARKETS, "w_taylor_compounded(rate, elapsed)", "w_taylor_compounded(rate, elapsed + U256::ONE)"),
    ("a bad debt costs the suppliers one more", MARKETS, "let supplied = market.supply.first() - gone;", "let supplied = market.supply.first() - gone - 1;"),
    ("a bad debt leaves the borrower's shares", MARKETS, "        state.position.at_mut(id).at_mut(borrower.bits()).debt.set_first(0);\n", ""),
    ("a big number is cut off", MATH, "if x.high() != 0 {", "if false {"),
    ("the liquidator gets the other token", MARKETS, "tokens::send(env, state, params.collateral_token, caller, seized)?;", "tokens::send(env, state, params.loan_token, caller, seized)?;"),
]  # fmt: skip

if __name__ == "__main__":
    sys.exit(refuse.main(HERE, MISTAKES, 4))
