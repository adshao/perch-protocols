#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Compile Uniswap v3's pool and factory, and compare them with the original on random calls.
# Usage: V3_CORE=path/to/@uniswap/v3-core bash uniswap-v3/check.sh [forge test options]
set -euo pipefail
cd "$(dirname "$0")"
original=$(cd "${V3_CORE:?name the npm package @uniswap/v3-core, which has the artifacts folder}" && pwd)
if [[ -z ${SKIP_BUILD:-} ]]; then
  python3 "${PERCH:-../../perch/evm}/tool/perch.py" build pool
  python3 "${PERCH:-../../perch/evm}/tool/perch.py" build factory
fi
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/v3.XXXXXXXX")
echo "Results in $out"
cp -R test pool/out/IUniswapV3Pool.json factory/out/IUniswapV3Factory.json "$out/"
cp "${PROTOCOLS:-..}/uniswap-v2/test/Base.sol" "$out/test/"
python3 -I - "$original" "$out" <<'IN'
import json
import sys
from pathlib import Path

for name in ("Pool", "Factory"):
    made = json.loads(Path(sys.argv[1], f"artifacts/contracts/UniswapV3{name}.sol/UniswapV3{name}.json").read_text())
    new = {"abi": made["abi"], "bytecode": {"object": made["bytecode"]}}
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
memory_limit = 1073741824
[profile.default.fuzz]
runs = ${RUNS:-1000}
IN
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
status=0
(cd "$out" && forge test --offline -vvvv "$@" >test.log 2>&1) || status=1
grep -Eo '^\[(PASS|FAIL).*|emit (Rate|Different|Which).*|^Error.*' "$out/test.log" | awk '!s[$0]++' | cut -c1-900 || tail -30 "$out/test.log"
exit $status
