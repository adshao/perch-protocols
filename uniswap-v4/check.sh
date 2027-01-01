#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Compile v4, and compare it with the original in Foundry: the math, and the whole manager.
# Usage: V4_CORE=path/to/v4-core bash uniswap-v4/check.sh [forge test options]
set -euo pipefail
cd "$(dirname "$0")"
perch=$(cd "${PERCH:-../../perch/evm}" && pwd)
core=$(cd "${V4_CORE:?name a copy of github.com/Uniswap/v4-core}" && pwd)
solmate=$(cd "${SOLMATE:-$core/lib/solmate}" && pwd)
[[ -f $solmate/src/auth/Owned.sol ]] || { echo "Name a copy of github.com/transmissions11/solmate in SOLMATE"; exit 1; }
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/v4.XXXXXXXX")
echo "Results in $out"
bash "$perch/compiler/mir.sh" "$out/mir" evm "v4=$PWD"
mkdir "$out/forge"
cp -R test "$out/forge/test"
cat >"$out/forge/foundry.toml" <<IN
[profile.default]
src = "test"
test = "test"
solc = "0.8.26"
evm_version = "cancun"
via_ir = true
optimizer = true
optimizer_runs = 44444444
bytecode_hash = "none"
remappings = ["v4-core/=$core/src/", "solmate/=$solmate/"]
allow_paths = ["$core", "$solmate"]
fs_permissions = [{ access = "read", path = "./" }]
gas_limit = 9000000000
[profile.default.fuzz]
runs = 20000
IN
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
build() {
  local name=$1 entry=$2
  shift 2
  python3 "$perch/compiler/build.py" "$entry" "$out"/mir/{core,evm,v4}.rtm "$@" --output "$out/$name.bin" >"$out/$name.size"
  printf 0x%s "$(cat "$out/$name.bin")" >"$out/forge/$name.hex"
}
jobs=()
build plain v4::probe::main --plain & jobs+=($!)
build better v4::probe::main & jobs+=($!)
build manager v4::manager::main --creates v4::manager::create & jobs+=($!)
for job in "${jobs[@]}"; do wait "$job"; done
(cd "$out/forge" && forge build >"$out/build.log" 2>&1) || { cat "$out/build.log"; exit 1; }
try() {
  (cd "$out/forge" && RUNTIME=$1.hex forge test --match-contract "$2" "${@:3}" -vvvv >"$out/$1.log" 2>&1)
}
jobs=()
try plain Math "$@" & jobs+=($!)
try better Math "$@" & jobs+=($!)
try manager Twin "$@" & jobs+=($!)
status=0
for job in "${jobs[@]}"; do wait "$job" || status=1; done
for v in plain better manager; do
  echo "$v: $(tail -1 "$out/$v.size")"
  grep -Eo '^\[(PASS|FAIL).*|emit (Gas|Rate|Different|Which).*|^Error.*' "$out/$v.log" | awk '!s[$0]++' | cut -c1-300
done
exit $status
