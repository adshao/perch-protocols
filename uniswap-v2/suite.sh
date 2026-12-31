#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run Uniswap's own tests of v2 on the original and on what `check.sh` compiled.
# Usage: V2_CORE=path/to/v2-core bash uniswap-v2/suite.sh
# Two tests want an exact amount of gas, and are left out. V2_CORE needs its node_modules and its build folder. Nothing is written there.
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
original=$(cd "${V2_CORE:?name a copy of github.com/Uniswap/v2-core with node_modules and build}" && pwd)
mkdir -p ../build
work=$(mktemp -d "$PWD/../build/v2-suite.XXXXXXXX")
echo "Results in $work"
for version in original rattle; do
  mkdir -p "$work/$version"
  git -C "$original" archive HEAD test tsconfig.json | tar -x -C "$work/$version"
  cp -R "$original/build" "$work/$version/"
  ln -s "$original/node_modules" "$work/$version/node_modules"
done
python3 -I - "$here" "$work/rattle/build" <<'IN'
import json
import sys
from pathlib import Path

here, build = map(Path, sys.argv[1:])


def put(name, project, contract, **more):
    made = json.loads((here / project / f"out/{contract}.json").read_text())
    path = build / f"{name}.json"
    old = json.loads(path.read_text())
    code = made["bytecode"]["object"][2:]
    abi = made["abi"] if name == "ERC20" else old["abi"]
    path.write_text(json.dumps({"abi": abi, "evm": {"bytecode": {"object": code}}, "bytecode": code} | more))


put("UniswapV2Pair", "pair", "IUniswapV2Pair")
put("UniswapV2Factory", "factory", "IUniswapV2Factory")
put("ERC20", "pair", "IUniswapV2Pair", supply=True)
IN
run() {
  local port=$2 chain status=0
  # The size of Uniswap's test contracts and the chain's number are what the tests expect.
  anvil --port "$port" --chain-id 1 --hardfork cancun --gas-limit 30000000 --silent --gas-price 0 --base-fee 0 &
  chain=$!
  for _ in $(seq 50); do
    if curl -s -o /dev/null "http://127.0.0.1:$port"; then break; fi
    sleep 0.1
  done
  (cd "$work/$1" && PORT=$port TS_NODE_TRANSPILE_ONLY=1 node node_modules/mocha/bin/_mocha --extension ts \
    --grep ':gas' --invert --require ts-node/register --file "$here/suite/chain.js" --timeout 12000 --exit --reporter json \
    './test/**/*.spec.ts' >"$work/$1.json" 2>"$work/$1.log") || status=$?
  kill "$chain"
}
run original $((20000 + RANDOM % 20000)) &
run rattle $((40000 + RANDOM % 20000)) &
wait
python3 -I - "$work" <<'IN'
import json
import sys
from pathlib import Path

results = {}
for version in ("original", "rattle"):
    text = Path(sys.argv[1], f"{version}.json").read_text()
    found = json.loads(text[text.index("{") :])
    results[version] = {t["fullTitle"]: t["err"].get("message", "") for t in found["tests"]}
    passed = [t for t, e in results[version].items() if not e]
    print(f"{version}: {len(passed)} pass, {len(results[version]) - len(passed)} fail")
    for title, error in results[version].items():
        if error:
            print(f"  {title}: {error[:200]}")
a, b = ({t for t, e in r.items() if not e} for r in results.values())
sys.exit(a != b)
IN
