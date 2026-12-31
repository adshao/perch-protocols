# SPDX-License-Identifier: GPL-2.0-or-later
"""Plant the mistakes of `plant_proofs.py`, one at a time, and see whether the test of the rules finds each. This tells
how good the test is, which is all that there is for the original.

MORPHO=path/to/morpho-blue python3 morpho/plant_rules.py [NUMBER...]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where Perch is. It may be a repository of its own.
PERCH = Path(os.environ.get("PERCH") or HERE.parents[1] / "perch/evm").resolve()
sys.path.append(str(PERCH / "tool"))

import mistakes  # noqa: E402
from plant_proofs import MISTAKES  # noqa: E402

TEST = {"name": "testFuzzRules", "says": ["emit Broken"], "env": {"TARGET": "IMorphoBlue.json"}}

if __name__ == "__main__":
    planted = [(f"src/{file}", old, new) for _, file, old, new in MISTAKES]
    sys.exit(mistakes.main(HERE, planted, runs=600, test=TEST))
