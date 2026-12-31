# SPDX-License-Identifier: MIT
"""Say which of Aave's tests pass on each version."""

import json
import sys
from pathlib import Path

work, results = Path(sys.argv[1]), {}
for version in ("original", "rattle"):
    results[version] = {}
    for spec in sorted((work / version / "test-suites").glob("[!_]*.spec.ts")):
        name = spec.name.removesuffix(".spec.ts")
        path = work / f"{version}-{name}.json"
        if not path.is_file():
            sys.exit(f"{path.name} is missing: see {path.with_suffix('.log')}")
        found = json.loads(path.read_text())
        if len(found["tests"]) < found["planned"]:
            print(f"{path.name}: only {len(found['tests'])} of {found['planned']} tests have a result")
        seen = {}  # Two tests can have one title.
        for t in found["tests"]:
            title = f"{name}: {t['title']}"
            seen[title] = seen.get(title, 0) + 1
            results[version][f"{title} ({seen[title]})"] = t["error"]
    failed = {t: e for t, e in results[version].items() if e}
    print(f"{version}: {len(results[version]) - len(failed)} pass, {len(failed)} fail")
    for title, error in list(failed.items())[:20]:
        print(f"  {title}: {error[:300]}")
a, b = ({t for t, e in r.items() if not e} for r in results.values())
for title in sorted(a ^ b)[:20]:
    print(f"only {'the original' if title in a else 'this version'} passes {title}")
sys.exit(a != b)
