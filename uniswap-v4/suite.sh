#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run Uniswap's own tests on the original and on this manager, and compare which of them pass.
# Usage: V4_CORE=path/to/v4-core [V4_LIB=path/to/its/lib] bash uniswap-v4/suite.sh BUILD, after check.sh left BUILD.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$(cd "${1:?name the folder that check.sh made}" && pwd)
core=$(cd "${V4_CORE:?name a copy of github.com/Uniswap/v4-core}" && pwd)
lib=$(cd "${V4_LIB:-$core/lib}" && pwd)
[[ -f $lib/forge-std/src/Test.sol ]] || { echo "Name a folder with forge-std, solmate and openzeppelin-contracts in V4_LIB"; exit 1; }
suite=$build/suite
mkdir "$suite" "$suite/lib" "$suite/perch"
cp -R "$core"/{src,test,foundry.toml,remappings.txt} "$suite"
for l in forge-std solmate openzeppelin-contracts; do cp -R "$lib/$l" "$suite/lib/$l"; done
cp "$build/forge/manager.hex" "$suite/perch"
# The only changes: what is deployed, and options for a newer Foundry.
python3 "$here/suite.py" "$suite"
cd "$suite"
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
forge build >build.log 2>&1 || { tail -40 build.log; exit 1; }
forge test >original.log 2>&1 & first=$!
RUNTIME=perch/manager.hex forge test >ours.log 2>&1 & second=$!
wait $first || true
wait $second || true
for n in original ours; do
  # A line gives the result, the test's name with its arguments, and then the gas, which may differ.
  # At the end, Foundry lists the failures again.
  sed '/^Failing tests:/,$d' "$n.log" | grep -E '^(\[(PASS|FAIL)|Ran [0-9]+ tests? for)' |
    sed -E 's/^\[(PASS|FAIL).*\] (test[A-Za-z0-9_]*\([^)]*\)).*/\1 \2/; s/^Ran [0-9]+ tests? for /in /' |
    awk '/^in /{f=$2; next} {print f, $0}' | sort >"$n.txt"
  echo "$n: $(grep -c ' PASS ' "$n.txt") pass, $(grep -c ' FAIL ' "$n.txt") fail"
done
[[ $(grep -c ' PASS ' original.txt) -gt 500 ]] || { echo "Too few tests ran"; exit 1; }
diff original.txt ours.txt && echo "The same tests pass."
