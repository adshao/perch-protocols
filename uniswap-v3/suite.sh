#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Run Uniswap's own tests of v3 on the original and on what `check.sh` compiled.
# Usage: V3_SOURCE=path/to/v3-core NODE_MODULES=path/to/node_modules bash uniswap-v3/suite.sh
# V3_SOURCE is a clone of github.com/Uniswap/v3-core, and NODE_MODULES has what its package.json asks for. Nothing is
# written in either. Tests of gas and size are left out, and so are those of the original's libraries.
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
source=$(cd "${V3_SOURCE:?name a clone of github.com/Uniswap/v3-core}" && pwd)
modules=$(cd "${NODE_MODULES:?name a node_modules folder with hardhat, ethereum-waffle and mocha-chai-jest-snapshot}" && pwd)
solc=${SOLC_0_7_6:-$HOME/.svm/0.7.6/solc-0.7.6}
mkdir -p ../build
work=$(mktemp -d "$PWD/../build/v3-suite.XXXXXXXX")
work=$(cd "$work" && pwd)
echo "Results in $work"
for version in original rattle; do
  mkdir -p "$work/$version"
  git -C "$source" archive HEAD contracts test tsconfig.json | tar -x -C "$work/$version"
  cp suite/hardhat.config.ts "$work/$version/"
  ln -s "$modules" "$work/$version/node_modules"
done
python3 suite/prepare.py "$solc" "$work"
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
run() {
  local version=$1 name=$2 port=$3 chain
  anvil --port "$port" --hardfork cancun --gas-limit 300000000 --silent &
  chain=$!
  for _ in $(seq 50); do
    if curl -s -o /dev/null "http://127.0.0.1:$port"; then break; fi
    sleep 0.1
  done
  (cd "$work/$version" && PORT=$port CI=true TS_NODE_TRANSPILE_ONLY=1 HARDHAT_DISABLE_TELEMETRY_PROMPT=true \
    node node_modules/hardhat/internal/cli/cli.js test --no-compile "test/$name.spec.ts" \
    >"$work/$version-$name.json" 2>"$work/$version-$name.log") || true
  kill "$chain"
}
port=$((20000 + RANDOM % 20000))
for name in UniswapV3Factory UniswapV3Pool UniswapV3Pool.swaps UniswapV3Pool.arbitrage UniswapV3Router; do
  for version in original rattle; do
    port=$((port + 1))
    run "$version" "$name" "$port" &
  done
done
wait
python3 -I "$here/suite/compare.py" "$work"
