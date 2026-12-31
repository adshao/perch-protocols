#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Compile Aave v3's pool, and compare it with the original on random calls.
# Usage: AAVE=path/to/aave-v3-core bash aave-v3/check.sh [forge test options]
set -euo pipefail
cd "$(dirname "$0")"
original=$(cd "${AAVE:?name a copy of github.com/aave/aave-v3-core}" && pwd)
[[ -n ${SKIP_BUILD:-} ]] || python3 "${PERCH:-../../perch/evm}/tool/perch.py" build .
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/aave.XXXXXXXX")
echo "Results in $out"
mkdir "$out/code"
cp -R test "$out/"
cp out/ILendingPool*.json "$out/code/"
cat >"$out/foundry.toml" <<IN
[profile.default]
src = "test"
test = "test"
solc = "0.8.10"
evm_version = "cancun"
optimizer = true
optimizer_runs = ${OPTIMIZER_RUNS:-1000}
bytecode_hash = "none"
remappings = ["aave-v3-core/=$original/contracts/"]
allow_paths = ["$original"]
fs_permissions = [{ access = "read", path = "./" }]
gas_limit = 9000000000000
memory_limit = 2000000000
[profile.default.fuzz]
runs = ${RUNS:-200}
IN
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
status=0
(cd "$out" && forge test --offline -vvvv "$@" >test.log 2>&1) || status=1
grep -Eo '^\[(PASS|FAIL).*|emit (Broken|Known|Checked|Found|Rate|Refusals|Gas|Different|Which).*|^Error.*' "$out/test.log" | awk '!s[$0]++' | cut -c1-900 || tail -30 "$out/test.log"
exit $status
