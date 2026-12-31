# SPDX-License-Identifier: GPL-2.0-or-later
"""Say which of Uniswap's tests pass on each version."""

import json
import sys
from pathlib import Path

results = {}
for version in ("original", "rattle"):
    results[version] = {}
    for path in sorted(Path(sys.argv[1]).glob(f"{version}-*.json")):
        text = path.read_text()
        if '"stats"' not in text:
            sys.exit(f"{path.name} has no results: see {path.with_suffix('.log')}")
        found = json.loads(text[text.index('{\n  "stats"') :])
        # A test whose preparation fails is only in `failures`.
        for t in found["tests"] + found["failures"]:
            title = f"{path.stem.removeprefix(version + '-')}: {t['fullTitle']}"
            if any(word in title.lower() for word in ("gas", "bytecode size")):
                continue
            results[version][title] = t["err"].get("message", "")
    failed = {t: e for t, e in results[version].items() if e}
    print(f"{version}: {len(results[version]) - len(failed)} pass, {len(failed)} fail")
    for title, error in list(failed.items())[:12]:
        print(f"  {title}: {error[:300]}")
a, b = ({t for t, e in r.items() if not e} for r in results.values())
for title in sorted(a ^ b)[:20]:
    print(f"only {'the original' if title in a else 'this version'} passes {title}")
sys.exit(a != b)
