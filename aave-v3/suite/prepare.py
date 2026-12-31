# SPDX-License-Identifier: MIT
"""Get two copies of Aave's repository ready for its tests: `settings FOLDER` before Hardhat compiles one, and
`replace FOLDER OUT SOLC` afterwards, to put the pool that `check.sh` left in OUT in place of the original."""

import json
import subprocess
import sys
from pathlib import Path

PARTS = ("Supplying", "Borrowing", "Flashing", "Liquidating")


def change(path, *pairs):
    text = path.read_text()
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit(f"{path} doesn't have this once: {old}")
        text = text.replace(old, new)
    path.write_text(text)


def settings(folder):
    change(
        folder / "hardhat.config.ts",
        ("import '@nomicfoundation/hardhat-toolbox';", "import './local';\nimport '@nomicfoundation/hardhat-toolbox';"),
        # The replaced pool makes its parts itself, which takes more than a block had.
        ("DEFAULT_BLOCK_GAS_LIMIT = 12450000", "DEFAULT_BLOCK_GAS_LIMIT = 30000000"),
        ("    enabled: true,\n  },\n  contractSizer", "    enabled: false,\n  },\n  contractSizer"),
        ("bail: true,", "bail: false, reporter: './reporter.js',"),
    )
    # One of the files uses this without importing it, since all of them used to run together.
    setup = folder / "test-suites/__setup.spec.ts"
    setup.write_text("import './helpers/utils/wadraymath';\n" + setup.read_text())


def replace(folder, out, solc):
    """Aave's scripts know the names of the original's libraries, and not those of the parts. So this pool's
    constructor makes the parts and the pool, and leaves the code of that pool."""
    pool = json.loads((out / "ILendingPool.json").read_text())["bytecode"]
    code, places = pool["object"][2:], pool["linkReferences"]["src/contract.rt"]
    lines = []
    for part in PARTS:
        text = json.loads((out / f"ILendingPool{part}.json").read_text())["bytecode"]["object"][2:]
        lines.append(f'        made = make(hex"{text}");')
        for place in places[part]:
            start = 2 * place["start"]
            code = code[:start] + "0" * 40 + code[start + 40 :]
            lines.append(f"        assembly {{ let at := add(main, {32 + place['start'] - 12})")
            lines.append("            mstore(at, or(mload(at), made)) }")
    body = "\n".join(lines)
    source = f"""// SPDX-License-Identifier: MIT
pragma solidity 0.8.10;
contract Packed {{
    constructor(address provider) {{
        bytes memory main = hex"{code}";
        address made;
{body}
        made = make(abi.encodePacked(main, abi.encode(provider)));
        assembly {{
            let size := extcodesize(made)
            extcodecopy(made, 0, 0, size)
            return(0, size)
        }}
    }}
    function make(bytes memory code) private returns (address made) {{
        assembly {{ made := create(0, add(code, 32), mload(code)) }}
        require(made != address(0), "not created");
    }}
}}
"""
    path = folder / "Packed.sol"
    path.write_text(source)
    p = subprocess.run([solc, "--optimize", "--bin", path], capture_output=True, text=True, check=True)
    made = "0x" + p.stdout.split("Binary:")[1].strip()
    for place in ("artifacts", "temp-artifacts"):
        file = folder / place / "contracts/protocol/pool/Pool.sol/Pool.json"
        artifact = json.loads(file.read_text())
        artifact.update(bytecode=made, deployedBytecode="0x", linkReferences={}, deployedLinkReferences={})
        file.write_text(json.dumps(artifact))


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    if sys.argv[1] == "settings":
        settings(folder)
    else:
        replace(folder, Path(sys.argv[3]), sys.argv[4])
