#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Compile Morpho Blue, and compare it with the original on random calls. Runs for about a minute.
# Usage: MORPHO=path/to/morpho-blue bash morpho/check.sh [forge test options]
set -euo pipefail
cd "$(dirname "$0")"
original=$(cd "${MORPHO:?name a copy of github.com/morpho-org/morpho-blue}" && pwd)
[[ -n ${SKIP_BUILD:-} ]] || python3 "${PERCH:-../../perch/evm}/tool/perch.py" build .
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/morpho.XXXXXXXX")
echo "Results in $out"
cp -R test out/IMorphoBlue.json "$out/"
cat >"$out/foundry.toml" <<IN
[profile.default]
src = "test"
test = "test"
solc = "0.8.19"
evm_version = "cancun"
via_ir = true
optimizer = true
optimizer_runs = 999999
bytecode_hash = "none"
remappings = ["morpho-blue/=$original/src/"]
allow_paths = ["$original"]
fs_permissions = [{ access = "read", path = "./" }]
gas_limit = 9000000000000
[profile.default.fuzz]
runs = ${RUNS:-3000}
IN
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
status=0
(cd "$out" && forge test --offline -vvvv "$@" >test.log 2>&1) || status=1
grep -Eo '^\[(PASS|FAIL).*|emit (Rate|Different|Which|Used|Broken).*|^Error.*' "$out/test.log" | awk '!s[$0]++' | cut -c1-600 || tail -30 "$out/test.log"
exit $status
