# SPDX-License-Identifier: GPL-3.0-or-later
"""Plant mistakes in the pair, one at a time, and see that its proofs then fail.

python3 uniswap-v2/pair/plant.py
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[2] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import refuse  # noqa: E402

POOL, MATH = "contract.rt", "math.rt"
MISTAKES = [
    ("the lock isn't closed", POOL, "    state.unlocked.set(U256::ZERO);\n", ""),
    ("nobody looks at the lock", POOL, "if state.unlocked.get() != U256::ONE {", "if false {"),
    ("anybody chooses the tokens", POOL, "if env.caller() != factory_of(state) {", "if false {"),
    ("a swap costs 0.2%", POOL, "mul(received, U256::from(3))?", "mul(received, U256::from(2))?"),
    ("a swap may cost a millionth of the pool", POOL, "U256::from(1_000_000))? {", "U256::from(999_999))? {"),
    ("a swap may ask for all of the first reserve", POOL, "if amount0_out >= before.first ||", "if amount0_out > before.first ||"),
    ("a big balance is cut off", POOL, "if first > most() || second > most() {", "if second > most() {"),
    ("a deposit counts by its better half", MATH, "if x < y { x } else { y }", "if x < y { y } else { x }"),
    ("shares are rounded up", POOL, "div(mul(amount0, supply)?, before.first)?;", "div(mul(amount0, supply)?, before.first)?.wrapping_add(U256::ONE);"),
    ("the first shares aren't a root", POOL, "sub(sqrt(mul(amount0, amount1)?), minimum)?", "sub(mul(amount0, amount1)?, minimum)?"),
    ("the protocol gets a fifth", POOL, "mul(root, U256::from(5))?", "mul(root, U256::from(4))?"),
    ("a payout is measured by less supply", POOL, "div(mul(shares, balance0)?, supply)?", "div(mul(shares, balance0)?, sub(supply, U256::ONE)?)?"),
    ("shares aren't burned", POOL, "    claims::burn(env, state, this, shares)?;\n", ""),
    ("a sum may overflow", MATH, "if z < x { Err(reasons::add_overflow()) } else { Ok(z) }", "Ok(z)"),
]  # fmt: skip

if __name__ == "__main__":
    sys.exit(refuse.main(HERE, MISTAKES))
