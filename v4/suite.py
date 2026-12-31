# SPDX-License-Identifier: Apache-2.0
"""Let a copy of v4-core's tests deploy the contract whose creation code is in the file that RUNTIME names."""

import sys
from pathlib import Path


def change(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, f"{path} has {text.count(old)} of: {old}"
    path.write_text(text.replace(old, new))


root = Path(sys.argv[1])
change(
    root / "test/utils/Deployers.sol",
    "        manager = new PoolManager(address(this));\n    }\n",
    """        manager = newManager();
    }

    function newManager() internal returns (IPoolManager made) {
        string memory file = vm.envOr("RUNTIME", string(""));
        if (bytes(file).length == 0) return new PoolManager(address(this));
        bytes memory code = abi.encodePacked(vm.parseBytes(vm.readFile(file)), abi.encode(address(this)));
        assembly {
            made := create(0, add(code, 32), mload(code))
        }
        require(address(made) != address(0), "not created");
    }
""",
)
change(root / "test/NoDelegateCall.t.sol", "= new PoolManager(address(this));", "= newManager();")
change(
    root / "foundry.toml",
    '{access = "read", path = "./test/bin"}]',
    '{access = "read", path = "./test/bin"}, {access = "read", path = "./perch"}]\nallow_internal_expect_revert = true',
)
