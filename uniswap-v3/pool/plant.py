# SPDX-License-Identifier: GPL-2.0-or-later
"""Plant mistakes in the pool, one at a time, and see that its proofs then fail.

python3 uniswap-v3/pool/plant.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[2] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import refuse  # noqa: E402

POOL, FULL = "contract.rt", "full.rt"
FIRST = "        owed.set_first(owed.first() - amount0);\n"
SECOND = "        owed.set_second(owed.second() - amount1);\n"
OWNER = "if env.caller() != owner { Err(silent()) } else { Ok(()) }"
BEFORE = "    let (before0, before1) = (balance(env, state, first)?, balance(env, state, second)?);\n"
LOANS = """    if amount0 != U256::ZERO {
        pay(env, state, first, recipient, amount0)?;
    }
    if amount1 != U256::ZERO {
        pay(env, state, second, recipient, amount1)?;
    }
"""
MINT_BEFORE = """    let before0 = if amount0 != U256::ZERO { balance(env, state, first)? } else { U256::ZERO };
    let before1 = if amount1 != U256::ZERO { balance(env, state, second)? } else { U256::ZERO };
"""
MINT_TELLS = "    i_callbacks::uniswap_v3_mint_callback(env, state, caller, amount0, amount1, &data)?;\n"
OWES = "    state.positions.at_mut(key(owner, lower, upper)).owe(amount0, amount1);\n"
SWAP_BEFORE = "    let before = balance(env, state, token_in)?;\n"
SWAP_TELLS = "    let caller = env.caller();\n    i_callbacks::uniswap_v3_swap_callback(env, state, caller, amount0, amount1, &data)?;\n"
MISTAKES = [
    ("the lock isn't closed", POOL, "    state.slot0.set(now.with_open(false).word());\n    Ok(())", "    Ok(())"),
    ("nobody looks at the lock", POOL, "    if !now.is_open() {\n        return Err(reasons::locked());", "    if false {\n        return Err(reasons::locked());"),
    ("the pool stays locked", POOL, "    state.slot0.set(now(state).with_open(true).word());\n", ""),
    ("anybody has the owner's rights", POOL, OWNER, "Ok(())"),
    ("the protocol may take a third", POOL, "(x >= 4 && x <= 10)", "(x >= 3 && x <= 10)"),
    ("the protocol's part may be anything from 4 on", POOL, "(x >= 4 && x <= 10)", "(x >= 4)"),
    ("the parts change places", POOL, "now.with_fees(share0 + (share1 << 4))", "now.with_fees(share1 + (share0 << 4))"),
    ("the last unit is taken too", POOL, "if amount > 0 && amount == there { amount - 1 } else { amount }", "amount"),
    ("the protocol gets more than there is", POOL, "    let amount = least(asked, there);\n", "    let amount = asked;\n"),
    ("what the protocol took is still owed", POOL, "        state.protocol_fees.set_first(there0 - amount0);\n", ""),
    ("the protocol gets the other token", POOL, "        state.protocol_fees.set_first(there0 - amount0);\n        let token = first(env);", "        state.protocol_fees.set_first(there0 - amount0);\n        let token = second(env);"),
    ("a position gets more than is owed", POOL, "(least(most0, owed.first()), least(most1, owed.second()))", "(least(most0, owed.first()), most1)"),
    ("what was collected is still owed", POOL, FIRST, ""),
    ("the wrong half is lowered", POOL, SECOND, SECOND.replace("set_second", "set_first")),
    ("a position is paid out for whoever is named", POOL, "    let key = key(owner, lower, upper);\n    let owed =", "    let key = key(recipient, lower, upper);\n    let owed ="),
    ("positions with the same lower tick are one", POOL, "    let key = key(owner, lower, upper);\n    let owed =", "    let key = key(owner, lower, lower);\n    let owed ="),
    ("the caller gets what others should", POOL, SECOND + "        let token = second(env);\n        pay(env, state, token, recipient,", SECOND + "        let token = second(env);\n        pay(env, state, token, owner,"),
    ("a token may refuse", POOL, "if env.answer().word(0) == U256::ZERO { Err(reasons::transfer_failed()) } else { Ok(()) }", "Ok(())"),
    ("a token may fail", POOL, "    if !env.call(state, token, U256::ZERO, &data) {\n        return Err(reasons::transfer_failed());\n    }\n    if env.answered() == 0 {", "    env.call(state, token, U256::ZERO, &data);\n    if env.answered() == 0 {"),
    ("a loan's fee is rounded down", POOL, "(mul_div_up(amount0, rate, whole)?,", "(mul_div(amount0, rate, whole)?,"),
    ("a loan costs nothing", POOL, "if add(before0, fee0)? > after0 {", "if before0 > after0 {"),
    ("nobody looks whether the second loan is back", POOL, "    if add(before1, fee1)? > after1 {\n        return Err(reasons::fee_1());\n    }\n", ""),
    ("the second loan is measured by the first token", POOL, "if add(before1, fee1)? > after1 {", "if add(before0, fee1)? > after1 {"),
    ("the pool looks what it has when the loan is out", POOL, BEFORE + LOANS, LOANS + BEFORE),
    ("a loan goes to the caller", POOL, "pay(env, state, first, recipient, amount0)?", "pay(env, state, first, caller, amount0)?"),
    ("both loans are of the first token", POOL, "pay(env, state, second, recipient, amount1)?", "pay(env, state, first, recipient, amount1)?"),
    ("the liquidity gets the protocol's part too", POOL, "mul_div(paid.wrapping_sub(part), U256::new(1, 0)", "mul_div(paid, U256::new(1, 0)"),
    ("the protocol's parts of a loan change places", POOL, "let share = if is_first { fees & 15 } else { fees >> 4 };", "let share = if is_first { fees >> 4 } else { fees & 15 };"),
    ("the second loan's fee counts as the first's", POOL, "earn(state, false, paid1, liquidity)?;", "earn(state, true, paid1, liquidity)?;"),
    ("a division forgets what the remainder borrows", FULL, "    if rest > low {\n        high = high.wrapping_sub(U256::ONE);\n    }\n", ""),
    ("a division's inverse has half of its bits", FULL, "    inverse = inverse.wrapping_mul(two.wrapping_sub(odd.wrapping_mul(inverse)));\n    Ok(", "    Ok("),
    ("a deposit is somebody else's", POOL, "modify(env, state, recipient, lower, upper, to_change(amount)?)?", "modify(env, state, env.caller(), lower, upper, to_change(amount)?)?"),
    ("a deposit is between other ticks", POOL, "modify(env, state, recipient, lower, upper, to_change(amount)?)?", "modify(env, state, recipient, lower, lower, to_change(amount)?)?"),
    ("a deposit adds twice as much", POOL, "modify(env, state, recipient, lower, upper, to_change(amount)?)?", "modify(env, state, recipient, lower, upper, to_change(amount << 1)?)?"),
    ("a deposit of the first token isn't looked for", POOL, "if amount0 != U256::ZERO && add(before0, amount0)? > balance(env, state, first)? {", "if amount0 != U256::ZERO && before0 > balance(env, state, first)? {"),
    ("a deposit of the second token isn't looked for", POOL, "    if amount1 != U256::ZERO && add(before1, amount1)? > balance(env, state, second)? {\n        return Err(reasons::too_little_1());\n    }\n", ""),
    ("a deposit of the second token is measured by the first", POOL, "add(before1, amount1)? > balance(env, state, second)?", "add(before1, amount1)? > balance(env, state, first)?"),
    ("the pool looks what it has when the deposit is there", POOL, MINT_BEFORE + MINT_TELLS, MINT_TELLS + MINT_BEFORE),
    ("a deposit's worth is told the wrong way round", POOL, "events::mint(env, caller, recipient, lower, upper, amount, amount0, amount1);\n    unlock(state);\n    Ok((amount0, amount1))", "events::mint(env, caller, recipient, lower, upper, amount, amount0, amount1);\n    unlock(state);\n    Ok((amount1, amount0))"),
    ("a withdrawal adds liquidity", POOL, "-to_change(amount)?)?;", "to_change(amount)?)?;"),
    ("what was taken out isn't owed", POOL, OWES, ""),
    ("what was taken out is owed the wrong way round", POOL, OWES, OWES.replace("amount0, amount1", "amount1, amount0")),
    ("what was taken out is owed on another position", POOL, OWES, OWES.replace("lower, upper", "lower, lower")),
    ("what was taken out is owed twice", POOL, OWES, OWES + OWES),
    ("nobody looks at the lock before a swap", POOL, "    if !start.is_open() {\n        return Err(reasons::locked());", "    if false {\n        return Err(reasons::locked());"),
    ("the pool is open during a swap", POOL, "    state.slot0.set(start.with_open(false).word());\n", ""),
    ("a swap gives to the caller", POOL, "pay(env, state, token_out, recipient,", "pay(env, state, token_out, env.caller(),"),
    ("a swap gives the token that it takes", POOL, "pay(env, state, token_out, recipient,", "pay(env, state, token_in, recipient,"),
    ("a swap gives as much as it takes", POOL, "given.wrapping_neg().bits())?", "paid.bits())?"),
    ("a swap costs nothing", POOL, "if add(before, paid.bits())? > balance(env, state, token_in)? {", "if before > balance(env, state, token_in)? {"),
    ("a swap costs what it gives", POOL, "if add(before, paid.bits())? >", "if add(before, given.bits())? >"),
    ("the pool looks what it has when a swap is paid", POOL, SWAP_BEFORE + SWAP_TELLS, SWAP_TELLS + SWAP_BEFORE),
    ("a swap goes the other way", POOL, "let (token_in, token_out) = if zero_for_one {", "let (token_in, token_out) = if !zero_for_one {"),
    ("a swap's amounts are told the wrong way round", POOL, "end.tick);\n    unlock(state);\n    Ok((amount0, amount1))", "end.tick);\n    unlock(state);\n    Ok((amount1, amount0))"),
    ("the pool stays locked after a swap", POOL, "end.tick);\n    unlock(state);\n", "end.tick);\n"),
]  # fmt: skip

if __name__ == "__main__":
    sys.exit(refuse.main(HERE, MISTAKES, 4))
