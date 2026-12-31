// SPDX-License-Identifier: MIT
pragma solidity ^0.8.10;

import "./World.sol";

interface IRole {
    function grantRole(bytes32, address) external;
}

/// Random histories: what four users and a contract do with the pool, and what happens around it.
abstract contract Acting is World {
    uint256 constant KINDS = 34;
    uint256 constant OPENING = 20;

    struct Step {
        uint256 kind;
        address from;
        address to;
        bytes call;
        bool ok;
        bytes out;
        bytes32 logs;
        bytes32 account;
    }

    uint256 seed;
    address[3] fifth;
    uint256[4] terms;
    uint256 mark;
    /// How each user begins.
    uint256 styles;

    function setUp() public virtual {
        vm.warp(1_700_000_000);
        around();
        start(original);
        roles.addFlashBorrower(users[2]);
        roles.addBridge(users[1]);
        for (uint256 i; i < 3; i += 2) IRole(address(roles)).grantRole(keccak256("ISOLATED_COLLATERAL_SUPPLIER"), users[i]);
        AToken a = new AToken(IPool(pool));
        StableDebtToken s = new StableDebtToken(IPool(pool));
        VariableDebtToken v = new VariableDebtToken(IPool(pool));
        a.initialize(IPool(pool), address(0x7ea5), address(coins[4]), IAaveIncentivesController(address(0)), 0, "", "", "");
        s.initialize(IPool(pool), address(coins[4]), IAaveIncentivesController(address(0)), 0, "", "", "");
        v.initialize(IPool(pool), address(coins[4]), IAaveIncentivesController(address(0)), 0, "", "", "");
        fifth = [address(a), address(s), address(v)];
        for (uint256 i; i < COINS; ++i) equip(i);
        for (uint256 i; i < 4; ++i) terms[i] = usual(i);
        for (uint256 i; i < 4; ++i) admin(abi.encodeWithSelector(IPool.setConfiguration.selector, address(coins[i]), DataTypes.ReserveConfigurationMap(terms[i])));
        admin(abi.encodeWithSelector(IPool.configureEModeCategory.selector, 1, DataTypes.EModeCategory(9000, 9300, 10100, address(0), "alike")));
        admin(abi.encodeWithSelector(IPool.configureEModeCategory.selector, 2, DataTypes.EModeCategory(9500, 9700, 10050, address(coins[0]), "all of them with the first one's price")));
        admin(abi.encodeWithSelector(IPool.updateFlashloanPremiums.selector, 9, 3000));
        mark = vm.snapshotState();
    }

    function equip(uint256 i) internal {
        prices.set(address(coins[i]), price(i));
        address[5] memory all = [users[0], users[1], users[2], users[3], address(receiver)];
        for (uint256 j; j < 5; ++j) {
            coins[i].mint(all[j], 1e12 * 10 ** coins[i].decimals());
            bytes memory give = abi.encodeWithSelector(Coin.approve.selector, pool, type(uint256).max);
            if (j < 4) {
                vm.prank(all[j]);
                (bool ok,) = address(coins[i]).call(give);
                require(ok);
            } else {
                receiver.run(address(coins[i]), give);
            }
            if (i == 4) continue;
            DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
            // Everybody may borrow for the next one, and for whoever gets the flash loans.
            for (uint256 k; k < 4; ++k) {
                bytes memory trust = abi.encodeWithSignature("approveDelegation(address,uint256)", users[k], type(uint256).max);
                if (j == 4) {
                    receiver.run(r.stableDebtTokenAddress, trust);
                    receiver.run(r.variableDebtTokenAddress, trust);
                } else if (k == (j + 1) % 4) {
                    vm.prank(all[j]);
                    (bool ok,) = r.stableDebtTokenAddress.call(trust);
                    vm.prank(all[j]);
                    (ok,) = r.variableDebtTokenAddress.call(trust);
                }
            }
        }
    }

    function price(uint256 i) internal pure returns (uint256) {
        return [uint256(1000e8), 1e8, 20000e8, 3e8, 5e8][i];
    }

    /// The first two alike, the third only in isolation, and the last one only alone.
    function usual(uint256 i) internal pure returns (uint256 t) {
        t = [uint256(8000), 7500, 5000, 7000][i] | [uint256(8500), 8000, 6500, 7500][i] << 16;
        t |= [uint256(10500), 10450, 11000, 10800][i] << 32 | [uint256(18), 6, 8, 18][i] << 48;
        t |= uint256(1) << 56 | uint256(1) << 58 | uint256(1) << 59 | uint256(1) << 63;
        if (i < 2) t |= uint256(1) << 61;
        if (i == 3) t |= uint256(1) << 62;
        t |= [uint256(1000), 2000, 1500, 0][i] << 64 | [uint256(1000), 0, 2000, 500][i] << 152;
        t |= [uint256(1), 1, 0, 2][i] << 168 | uint256(1e6) << 176;
        if (i == 2) t |= uint256(1e8) << 212;
    }

    function admin(bytes memory call) internal {
        vm.prank(configurator);
        (bool ok,) = pool.call(call);
        require(ok, "refused");
    }

    function next(uint256 below) internal returns (uint256) {
        seed = uint256(keccak256(abi.encode(seed)));
        return seed % below;
    }

    function user() internal returns (address) {
        uint256 i = next(17);
        return i == 16 ? address(receiver) : users[i % 4];
    }

    /// An asset, and most often one that the user has as collateral or owes.
    function coin(address who, uint256 bit) internal returns (uint256 i) {
        i = one(who, bit);
        // Its terms may just have changed.
        if (next(14) == 0) setTerms(i, changed(i));
    }

    function one(address who, uint256 bit) internal returns (uint256 i) {
        i = next(40);
        if (i == 0) return 4;
        i = i % 4;
        if (bit == 2 || next(8) == 0) return i;
        uint256 data = IPool(pool).getUserConfiguration(who).data;
        for (uint256 j; j < 4; ++j) {
            if (data >> (2 * ((i + j) % 4) + bit) & 1 == 1) return (i + j) % 4;
        }
    }

    function amount(uint256 i) internal returns (uint256) {
        uint256 kind = next(16);
        if (kind == 0) return 0;
        if (kind == 1) return type(uint256).max;
        if (kind == 2) return next(100);
        if (kind == 3) return seed >> next(256);
        uint256 worth = kind < 8 ? 100000 : 5000;
        return (1 + next(worth)) * 10 ** coins[i].decimals() * 1e8 / price(i) + next(3);
    }

    function mode() internal returns (uint256) {
        uint256 kind = next(40);
        return kind == 0 ? 0 : kind == 1 ? 3 : kind < 14 ? 1 : 2;
    }

    function text() internal returns (string memory) {
        bytes memory out = new bytes(next(3) == 0 ? next(100) : 31 + next(3));
        for (uint256 i; i < out.length; ++i) out[i] = bytes1(uint8(seed >> (i % 240)));
        return string(out);
    }

    /// One field of what may be done with an asset, or all of them as they were.
    function changed(uint256 i) internal virtual returns (uint256 t) {
        t = IPool(pool).getConfiguration(address(coins[i])).data;
        uint256 kind = next(24);
        if (kind < 8) return terms[i % 4];
        if (kind == 8) return put(t, 0, 16, [uint256(0), 0, 4000, 9000][next(4)]);
        if (kind == 9) return put(t, 16, 16, [uint256(0), 5000, 8200, 9500][next(4)]);
        if (kind == 10) return put(t, 32, 16, [uint256(0), 10000, 10700, 12000][next(4)]);
        if (kind == 11) return next(3) == 0 ? put(t, 48, 8, [uint256(0), 1, 2, 6, 77, 79, 80, next(256)][next(8)]) : t;
        if (kind < 16) return t ^ uint256(1) << (56 + next(8));
        if (kind == 16) return put(t, 64, 16, [uint256(0), 5000, 10000, 65535][next(4)]);
        if (kind == 17) return put(t, 80, 36, [uint256(0), 10, 1000, 1000000][next(4)]);
        if (kind == 18) return put(t, 116, 36, [uint256(0), 10, 1000, 1000000][next(4)]);
        if (kind == 19) return put(t, 152, 16, [uint256(0), 3000, 10000, 65535][next(4)]);
        if (kind == 20) return put(t, 168, 8, next(4));
        if (kind == 21) return put(t, 176, 36, [uint256(0), 10, 1000, 1000000][next(4)]);
        return put(t, 212, 40, [uint256(0), 100, 1000000, 1e10][next(4)]);
    }

    function put(uint256 t, uint256 at, uint256 bits, uint256 x) internal pure returns (uint256) {
        return t & ~((1 << bits) - 1 << at) | x << at;
    }

    /// What the world does between the calls.
    function weather() internal {
        uint256 kind = next(12);
        if (kind < 5) vm.warp(block.timestamp + (next(4) == 0 ? next(400 days) : next(2 days)));
        if (kind == 5) {
            uint256 i = next(4);
            prices.set(address(coins[i]), price(i) * (20 + next(180)) / 100);
        }
        if (kind == 6) for (uint256 i; i < 4; ++i) prices.set(address(coins[i]), price(i));
        if (kind == 7) provider.setPriceOracleSentinel(next(3) == 0 ? address(guard) : address(0));
        if (kind == 8) guard.set(next(3) != 0, next(3) != 0);
        for (uint256 i; i < 4; ++i) if (coins[i].kind() != 0) coins[i].setKind(0);
        if (kind == 9 && next(3) == 0) coins[next(4)].setKind(1 + next(5));
    }

    function some(Step memory s) internal {
        uint256 kind = s.kind = next(KINDS + 26);
        // Those that move something are more common than the others.
        if (kind >= KINDS) kind = s.kind = [uint256(0), 0, 0, 2, 2, 3, 3, 3, 3, 4, 4, 5, 9, 9, 9, 9, 10, 11, 8, 14, 14, 14, 25, 25, 7, 0][kind - KINDS];
        s.from = user();
        s.to = pool;
        address who = next(6) == 0 ? user() : s.from;
        if (kind < 9) s.call = common(kind, s.from, who);
        else if (kind < 20) s.call = rare(s, kind, who);
        else s.call = asked(s, kind, who);
        uint256 damage = next(60);
        if (damage == 0) {
            uint256 at = next(s.call.length);
            // The original ignores surplus bits of the addresses in this list, and ours refuses them.
            if (kind == 10 && at >= 260 && at < 260 + 32 * uint256(uint8(s.call[259])) && (at - 4) % 32 < 12) return;
            s.call[at] = bytes1(uint8(s.call[at]) ^ uint8(1 << next(8)));
        } else if (damage == 1) {
            bytes memory data = s.call;
            uint256 cut = next(data.length);
            assembly {
                mstore(data, cut)
            }
        }
    }

    function common(uint256 kind, address from, address who) internal returns (bytes memory) {
        uint16 code = uint16(next(3));
        if (kind < 2) {
            uint256 i = coin(who, 2);
            if (kind == 0 && next(6) == 0) return abi.encodeWithSelector(IPool.supply.selector, coins[i], mostSupply(i), who, code);
            if (kind == 0) return abi.encodeWithSelector(IPool.supply.selector, address(coins[i]), amount(i), who, code);
            return abi.encodeWithSelector(IPool.supplyWithPermit.selector, address(coins[i]), amount(i), who, code, 1, uint8(8 + next(2)), 0, 0);
        }
        if (kind == 2) {
            uint256 i = coin(from, 1);
            if (next(6) == 0) {
                // Nothing may be borrowed any more against one that they have, which then has to leave first.
                uint256 k = one(from, 1);
                setTerms(k, put(IPool(pool).getConfiguration(address(coins[k])).data, 0, 16, 0));
            }
            if (next(3) == 0) return abi.encodeWithSelector(IPool.withdraw.selector, coins[i], mostWithdraw(i, from), from);
            return abi.encodeWithSelector(IPool.withdraw.selector, address(coins[i]), amount(i), next(9) == 0 ? user() : from);
        }
        if (kind == 3) {
            uint256 i = coin(who, 2);
            bool most = next(4) == 0;
            // What they owe already is most often something that they may borrow.
            if (most && next(3) != 0) i = one(from, 0);
            if (most) return abi.encodeWithSelector(IPool.borrow.selector, coins[i], mostBorrow(i, from), 1 + next(2), code, from);
            return abi.encodeWithSelector(IPool.borrow.selector, address(coins[i]), amount(i) / 2, mode(), code, before(from));
        }
        uint256 k = coin(who, 0);
        address asset = address(coins[k]);
        if (kind == 4) return abi.encodeWithSelector(IPool.repay.selector, asset, amount(k), owed(k, who), who);
        if (kind == 5) k = coin(from, 0);
        if (kind == 5) asset = address(coins[k]);
        if (kind == 5) return abi.encodeWithSelector(IPool.repayWithATokens.selector, asset, amount(k), owed(k, from));
        if (kind == 6) return abi.encodeWithSelector(IPool.repayWithPermit.selector, asset, amount(k), owed(k, who), who, 1, uint8(8 + next(2)), 0, 0);
        if (kind == 7) return abi.encodeWithSelector(IPool.swapBorrowRateMode.selector, address(coins[coin(from, 0)]), mode());
        if (next(3) != 0) {
            // Little is left to borrow, so rates should be higher than they were.
            address at = IPool(pool).getReserveData(asset).aTokenAddress;
            if (at != address(0)) drain(k, at);
        }
        return abi.encodeWithSelector(IPool.rebalanceStableBorrowRate.selector, asset, who);
    }

    function drain(uint256 i, address at) internal virtual {
        coins[i].take(at, coins[i].balanceOf(at) * 99 / 100);
    }

    /// The way that the user owes it, most often.
    function owed(uint256 i, address who) internal returns (uint256 how) {
        how = mode();
        if (next(5) == 0) return how;
        address stable = IPool(pool).getReserveData(address(coins[i])).stableDebtTokenAddress;
        if (stable != address(0)) return StableDebtToken(stable).balanceOf(who) > 0 ? 1 : 2;
    }

    /// Prices move against the user until they can be liquidated, if they owe enough.
    function fall(address who) internal {
        for (uint256 i; i < 6; ++i) {
            (, uint256 debt,,,, uint256 health) = IPool(pool).getUserAccountData(who);
            if (debt == 0 || health < 1e18) return;
            address asset = address(coins[coin(who, 1)]);
            prices.set(asset, prices.getAssetPrice(asset) * (next(4) == 0 ? 20 : 60 + next(38)) / 100);
        }
    }

    /// Themselves, or somebody who lets them borrow.
    function before(address from) internal returns (address) {
        uint256 kind = next(9);
        if (kind == 0) return address(receiver);
        if (kind > 2) return from;
        for (uint256 i; i < 4; ++i) if (users[(i + 1) % 4] == from) return users[i];
        return from;
    }

    function rare(Step memory s, uint256 kind, address who) internal returns (bytes memory) {
        if (kind == 9) {
            who = users[next(4)];
            uint256 debt = coin(who, 0);
            if (next(6) != 0) fall(who);
            return abi.encodeWithSelector(IPool.liquidationCall.selector, address(coins[coin(who, 1)]), address(coins[debt]), who, next(3) == 0 ? type(uint256).max : amount(debt), next(3) == 0);
        }
        uint256 i = coin(s.from, kind == 13 ? 1 : 2);
        address asset = address(coins[i]);
        if (kind == 10) return several(before(s.from));
        if (kind == 11) {
            arrange();
            return abi.encodeWithSelector(IPool.flashLoanSimple.selector, address(receiver), asset, amount(i) / 4, bytes(text()), 5);
        }
        if (kind == 12 && next(2) == 0) {
            s.from = users[next(4)];
            if (IPool(pool).getUserEMode(s.from) != 0) stretch(s.from, next(2));
            return abi.encodeWithSelector(IPool.setUserEMode.selector, 0);
        }
        if (kind == 12) return abi.encodeWithSelector(IPool.setUserEMode.selector, uint8(next(4)));
        if (kind == 13) return abi.encodeWithSelector(IPool.setUserUseReserveAsCollateral.selector, asset, next(2) == 0);
        if (kind == 14) {
            // Tokens tell the pool who has them now.
            s.to = IPool(pool).getReserveData(asset).aTokenAddress;
            if (next(3) == 0 && s.to != address(0)) {
                return abi.encodeWithSelector(Coin.transfer.selector, user(), near(Coin(s.to).balanceOf(s.from)));
            }
            return abi.encodeWithSelector(Coin.transfer.selector, next(9) == 0 ? s.from : user(), amount(i) % 1e30);
        }
        if (kind < 17 && next(5) != 0) s.from = users[1];
        if (kind == 15) return abi.encodeWithSelector(IPool.mintUnbacked.selector, asset, amount(i), who, 7);
        if (kind == 16) return abi.encodeWithSelector(IPool.backUnbacked.selector, asset, amount(i), amount(i) / 1000);
        if (kind == 17) return abi.encodeWithSelector(IPool.mintToTreasury.selector, assets(next(5)));
        if (kind == 18) return abi.encodeWithSelector(IPool.getUserAccountData.selector, who);
        return abi.encodeWithSelector(IPool.deposit.selector, asset, amount(i), who, 9);
    }

    function assets(uint256 count) internal returns (address[] memory out) {
        out = new address[](count);
        for (uint256 i; i < count; ++i) out[i] = address(coins[coin(address(0), 2)]);
    }

    /// Whoever gets a flash loan most often gives it back, and sometimes does something first.
    function arrange() internal {
        bytes memory inner;
        uint256 kind = next(12);
        if (kind == 0) inner = abi.encodeWithSelector(IPool.setUserEMode.selector, uint8(next(3)));
        if (kind == 1) inner = abi.encodeWithSelector(IPool.supply.selector, address(coins[next(4)]), 1e8 * (1 + next(1000)), user(), 1);
        if (kind == 2) inner = abi.encodeWithSelector(IPool.withdraw.selector, address(coins[next(4)]), type(uint256).max, user());
        if (kind == 3) inner = abi.encodeWithSelector(IPool.borrow.selector, address(coins[next(4)]), 1e6 * (1 + next(1000)), 2, 1, address(receiver));
        receiver.set(pool, next(20) != 0, inner);
    }

    function several(address who) internal returns (bytes memory) {
        arrange();
        uint256 count = next(4);
        address[] memory list = assets(count);
        uint256[] memory amounts = new uint256[](next(30) == 0 ? next(4) : count);
        uint256[] memory modes = new uint256[](next(30) == 0 ? next(4) : count);
        for (uint256 i; i < amounts.length; ++i) amounts[i] = amount(next(4)) / 100;
        for (uint256 i; i < modes.length; ++i) modes[i] = next(3) == 0 ? mode() : 0;
        return abi.encodeWithSelector(IPool.flashLoan.selector, address(receiver), list, amounts, modes, who, bytes(text()), 6);
    }

    /// Everybody has two assets in the pool and owes a third or a fourth before anything else happens. Some are in
    /// isolation mode, and some have a category and owe its assets.
    function open(Step memory s, uint256 i) internal {
        uint256 k = i % 4;
        uint256 style = styles >> (8 * k) & 3;
        s.from = users[k];
        s.to = pool;
        uint256 what = i / 4;
        if (what == 2) {
            s.kind = 12;
            s.call = abi.encodeWithSelector(IPool.setUserEMode.selector, style == 2 ? 1 : 0);
            return;
        }
        uint256 c = (k + [uint256(0), 1, 0, 2, 3][what]) % 4;
        if (what == 4 && next(2) == 0) c = k;
        if (style == 1 && k % 2 == 0) c = [uint256(2), 3, 0, 0, 1][what];
        if (style == 2) c = [uint256(0), 1, 0, 1, 0][what];
        uint256 one = 10 ** coins[c].decimals();
        if (what < 2) {
            s.call = abi.encodeWithSelector(IPool.supply.selector, coins[c], (40000 + next(40000)) * one * 1e8 / price(c), s.from, 0);
        } else {
            s.kind = 3;
            uint256 worth = 1000 + next(what == 3 ? 25000 : 15000);
            s.call = abi.encodeWithSelector(IPool.borrow.selector, coins[c], worth * one * 1e8 / price(c), 1 + next(2), 0, s.from);
        }
    }

    /// Bring an asset up to now, so that the next call finds what this contract reads.
    function poke(uint256 i) internal {
        vm.prank(users[3]);
        (bool ok,) = pool.call(abi.encodeWithSelector(IPool.supply.selector, coins[i], 1000, users[3], 0));
        ok;
    }

    function setTerms(uint256 i, uint256 t) internal {
        vm.prank(configurator);
        (bool ok,) = pool.call(abi.encodeWithSelector(IPool.setConfiguration.selector, coins[i], DataTypes.ReserveConfigurationMap(t)));
        ok;
    }

    function near(uint256 x) internal returns (uint256) {
        return x + next(3) - (x == 0 ? 0 : 1);
    }

    function left(uint256 i, uint256 at, uint256 there) internal returns (uint256) {
        uint256 one = 10 ** coins[i].decimals();
        uint256 t = IPool(pool).getConfiguration(address(coins[i])).data;
        uint256 cap = (there / one + 1 + next(5000e8 / price(i) + 1)) % (1 << 36);
        setTerms(i, put(t, at, 36, cap));
        return cap * one > there ? near(cap * one - there) : 1;
    }

    /// As much as may still be deposited, or one more or less.
    function mostSupply(uint256 i) internal returns (uint256) {
        poke(i);
        DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
        if (r.aTokenAddress == address(0)) return 1;
        uint256 scaled = AToken(r.aTokenAddress).scaledTotalSupply() + r.accruedToTreasury;
        return left(i, 116, (scaled * r.liquidityIndex + 0.5e27) / 1e27);
    }

    /// As much as may still be borrowed: from the asset, against the user's collateral or in isolation mode.
    function mostBorrow(uint256 i, address who) internal returns (uint256) {
        poke(i);
        DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
        if (r.aTokenAddress == address(0)) return 1;
        uint256 one = 10 ** coins[i].decimals();
        uint256 kind = next(4);
        if (kind == 0) return left(i, 80, Coin(r.stableDebtTokenAddress).totalSupply() + Coin(r.variableDebtTokenAddress).totalSupply());
        if (kind == 1 && one > 1) {
            r = IPool(pool).getReserveData(address(coins[2]));
            uint256 more = 1 + next(100000);
            setTerms(2, put(r.configuration.data, 212, 40, r.isolationModeTotalDebt + more));
            return more * one / 100 + next(2) * one / 100;
        }
        (,, uint256 most,,,) = IPool(pool).getUserAccountData(who);
        return near(most) * one / prices.getAssetPrice(address(coins[i])) + next(2);
    }

    /// So much that the rest is just enough for the debt, or nearly.
    function mostWithdraw(uint256 i, address who) internal returns (uint256) {
        if (next(4) != 0) stretch(who, one(who, 0));
        poke(i);
        (uint256 worth, uint256 debt,,,,) = IPool(pool).getUserAccountData(who);
        uint256 own = IPool(pool).getConfiguration(address(coins[i])).data >> 16 & 65535;
        uint256 sum = weighed(who);
        if (own == 0 || debt == 0 || sum < debt * 1e4) return 1;
        uint256 most = (sum - debt * 1e4) / own;
        // The average threshold of what stays is rounded, and depends on how much that is.
        for (uint256 k; k < 4 && most < worth && sum > most * own; ++k) {
            uint256 average = (sum - most * own) / (worth - most);
            if (average == 0 || worth < debt * 1e4 / average) return 1;
            most = worth - debt * 1e4 / average;
        }
        return near(most) * 10 ** coins[i].decimals() / prices.getAssetPrice(address(coins[i])) + next(2);
    }

    /// The worth of all collateral, each with its threshold.
    function weighed(address who) internal view returns (uint256 sum) {
        uint256 uses = IPool(pool).getUserConfiguration(who).data;
        for (uint256 i; i < 4; ++i) {
            DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
            if (uses >> (2 * r.id + 1) & 1 == 0 || r.aTokenAddress == address(0)) continue;
            uint256 worth = Coin(r.aTokenAddress).balanceOf(who) * prices.getAssetPrice(address(coins[i])) / 10 ** coins[i].decimals();
            sum += worth * (r.configuration.data >> 16 & 65535);
        }
    }

    /// Borrow nearly all that may be. With a category, that is more than without it.
    function stretch(address who, uint256 i) internal {
        poke(i);
        (,, uint256 most,,,) = IPool(pool).getUserAccountData(who);
        uint256 all = most * 10 ** coins[i].decimals() / prices.getAssetPrice(address(coins[i]));
        vm.prank(who);
        (bool ok,) = pool.call(abi.encodeWithSelector(IPool.borrow.selector, coins[i], all * 99 / 100, 2, 0, who));
        ok;
    }

    /// The fifth asset, lent and taken back, so that only the treasury can claim some of it.
    function emptied() internal {
        address asset = address(coins[4]);
        vm.prank(configurator);
        (bool ok,) = pool.call(abi.encodeWithSelector(IPool.initReserve.selector, asset, fifth[0], fifth[1], fifth[2], strategy));
        setTerms(4, 1 << 56 | 1 << 63);
        vm.prank(users[1]);
        (ok,) = pool.call(abi.encodeWithSelector(IPool.supply.selector, asset, 1e7, users[1], 0));
        receiver.set(pool, true, "");
        if (next(3) != 0) {
            vm.prank(users[1]);
            (ok,) = pool.call(abi.encodeWithSelector(IPool.flashLoanSimple.selector, address(receiver), asset, 9e6, "", 0));
        }
        vm.prank(users[1]);
        (ok,) = pool.call(abi.encodeWithSelector(IPool.withdraw.selector, asset, type(uint256).max, users[1]));
    }

    /// What only those who run the pool may do, and questions.
    function asked(Step memory s, uint256 kind, address who) internal returns (bytes memory) {
        uint256 i = coin(who, 2);
        address asset = address(coins[i]);
        if (kind > 20 && kind < 29 && next(12) != 0) s.from = configurator;
        if (kind == 20) {
            if (next(3) != 0) s.from = address(this);
            // Assets that somebody sent to the pool by mistake.
            coins[i].mint(pool, 5);
            if (next(6) == 0) asset = who;
            return abi.encodeWithSelector(IPool.rescueTokens.selector, asset, who, 1 + next(6));
        }
        if (kind == 21 && next(3) != 0) {
            asset = address(coins[4]);
            if (next(2) == 0) emptied();
        }
        if (kind == 21) return abi.encodeWithSelector(IPool.dropReserve.selector, asset);
        if (kind == 22) return abi.encodeWithSelector(IPool.initReserve.selector, address(coins[4]), fifth[0], fifth[1], fifth[2], strategy);
        if (kind == 23) return abi.encodeWithSelector(IPool.setReserveInterestRateStrategyAddress.selector, asset, next(2) == 0 ? strategy : otherStrategy);
        if (kind == 24) {
            uint8 id = uint8(next(4));
            address source = next(2) == 0 ? address(0) : address(coins[next(4)]);
            uint16 threshold = next(4) == 0 ? 0 : uint16(5000 + next(5000));
            return abi.encodeWithSelector(IPool.configureEModeCategory.selector, id, DataTypes.EModeCategory(threshold, threshold, uint16(10000 + next(1000)), source, text()));
        }
        if (kind == 25) return abi.encodeWithSelector(IPool.setConfiguration.selector, asset, DataTypes.ReserveConfigurationMap(changed(i)));
        if (kind == 26) return abi.encodeWithSelector(IPool.updateBridgeProtocolFee.selector, next(10001));
        if (kind == 27) return abi.encodeWithSelector(IPool.updateFlashloanPremiums.selector, uint128(next(100)), uint128(next(10001)));
        if (kind == 28) return abi.encodeWithSelector(IPool.resetIsolationModeTotalDebt.selector, asset);
        if (kind == 29) return abi.encodeWithSelector(IPool.getReserveData.selector, asset);
        if (kind == 30) return abi.encodeWithSelector(IPool.getEModeCategoryData.selector, uint8(next(4)));
        if (kind == 31) return abi.encodeWithSelector(IPool.getReserveNormalizedVariableDebt.selector, asset);
        if (kind == 32) return abi.encodeWithSelector(IPool.getReserveNormalizedIncome.selector, asset);
        i = next(12);
        if (i < 9) {
            return abi.encodeWithSelector(
                [
                    IPool.getReservesList.selector,
                    IPool.ADDRESSES_PROVIDER.selector,
                    IPool.MAX_STABLE_RATE_BORROW_SIZE_PERCENT.selector,
                    IPool.FLASHLOAN_PREMIUM_TOTAL.selector,
                    IPool.BRIDGE_PROTOCOL_FEE.selector,
                    IPool.FLASHLOAN_PREMIUM_TO_PROTOCOL.selector,
                    IPool.MAX_NUMBER_RESERVES.selector,
                    bytes4(keccak256("POOL_REVISION()")),
                    bytes4(uint32(seed))
                ][i]
            );
        }
        if (i == 9) return abi.encodeWithSelector(IPool.getReserveAddressById.selector, uint16(next(6)));
        if (i == 10) return abi.encodeWithSelector(IPool.getUserEMode.selector, who);
        return abi.encodeWithSignature("initialize(address)", next(2) == 0 ? address(provider) : who);
    }

    function perform(Step memory s) internal virtual;

    function history(uint256 s, uint256 count) internal returns (Step[] memory steps) {
        vm.warp(1_700_000_000);
        seed = s;
        styles = uint256(keccak256(abi.encode(s, "styles")));
        vm.record();
        steps = new Step[](count);
        for (uint256 i; i < count; ++i) {
            if (i < OPENING) {
                open(steps[i], i);
            } else {
                weather();
                some(steps[i]);
            }
            perform(steps[i]);
        }
    }
}
