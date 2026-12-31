#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run Morpho's own Foundry tests on the original and on the Rattle version, and compare which pass.
# Usage: MORPHO=path/to/morpho-blue FORGE_STD=path/to/forge-std bash morpho/suite.sh, after `perch build morpho`
set -euo pipefail
cd "$(dirname "$0")"
original=$(cd "${MORPHO:?name a copy of github.com/morpho-org/morpho-blue}" && pwd)
forge_std=$(cd "${FORGE_STD:-$original/lib/forge-std}" && pwd)
[[ -f $forge_std/src/Test.sol ]] || { echo "Name a copy of github.com/foundry-rs/forge-std in FORGE_STD"; exit 1; }
mkdir -p ../build
out=$(mktemp -d "$PWD/../build/morpho.XXXXXXXX")
echo "Results in $out"
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
prepare() {
  mkdir -p "$out/$1/lib" "$out/$1/test"
  cp -R "$original/src" "$out/$1/src"
  cp -R "$original/test/forge" "$out/$1/test/forge"
  ln -s "$forge_std" "$out/$1/lib/forge-std"
  # The compiler here makes code for Cancun.
  sed -e 's/evm_version = "paris"/evm_version = "cancun"/' -e '/^\[profile.default\]/a\
fs_permissions = [{ access = "read", path = "./" }]\
allow_paths = ["'"$forge_std"'"]' "$original/foundry.toml" >"$out/$1/foundry.toml"
}
prepare original
prepare rattle
cp out/IMorphoBlue.json "$out/rattle/"
# The only change to the tests: which contract they are about.
sed -i.bak 's/address(new Morpho(OWNER))/deployCode("IMorphoBlue.json", abi.encode(OWNER))/' "$out/rattle/test/forge/BaseTest.sol"
cmp -s "$out/rattle/test/forge/BaseTest.sol"{,.bak} && { echo "BaseTest.sol has changed"; exit 1; }
rm "$out/rattle/test/forge/BaseTest.sol.bak"
jobs=()
for v in original rattle; do
  (cd "$out/$v" && FOUNDRY_PROFILE=test forge test --offline >"$out/$v.log" 2>&1) & jobs+=($!)
done
for job in "${jobs[@]}"; do wait "$job" || true; done
for v in original rattle; do
  grep -E '^\[(PASS|FAIL)' "$out/$v.log" | sed -E 's/^\[(PASS|FAIL).*\] ([A-Za-z_0-9]+\(.*\)) \((gas|runs):.*/\1 \2/' | sort >"$out/$v.list" || true
  echo "$v: $(grep -c ^PASS "$out/$v.list" || true) pass, $(grep -c ^FAIL "$out/$v.list" || true) fail"
done
diff "$out/original.list" "$out/rattle.list" && echo "Both pass the same tests"
