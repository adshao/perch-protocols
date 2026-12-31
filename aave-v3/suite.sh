#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run Aave's own tests of v3 on the original and on what `check.sh` compiled.
# Usage: AAVE=path/to/aave-v3-core NODE_MODULES=path/to/node_modules bash aave-v3/suite.sh
# NODE_MODULES has what Aave's package-lock.json asks for. `npm ci --ignore-scripts --engine-strict=false` in a copy
# of the repository is enough. NODE is a Node of version 14, 16 or 18. Nothing is written in either folder.
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
source=$(cd "${AAVE:?name a clone of github.com/aave/aave-v3-core}" && pwd)
modules=$(cd "${NODE_MODULES:?name a node_modules folder with what its package-lock.json asks for}" && pwd)
export node=${NODE:-node} SOLC=${SOLC_0_8_10:-$HOME/.svm/0.8.10/solc-0.8.10}
export HARDHAT_DISABLE_TELEMETRY_PROMPT=true TS_NODE_TRANSPILE_ONLY=1 MARKET_NAME=Test ENABLE_REWARDS=false
hardhat=node_modules/hardhat/internal/cli/cli.js
mkdir -p ../build
work=$(mktemp -d "$PWD/../build/aave-suite.XXXXXXXX")
work=$(cd "$work" && pwd)
export work hardhat
echo "Results in $work"
mkdir "$work/original"
git -C "$source" archive HEAD | tar -x -C "$work/original"
cp suite/local.ts suite/reporter.js "$work/original/"
ln -s "$modules" "$work/original/node_modules"
python3 suite/prepare.py settings "$work/original"
(
  cd "$work/original"
  SKIP_LOAD=true "$node" "$hardhat" compile >"$work/compile.log" 2>&1
  mkdir -p temp-artifacts/periphery temp-artifacts/deploy
  cp -R artifacts/* temp-artifacts/
  cp -R node_modules/@aave/periphery-v3/artifacts/contracts/* temp-artifacts/periphery/
  cp -R node_modules/@aave/deploy-v3/artifacts/contracts/* temp-artifacts/deploy/
)
cp -R "$work/original" "$work/rattle"
python3 suite/prepare.py replace "$work/rattle" out "$SOLC"
run() {
  local version=$1 name=$2 chain
  export PORT=$3 REPORT="$work/$version-$name.json"
  anvil --port "$PORT" --hardfork cancun --gas-limit 1000000000 --auto-impersonate --code-size-limit 1000000 \
    --silent >/dev/null 2>&1 &
  chain=$!
  for _ in $(seq 50); do
    if curl -s -o /dev/null "http://127.0.0.1:$PORT"; then break; fi
    sleep 0.1
  done
  (cd "$work/$version" && "$node" "$hardhat" test --no-compile test-suites/__setup.spec.ts "test-suites/$name.spec.ts" \
    >"$work/$version-$name.log" 2>&1) || true
  kill "$chain"
}
export -f run
port=$((20000 + RANDOM % 20000))
for file in "$work"/original/test-suites/[!_]*.spec.ts; do
  for version in original rattle; do
    port=$((port + 1))
    echo "$version $(basename "$file" .spec.ts) $port"
  done
done | xargs -P "${JOBS:-7}" -L 1 bash -c 'run "$@"' run
python3 -I "$here/suite/compare.py" "$work"
