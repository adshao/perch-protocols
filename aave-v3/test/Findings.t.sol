// SPDX-License-Identifier: MIT
pragma solidity ^0.8.10;

import "./Acting.sol";

/// The shortest histories in which a rule about money doesn't hold. Each says what happens now, in the original and in
/// this version alike.
contract FindingsTest is Acting {
    event Found(string what, uint256 a, uint256 b);

    function perform(Step memory) internal override {}

    function act(address who, bytes memory call) internal returns (bytes memory out) {
        bool ok;
        vm.prank(who);
        (ok, out) = pool.call(call);
        require(ok, string(out));
    }

    function supply(uint256 u, uint256 c, uint256 much) internal {
        act(users[u], abi.encodeWithSelector(IPool.supply.selector, coins[c], much, users[u], 0));
    }

    function withdraw(uint256 u, uint256 c, uint256 much) internal {
        act(users[u], abi.encodeWithSelector(IPool.withdraw.selector, coins[c], much, users[u]));
    }

    function borrow(uint256 u, uint256 c, uint256 much) internal {
        act(users[u], abi.encodeWithSelector(IPool.borrow.selector, coins[c], much, 2, 0, users[u]));
    }

    function reserve(uint256 c) internal view returns (DataTypes.ReserveData memory) {
        return IPool(pool).getReserveData(address(coins[c]));
    }

    /// Somebody whose collateral was sold still owes something. They come into isolation mode with that debt, which was
    /// never counted against the ceiling, and take it off the count when they pay.
    function uncounted() internal {
        supply(1, 1, 1e6 * 1e6);
        supply(1, 0, 1000 ether);
        // The first user, who has nothing to hide, borrows 40,000 in isolation mode. The count has two decimals.
        supply(0, 2, 10 * 1e8);
        borrow(0, 1, 40000 * 1e6);
        require(reserve(2).isolationModeTotalDebt == 40000 * 100, "counted");
        // The third user borrows against another asset, whose price falls, and all of that is sold.
        supply(2, 0, 100 ether);
        borrow(2, 1, 79000 * 1e6);
        prices.set(address(coins[0]), price(0) / 2);
        act(users[3], abi.encodeWithSelector(IPool.liquidationCall.selector, coins[0], coins[1], users[2], type(uint256).max, false));
        prices.set(address(coins[0]), price(0));
        uint256 rest = Coin(reserve(1).variableDebtTokenAddress).balanceOf(users[2]);
        require(rest > 30000 * 1e6, "still owes");
        // Now the asset with a ceiling becomes their collateral.
        supply(2, 2, 10 * 1e8);
        require(reserve(2).isolationModeTotalDebt == 40000 * 100, "nothing added");
        act(users[2], abi.encodeWithSelector(IPool.repay.selector, coins[1], type(uint256).max, 2, users[2]));
        uint256 counted = reserve(2).isolationModeTotalDebt;
        uint256 owed = Coin(reserve(1).variableDebtTokenAddress).balanceOf(users[0]) / 1e4;
        emit Found("owed in isolation mode, and what is counted, in cents", owed, counted);
        require(owed >= 40000 * 100 && counted < 10000 * 100, "the count is right");
    }

    function marked() internal {
        supply(0, 0, 100 ether);
        supply(0, 1, 1000 * 1e6);
        supply(1, 1, 1e6 * 1e6);
        borrow(0, 1, 5000 * 1e6);
        act(users[0], abi.encodeWithSelector(IPool.repayWithATokens.selector, coins[1], type(uint256).max, 2));
        require(Coin(reserve(1).aTokenAddress).balanceOf(users[0]) == 0, "has some left");
        uint256 uses = IPool(pool).getUserConfiguration(users[0]).data;
        emit Found("marked as collateral, without any", uses >> 3 & 1, 0);
        require(uses >> 3 & 1 == 1, "not marked");
    }

    /// A year's interest was shared by the old terms, and then the treasury gets its part of it by the new ones.
    function backdated() internal {
        setTerms(1, put(terms[1], 64, 16, 0));
        supply(0, 0, 10000 ether);
        supply(1, 1, 1e6 * 1e6);
        borrow(0, 1, 9e5 * 1e6);
        vm.warp(block.timestamp + 365 days);
        setTerms(1, put(terms[1], 64, 16, 5000));
        supply(1, 1, 1e6);
        DataTypes.ReserveData memory r = reserve(1);
        uint256 owned = coins[1].balanceOf(r.aTokenAddress) + Coin(r.variableDebtTokenAddress).totalSupply();
        uint256 owed = Coin(r.aTokenAddress).totalSupply() + r.accruedToTreasury * r.liquidityIndex / 1e27;
        emit Found("what the pool has, and what it owes", owned, owed);
        require(owed > owned, "it has enough");
    }

    /// In a reserve that is nearly empty, the index can be driven up with flash loans. Then rounding to the nearest is
    /// worth a lot, and who comes later pays for it.
    function empty() internal {
        address a = reserve(1).aTokenAddress;
        uint256 begin = coins[1].balanceOf(users[2]) + coins[1].balanceOf(address(receiver));
        uint256 one = 1e6;
        // All but one of the smallest units leave again, and what is lent is what they gave to the token itself.
        supply(2, 1, 1e6 * one);
        vm.prank(users[2]);
        coins[1].transfer(a, 1e6 * one);
        withdraw(2, 1, 1e6 * one - 1);
        receiver.set(pool, true, "");
        for (uint256 i; i < 80; ++i) {
            act(users[3], abi.encodeWithSelector(IPool.flashLoanSimple.selector, address(receiver), coins[1], coins[1].balanceOf(a), "", 0));
        }
        uint256 unit = IPool(pool).getReserveNormalizedIncome(address(coins[1])) / 1e27;
        emit Found("the smallest share is worth", unit, IScaledTotal(a).scaledTotalSupply());
        // Somebody else comes.
        uint256 theirs = 20 * unit;
        supply(1, 1, theirs);
        for (uint256 i; i < 200 && coins[1].balanceOf(a) > 3 * unit; ++i) {
            supply(2, 1, unit);
            withdraw(2, 1, unit * 3 / 2 - 1);
        }
        uint256 end = coins[1].balanceOf(users[2]) + coins[1].balanceOf(address(receiver));
        emit Found("before and after, of who does this", begin, end);
        emit Found("what the other one put in, and what is there for it", theirs, coins[1].balanceOf(a));
        require(end > begin + theirs / 2 && coins[1].balanceOf(a) < theirs / 2, "the other one keeps it");
    }

    /// A sale where the collateral and the debt are the same asset. The rates are worked out after the collateral has gone, but
    /// before the payment is there. So lenders earn as if the asset were scarcer than it is, and more than borrowers pay.
    function overpaid() internal {
        supply(1, 0, 200 ether);
        supply(2, 0, 100 ether);
        supply(2, 1, 400000 * 1e6);
        borrow(2, 0, 170 ether);
        prices.set(address(coins[1]), price(1) / 4);
        act(users[3], abi.encodeWithSelector(IPool.liquidationCall.selector, coins[0], coins[0], users[2], 85 ether, false));
        (uint256 owned, uint256 owed) = sums(0);
        require(owed <= owned + 10, "owes too much at once");
        vm.warp(block.timestamp + 365 days);
        (owned, owed) = sums(0);
        emit Found("a year after a sale in one asset: what the pool has, and what it owes", owned, owed);
        require(owed > owned + 1 ether, "it has enough");
    }

    /// What the pool has of an asset or is owed, and what it owes of it.
    function sums(uint256 c) internal view returns (uint256 owned, uint256 owed) {
        owned = coins[c].balanceOf(reserve(c).aTokenAddress) + Coin(reserve(c).variableDebtTokenAddress).totalSupply();
        owed = Coin(reserve(c).aTokenAddress).totalSupply();
    }

    /// The total of debts at stable rates grows by their average, so by less than the debts themselves. When somebody with a high
    /// rate pays, too much is taken off, and the total becomes nothing while somebody else still owes.
    function forgotten() internal {
        supply(1, 0, 100 ether);
        for (uint256 u; u < 4; ++u) if (u != 1) supply(u, 1, 500000 * 1e6);
        act(users[0], abi.encodeWithSelector(IPool.borrow.selector, coins[0], 2 ether, 1, 0, users[0]));
        borrow(2, 0, 90 ether);
        act(users[3], abi.encodeWithSelector(IPool.borrow.selector, coins[0], 1 ether, 1, 0, users[3]));
        vm.warp(block.timestamp + 365 days);
        act(users[3], abi.encodeWithSelector(IPool.repay.selector, coins[0], type(uint256).max, 1, users[3]));
        Coin debts = Coin(reserve(0).stableDebtTokenAddress);
        emit Found("owed at a stable rate, and the total of that", debts.balanceOf(users[0]), debts.totalSupply());
        require(debts.balanceOf(users[0]) > 2 ether && debts.totalSupply() == 0, "the total is right");
    }

    function testForgotten() public { forgotten(); }
    function testForgottenOurs() public { use(ours); forgotten(); }
    function testOverpaid() public { overpaid(); }
    function testOverpaidOurs() public { use(ours); overpaid(); }
    function testUncounted() public { uncounted(); }
    function testUncountedOurs() public { use(ours); uncounted(); }
    function testMarked() public { marked(); }
    function testMarkedOurs() public { use(ours); marked(); }
    function testBackdated() public { backdated(); }
    function testBackdatedOurs() public { use(ours); backdated(); }
    function testEmpty() public { empty(); }
    function testEmptyOurs() public { use(ours); empty(); }
}

interface IScaledTotal {
    function scaledTotalSupply() external view returns (uint256);
}
