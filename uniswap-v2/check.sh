#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Compile Uniswap v2's pair and factory, and compare them with the original on random calls.
# Usage: V2_CORE=path/to/v2-core bash uniswap-v2/check.sh [forge test options]
set -euo pipefail
cd "$(dirname "$0")"
original=$(cd "${V2_CORE:?name a copy of github.com/Uniswap/v2-core with its build folder}" && pwd)
if [[ -z ${SKIP_BUILD:-} ]]; then
  python3 "${PERCH:-../../perch/evm}/tool/perch.py" build pair
  python3 "${PERCH:-../../perch/evm}/tool/perch.py" build factory
fi
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/v2.XXXXXXXX")
echo "Results in $out"
cp -R test pair/out/IUniswapV2Pair.json factory/out/IUniswapV2Factory.json "$out/"
python3 -I - "$original" "$out" <<'IN'
import json
import sys
from pathlib import Path

for name in ("Pair", "Factory"):
    made = json.loads(Path(sys.argv[1], f"build/UniswapV2{name}.json").read_text())
    new = {"abi": made["abi"], "bytecode": {"object": "0x" + made["bytecode"]}}
    Path(sys.argv[2], f"Original{name}.json").write_text(json.dumps(new))
IN
cat >"$out/foundry.toml" <<IN
[profile.default]
src = "test"
test = "test"
solc = "0.8.26"
evm_version = "cancun"
via_ir = true
optimizer = true
fs_permissions = [{ access = "read", path = "./" }]
gas_limit = 9000000000000
[profile.default.fuzz]
runs = ${RUNS:-3000}
IN
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
status=0
(cd "$out" && forge test --offline -vvvv "$@" >test.log 2>&1) || status=1
grep -Eo '^\[(PASS|FAIL).*|emit (Rate|Different|Which).*|^Error.*' "$out/test.log" | awk '!s[$0]++' | cut -c1-600 || tail -30 "$out/test.log"
exit $status
