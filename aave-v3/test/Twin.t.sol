// SPDX-License-Identifier: MIT
pragma solidity ^0.8.10;

import "./Acting.sol";

/// Puts the original's code and ours into the same pool, one after the other, and compares what it does with the same
/// calls: every answer, every log and everything that is kept.
contract TwinTest is Acting {
    bytes32 constant NO_MEMORY = keccak256(abi.encodeWithSignature("Panic(uint256)", 0x41));

    struct Kept {
        address where;
        bytes32 slot;
        bytes32 word;
    }

    event Which(uint256 kind, bytes call);
    event Different(bytes original, bytes ours);
    event Rate(string what, uint256 worked, uint256 tried);
    event Refusals(uint256[] which);
    event Gas(string what, uint256 original, uint256 ours);

    function hash(Log[] memory logs) internal pure returns (bytes32 out) {
        for (uint256 i; i < logs.length; ++i) out = keccak256(abi.encode(out, logs[i].emitter, logs[i].topics, logs[i].data));
    }

    function perform(Step memory s) internal override {
        vm.recordLogs();
        vm.prank(s.from);
        (s.ok, s.out) = s.to.call{gas: 30000000}(s.call);
        if (!s.ok) s.out = plain(s.out);
        s.logs = hash(vm.getRecordedLogs());
        (bool ok, bytes memory out) = pool.staticcall(abi.encodeWithSelector(IPool.getUserAccountData.selector, users[next(4)]));
        s.account = keccak256(abi.encode(ok, out));
    }

    /// The contracts whose storage has to be the same.
    function kept() internal view returns (address[] memory out) {
        out = new address[](5 + 4 * COINS);
        (out[0], out[1], out[2], out[3], out[4]) = (pool, address(receiver), fifth[0], fifth[1], fifth[2]);
        for (uint256 i; i < COINS; ++i) {
            DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
            out[5 + 4 * i] = address(coins[i]);
            out[6 + 4 * i] = r.aTokenAddress;
            out[7 + 4 * i] = r.stableDebtTokenAddress;
            out[8 + 4 * i] = r.variableDebtTokenAddress;
        }
    }

    function written() internal returns (Kept[] memory out) {
        address[] memory all = kept();
        bytes32[][] memory slots = new bytes32[][](all.length);
        uint256 count;
        for (uint256 i; i < all.length; ++i) {
            (, slots[i]) = vm.accesses(all[i]);
            count += slots[i].length;
        }
        out = new Kept[](count);
        for (uint256 i; i < all.length; ++i) {
            for (uint256 j; j < slots[i].length; ++j) {
                out[--count] = Kept(all[i], slots[i][j], vm.load(all[i], slots[i][j]));
            }
        }
    }

    function check(Kept[] memory list) internal view {
        for (uint256 i; i < list.length; ++i) {
            require(vm.load(list[i].where, list[i].slot) == list[i].word, "different storage");
        }
    }

    /// The same history with the original's code and with ours.
    function both(uint256 s, uint256 count) internal returns (Step[] memory a) {
        vm.revertToState(mark);
        mark = vm.snapshotState();
        uint256 begin = mark;
        a = history(s, count);
        Kept[] memory p = written();
        uint256 end = vm.snapshotState();
        vm.revertToState(begin);
        use(ours);
        Step[] memory b = history(s, count);
        for (uint256 i; i < count; ++i) {
            if (keccak256(abi.encode(a[i])) == keccak256(abi.encode(b[i]))) continue;
            if (!a[i].ok && !b[i].ok && b[i].out.length == 0 && keccak256(a[i].out) == NO_MEMORY) {
                // The original can't copy a list that says it is longer than any memory. Ours refuses it before.
                b[i].out = a[i].out;
                if (keccak256(abi.encode(a[i])) == keccak256(abi.encode(b[i]))) continue;
            }
            emit Which(a[i].kind, a[i].call);
            emit Different(a[i].out, b[i].out);
            require(keccak256(a[i].call) == keccak256(b[i].call), "different before");
            require(a[i].ok == b[i].ok && keccak256(a[i].out) == keccak256(b[i].out), "different answers");
            require(a[i].logs == b[i].logs, "different logs");
            require(false, "different accounts");
        }
        Kept[] memory q = written();
        check(p);
        vm.revertToState(end);
        check(q);
    }

    function testFuzzSameHistory(uint256 s) public {
        both(s, 60);
    }

    /// The number that the original refuses with, or 0.
    function number(bytes memory out) internal pure returns (uint256 n) {
        if (out.length != 100 || uint8(out[67]) > 2) return 0;
        for (uint256 i = 68; i < 68 + uint256(uint8(out[67])); ++i) n = 10 * n + uint8(out[i]) - 48;
    }

    /// Most kinds of calls have to work often, or the test above tests little.
    function testRate() public {
        uint256[] memory worked = new uint256[](KINDS);
        uint256[] memory tried = new uint256[](KINDS);
        uint256[] memory refusals = new uint256[](100);
        for (uint256 s = 1; s <= 40; ++s) {
            Step[] memory steps = both(s, 60);
            for (uint256 i; i < steps.length; ++i) {
                ++tried[steps[i].kind];
                if (steps[i].ok) ++worked[steps[i].kind];
                else ++refusals[number(steps[i].out)];
            }
        }
        string[KINDS] memory names = [
            "supply", "supplyWithPermit", "withdraw", "borrow", "repay", "repayWithATokens", "repayWithPermit",
            "swapBorrowRateMode", "rebalanceStableBorrowRate", "liquidationCall", "flashLoan", "flashLoanSimple",
            "setUserEMode", "setUserUseReserveAsCollateral", "transfer", "mintUnbacked", "backUnbacked",
            "mintToTreasury", "getUserAccountData", "deposit", "rescueTokens", "dropReserve", "initReserve",
            "setStrategy", "configureEModeCategory", "setConfiguration", "updateBridgeProtocolFee",
            "updateFlashloanPremiums", "resetIsolationModeTotalDebt", "getReserveData", "getEModeCategoryData",
            "getDebt", "getIncome", "others"
        ];
        for (uint256 i; i < KINDS; ++i) emit Rate(names[i], worked[i], tried[i]);
        emit Refusals(refusals);
        for (uint256 i; i < KINDS; ++i) require(worked[i] > 0, names[i]);
    }

    function cost(address from, bytes memory data) internal returns (uint256 used) {
        vm.prank(from);
        address to = pool;
        used = gasleft();
        (bool ok,) = to.call(data);
        used -= gasleft();
        require(ok, "refused a usual call");
    }

    /// The gas of usual calls, a day after everybody lent and borrowed.
    function costs() internal returns (uint256[7] memory out) {
        // The first and the last user begin in the usual way.
        uint256 s;
        do styles = uint256(keccak256(abi.encode(++s, "styles"))); while (styles & 3 != 0 || styles >> 24 & 3 != 0);
        history(s, OPENING);
        vm.warp(block.timestamp + 1 days);
        (address a, address b, address user0) = (address(coins[0]), address(coins[1]), users[0]);
        admin(abi.encodeWithSelector(IPool.setConfiguration.selector, b, DataTypes.ReserveConfigurationMap(terms[1])));
        receiver.set(pool, true, "");
        out[0] = cost(user0, abi.encodeWithSelector(IPool.supply.selector, a, 1e18, user0, 0));
        out[1] = cost(user0, abi.encodeWithSelector(IPool.borrow.selector, b, 1e6, 2, 0, user0));
        out[2] = cost(user0, abi.encodeWithSelector(IPool.repay.selector, b, 5e5, 2, user0));
        out[3] = cost(user0, abi.encodeWithSelector(IPool.withdraw.selector, a, 1e17, user0));
        out[4] = cost(user0, abi.encodeWithSelector(IPool.flashLoanSimple.selector, address(receiver), a, 1e17, "", 0));
        out[5] = cost(user0, abi.encodeWithSelector(IPool.getUserAccountData.selector, user0));
        prices.set(a, price(0) / 50);
        prices.set(address(coins[3]), price(3) / 50);
        out[6] = cost(user0, abi.encodeWithSelector(IPool.liquidationCall.selector, a, b, users[3], 1e6, false));
    }

    function testGas() public {
        uint256[7] memory first;
        uint256[7] memory second;
        // What runs first pays more, since going back in time keeps some slots warm. So only the last round counts.
        for (uint256 i; i < 2; ++i) {
            first = costs();
            vm.revertToState(mark);
            mark = vm.snapshotState();
            use(ours);
            second = costs();
            vm.revertToState(mark);
            mark = vm.snapshotState();
        }
        string[7] memory names =
            ["supply", "borrow", "repay", "withdraw", "flashLoanSimple", "getUserAccountData", "liquidationCall"];
        for (uint256 i; i < 7; ++i) emit Gas(names[i], first[i], second[i]);
    }

    function testPartsAlone() public {
        for (uint256 i; i < 4; ++i) {
            (bool ok, bytes memory out) = parts[i].call(abi.encodePacked(abi.encode(provider), IPool.supply.selector, new bytes(128)));
            require(!ok && out.length == 0, "a part runs alone");
        }
    }
}
