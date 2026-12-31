// SPDX-License-Identifier: GPL-2.0-or-later
pragma solidity ^0.8.19;

// So that it is compiled.
import {Morpho} from "morpho-blue/Morpho.sol";
import {IMorphoBase} from "morpho-blue/interfaces/IMorpho.sol";
import {Acting, Log, SCRIPT, plain} from "./Acting.sol";

/// Whether the contract in Rattle does the same as the original.
contract TwinTest is Acting {
    event Different(uint256 step, bytes original, bytes ours);

    function make() internal override {
        original = create(vm.getCode("Morpho.sol:Morpho"));
        ours = create(vm.getCode("IMorphoBlue.json"));
    }

    function compareLogs() internal {
        Log[] memory logs = vm.getRecordedLogs();
        bytes32 a;
        bytes32 b;
        for (uint256 i; i < logs.length; ++i) {
            bytes32 h = keccak256(abi.encode(logs[i].topics, logs[i].data));
            if (logs[i].emitter == original) a = keccak256(abi.encode(a, h));
            if (logs[i].emitter == ours) b = keccak256(abi.encode(b, h));
        }
        require(a == b, "different logs");
    }

    function compareStorage() internal {
        (, bytes32[] memory a) = vm.accesses(original);
        (, bytes32[] memory b) = vm.accesses(ours);
        for (uint256 i; i < a.length; ++i) {
            require(vm.load(original, a[i]) == vm.load(ours, a[i]), "different storage");
        }
        for (uint256 i; i < b.length; ++i) {
            require(vm.load(original, b[i]) == vm.load(ours, b[i]), "different storage");
        }
    }

    function pair(address from, bytes memory call, bytes memory same) internal override returns (bool, bytes memory) {
        vm.record();
        vm.recordLogs();
        vm.prank(from);
        (bool ok, bytes memory out) = original.call(call);
        vm.prank(from);
        (bool fine, bytes memory answer) = ours.call(same);
        (out, answer) = (plain(out), plain(answer));
        bytes4 selector = bytes4(call);
        ++tries[selector];
        if (ok) ++works[selector];
        if (ok != fine || keccak256(out) != keccak256(answer)) {
            emit Which(call);
            emit Different(0, out, answer);
            require(false, "different answers");
        }
        if (SCRIPT.trace(original) != SCRIPT.trace(ours)) {
            emit Which(call);
            require(false, "different calls to others");
        }
        compareLogs();
        compareStorage();
        return (ok, out);
    }

    function testFuzzSame(uint256 s) public {
        seed = s;
        history(25);
    }

    /// How often calls succeed. Two versions that refuse everything are alike too.
    function testRate() public {
        for (uint256 i; i < 150; ++i) {
            seed = i;
            history(25);
        }
        rate("supply", IMorphoBase.supply.selector);
        rate("withdraw", IMorphoBase.withdraw.selector);
        rate("supplyCollateral", IMorphoBase.supplyCollateral.selector);
        rate("withdrawCollateral", IMorphoBase.withdrawCollateral.selector);
        rate("borrow", IMorphoBase.borrow.selector);
        rate("repay", IMorphoBase.repay.selector);
        rate("liquidate", IMorphoBase.liquidate.selector);
        rate("flashLoan", IMorphoBase.flashLoan.selector);
        rate("setAuthorization", IMorphoBase.setAuthorization.selector);
        rate("setAuthorizationWithSig", IMorphoBase.setAuthorizationWithSig.selector);
        rate("setFee", IMorphoBase.setFee.selector);
        emit Rate("calls from inside of a call", SCRIPT.inside(), SCRIPT.inside());
        for (uint256 i; i < 11; ++i) {
            require(enough[i], "too few succeed");
        }
    }

    function rate(string memory name, bytes4 selector) internal {
        emit Rate(name, tries[selector], works[selector]);
        enough.push(works[selector] >= 10);
    }
}
