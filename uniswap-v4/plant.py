# SPDX-License-Identifier: Apache-2.0
"""Plant mistakes in v4, one at a time, and see whether the comparison with the original finds each.

Usage: python3 uniswap-v4/plant.py BUILD [NUMBER...], after a run of check.sh that left BUILD.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
MISTAKES = [
    ("pool", "if upper { net.wrapping_sub(change) }", "if !upper { net.wrapping_sub(change) }"),
    ("pool", "before == 0 && tick <= now", "before == 0 && tick < now"),
    ("pool", "} else if now >= upper {", "} else if now > upper {"),
    ("pool", "tick = if zero_for_one { next_tick - 1 }", "tick = if zero_for_one { next_tick }"),
    ("pool", "if at_upper > most", "if at_upper > at_upper"),
    ("pool", "if fee == protocol_fee {", "if false {"),
    ("pool", "let below = if MIN_TICK % spacing < 0 { below - 1 } else { below };", ""),
    ("pool", "limit <= min_price()", "limit < min_price()"),
    ("bitmap", "if tick % spacing < 0 { steps - 1 } else { steps }", "steps"),
    (
        "price",
        "return Ok(div_up(worth, worth.over(price) + amount));",
        "return Ok(div_up(worth, worth.over(price)));",
    ),  # Only MATH reaches it.
    ("price", "if up && worth", "if !up && worth"),
    ("position", "return Err(plain(0xaefeb924));", "return Ok((U256::ZERO, U256::ZERO));"),
    ("debts", "if after == I256::ZERO {", "if before == I256::ZERO && after == I256::ZERO {"),
    ("hooks", "env.caller() != key.hooks", "true"),
    ("hooks", "if answer.len() != 96", "if answer.len() < 96"),
    ("hooks", "if trade.amount.is_negative() == trade.zero_for_one", "if trade.zero_for_one"),
    ("hooks", "let mut unspecified = before.second;", "let mut unspecified = 0;"),
    ("hooks", "if amount.is_negative() { left > I256::ZERO }", "if amount.is_negative() { false }"),
    ("claims", "if allowed != U256::MAX", "if true"),
    ("currency", "env.answer().word(0) == U256::ONE", "true"),
    (
        "manager",
        "no_delegate(env)?;\n    let id = key.id();\n    state.pools.at(id).check_initialized()?;\n    hooks::before_donate",
        "let id = key.id();\n    state.pools.at(id).check_initialized()?;\n    hooks::before_donate",
    ),
    ("manager", "data.set_word(128, word_of(tick));", "data.set_word(128, number(fee));"),
    ("input", "if word > U256::ONE", "if false"),
    ("input", "word >> 24 == U256::ZERO", "word >> 25 == U256::ZERO"),
]
# The histories of the manager have no amounts that are large enough for these. The comparison of the math has.
MATH = {"return Ok(div_up(worth, worth.over(price) + amount));"}


def attempt(work, build, number, mistake):
    name, old, new = mistake or ("pool", "", "")
    root = work / str(number)
    for folder in ("compiler", "library", "prover", "tool"):
        shutil.copytree(PERCH / folder, root / folder)
    shutil.copytree(HERE, root / "v4")
    if mistake:
        source = root / f"v4/src/{name}.rt"
        text = source.read_text()
        assert text.count(old) == 1, f"{name} has {text.count(old)} of: {old}"
        source.write_text(text.replace(old, new))
    subprocess.run(["bash", root / "compiler/mir.sh", root / "mir", "evm", f"v4={root / 'v4'}"], check=True, capture_output=True)
    crates = [root / f"mir/{c}.rtm" for c in ("core", "evm", "v4")]
    math = old in MATH
    if math:
        entry = ["v4::probe::main", *crates]
    else:
        entry = ["v4::manager::main", *crates, "--creates", "v4::manager::create"]
    entry += ["--output", root / "code"]
    subprocess.run([sys.executable, root / "compiler/build.py", *entry], check=True, capture_output=True)
    hexes = f"planted-{number}.hex"
    (build / "forge" / hexes).write_text("0x" + (root / "code").read_text())
    run = [
        "forge",
        "test",
        "--match-contract",
        "Math" if math else "Twin",
        "--no-match-test",
        "Rates",
        "--fuzz-seed",
        "7",
    ]
    result = subprocess.run(
        run, cwd=build / "forge", env=os.environ | {"RUNTIME": hexes}, capture_output=True, text=True
    )
    (build / "forge" / hexes).unlink()
    assert "Ran 1 test suite" in result.stdout, result.stdout + result.stderr
    why = [line for line in result.stdout.splitlines() if line.startswith("[FAIL")]
    return why[0].split(";")[0][:60] if why else None


def main():
    build = Path(sys.argv[1]).resolve()
    chosen = [MISTAKES[int(i)] for i in sys.argv[2:]] or MISTAKES
    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(6) as pool:
        # A test that fails without a mistake would seem to find them all.
        why = attempt(Path(work), build, "none", None)
        assert why is None, f"The test fails without any mistake: {why}"
        jobs = [pool.submit(attempt, Path(work), build, i, m) for i, m in enumerate(chosen)]
        found = 0
        for (name, old, new), job in zip(chosen, jobs):
            why = job.result()
            found += why is not None
            print(f"{'found ' if why else 'MISSED'} {name}: {old.splitlines()[0][:60]}  {why or ''}", flush=True)
    print(f"{found} of {len(chosen)} mistakes found")
    sys.exit(found != len(chosen))


if __name__ == "__main__":
    main()
