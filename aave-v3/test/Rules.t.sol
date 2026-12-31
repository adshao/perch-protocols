// SPDX-License-Identifier: MIT
pragma solidity ^0.8.10;

import "./Acting.sol";

interface IScaled {
    function balanceOf(address) external view returns (uint256);
    function totalSupply() external view returns (uint256);
    function scaledBalanceOf(address) external view returns (uint256);
    function principalBalanceOf(address) external view returns (uint256);
}

/// What has to hold of money in this pool, measured before and after each call of a random history.
contract RulesTest is Acting {
    uint256 constant HOLDERS = 6;
    uint256 constant RULES = 19;
    uint256 constant WAD = 1e18;

    enum Rule {
        IndexFalls,
        OthersLose,
        CallerGains,
        PoolOwesMore,
        PoolOwesTooMuch,
        HealthFalls,
        MarkedWithoutDeposit,
        MarkedWithoutDebt,
        DebtWithoutMark,
        SoldWhileHealthy,
        SoldTooMuch,
        SoldTooCheap,
        SaleMakesWorse,
        SaleHasToMakeWorse,
        UncountedInIsolation,
        MarkedForNothing,
        OwesAfterSaleInOne,
        PayingMakesWorse,
        TotalForgetsDebt
    }

    struct Asset {
        bool there;
        uint256 income;
        uint256 debt;
        uint256 owned;
        uint256 owed;
        uint256 accrued;
        uint256 grain;
        /// The debt at stable rates, by its total and by what each holder owes.
        uint256 stable;
        uint256 stables;
    }

    struct Person {
        uint256 health;
        uint256 debt;
        uint256 uses;
        /// How much of the collateral counts, on average, in hundredths of a percent.
        uint256 threshold;
        bool isolated;
        uint256[COINS] coins;
        uint256[COINS] lent;
        uint256[COINS] scaled;
        uint256[COINS] owes;
        uint256[COINS] raw;
    }

    struct Picture {
        Asset[COINS] assets;
        Person[HOLDERS] people;
    }

    event Known(string rule, uint256 times, uint256 seed, uint256 step, uint256 kind);
    event Checked(string what, uint256 times);
    event Broken(string rule, uint256 times, uint256 most, uint256 seed, uint256 step, uint256 kind);

    uint256[RULES] times;
    uint256[RULES] most;
    uint256[RULES] seedOf;
    uint256[RULES] stepOf;
    uint256[RULES] kindOf;
    uint256 current;
    uint256 stepNow;
    uint256 checked;
    /// Whether there was a sale with this asset on both sides.
    bool[COINS] inOne;

    function holder(uint256 i) internal view returns (address) {
        return i < 4 ? users[i] : i == 4 ? address(receiver) : address(0x7ea5);
    }

    /// Only terms that the configurator would accept, but for the treasury's part, whose change `Findings.t.sol` looks at.
    function changed(uint256 i) internal override returns (uint256 t) {
        t = IPool(pool).getConfiguration(address(coins[i])).data;
        uint256 kind = next(16);
        if (kind < 6) return terms[i % 4];
        if (kind == 6) return put(t, 0, 16, 0);
        if (kind < 9) return t ^ uint256(1) << [uint256(57), 58, 59, 63][next(4)];
        if (kind == 10) return put(t, 80, 36, [uint256(0), 1000, 1000000, 10000000][next(4)]);
        if (kind == 11) return put(t, 116, 36, [uint256(0), 1000, 1000000, 10000000][next(4)]);
        if (kind == 12) return put(t, 152, 16, [uint256(0), 1000, 3000, 10000][next(4)]);
        return t;
    }

    /// Nobody can take from the pool without a call.
    function drain(uint256, address) internal override {}

    function look() internal view returns (Picture memory p) {
        for (uint256 i; i < COINS; ++i) {
            for (uint256 j; j < HOLDERS; ++j) p.people[j].coins[i] = coins[i].balanceOf(holder(j));
            DataTypes.ReserveData memory r = IPool(pool).getReserveData(address(coins[i]));
            // The configurator of a random history also lists an asset with addresses that have no code.
            if (r.aTokenAddress.code.length == 0 || r.stableDebtTokenAddress.code.length == 0 || r.variableDebtTokenAddress.code.length == 0) continue;
            lookAt(p.assets[i], r, i);
            for (uint256 j; j < HOLDERS; ++j) holdings(p.people[j], r, i, holder(j));
        }
        for (uint256 j; j < HOLDERS; ++j) account(p.people[j], holder(j));
    }

    function lookAt(Asset memory a, DataTypes.ReserveData memory r, uint256 i) internal view {
        a.there = true;
        (a.income, a.debt) = (r.liquidityIndex, r.variableBorrowIndex);
        uint256 income = IPool(pool).getReserveNormalizedIncome(address(coins[i]));
        uint256 debt = IPool(pool).getReserveNormalizedVariableDebt(address(coins[i]));
        a.grain = (income > debt ? income : debt) / 1e27 + 1;
        a.accrued = (r.accruedToTreasury * income + 0.5e27) / 1e27;
        a.owned = coins[i].balanceOf(r.aTokenAddress) + r.unbacked;
        a.stable = IScaled(r.stableDebtTokenAddress).totalSupply();
        // The total of these debts is an estimate, from their average rate.
        for (uint256 j; j < HOLDERS; ++j) a.stables += IScaled(r.stableDebtTokenAddress).balanceOf(holder(j));
        a.owned += a.stables + IScaled(r.variableDebtTokenAddress).totalSupply();
        a.owed = IScaled(r.aTokenAddress).totalSupply() + a.accrued;
    }

    function holdings(Person memory h, DataTypes.ReserveData memory r, uint256 i, address who) internal view {
        h.lent[i] = IScaled(r.aTokenAddress).balanceOf(who);
        h.scaled[i] = IScaled(r.aTokenAddress).scaledBalanceOf(who);
        h.owes[i] = IScaled(r.stableDebtTokenAddress).balanceOf(who) + IScaled(r.variableDebtTokenAddress).balanceOf(who);
        h.raw[i] = IScaled(r.stableDebtTokenAddress).principalBalanceOf(who) + IScaled(r.variableDebtTokenAddress).scaledBalanceOf(who);
    }

    function account(Person memory h, address who) internal view {
        (, h.debt,, h.threshold,, h.health) = IPool(pool).getUserAccountData(who);
        h.uses = IPool(pool).getUserConfiguration(who).data;
        uint256 bits = h.uses & 0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa;
        if (bits == 0 || bits & (bits - 1) != 0) return;
        uint256 id;
        while (bits >> (2 * id + 1) != 1) ++id;
        uint256 ceiling = IPool(pool).getConfiguration(IPool(pool).getReserveAddressById(uint16(id))).data >> 212 & (1 << 40) - 1;
        h.isolated = ceiling != 0;
    }

    function broken(Rule rule, uint256 much, uint256 kind) internal {
        uint256 i = uint256(rule);
        ++times[i];
        if (much >= most[i]) (most[i], seedOf[i], stepOf[i], kindOf[i]) = (much, current, stepNow, kind);
    }

    /// All that somebody has of an asset, without what they owe of it.
    function worth(Person memory h, uint256 i) internal pure returns (int256) {
        return int256(h.coins[i] + h.lent[i]) - int256(h.owes[i]);
    }

    function word(bytes memory data, uint256 at) internal pure returns (uint256 x) {
        assembly {
            x := mload(add(add(data, 36), mul(at, 32)))
        }
    }

    function perform(Step memory s) internal override {
        ++stepNow;
        // What only those who run the pool do has rules of its own, and so has a call that somebody damaged.
        bool money = s.kind < 20 && s.kind != 18 && s.call.length > 67;
        Picture memory a;
        if (money) a = look();
        vm.prank(s.from);
        (s.ok, s.out) = s.to.call{gas: 30000000}(s.call);
        if (!money || !s.ok) return;
        ++checked;
        Picture memory b = look();
        if (s.kind == 9 && word(s.call, 0) == word(s.call, 1)) inOne[which(word(s.call, 0))] = true;
        books(a, b, s.kind);
        people(a, b, s);
        if (s.kind == 9) sale(a, b, s);
    }

    function books(Picture memory a, Picture memory b, uint256 kind) internal {
        for (uint256 i; i < COINS; ++i) {
            (Asset memory x, Asset memory y) = (a.assets[i], b.assets[i]);
            if (!x.there || !y.there) continue;
            if (y.stable == 0 && y.stables > 1000 * y.grain && x.stable != 0) broken(Rule.TotalForgetsDebt, y.stables, kind);
            if (y.income < x.income || y.debt < x.debt) broken(Rule.IndexFalls, 0, kind);
            // The treasury's part of the interest is only counted when a call brings the asset up to now.
            int256 before = int256(x.owned) - int256(x.owed - x.accrued);
            int256 later = int256(y.owned) - int256(y.owed - y.accrued);
            int256 gone = before - later;
            if (kind != 17 && gone > int256(4 * y.grain)) broken(Rule.PoolOwesMore, uint256(gone) / y.grain, kind);
            if (y.owed > y.owned + 200 * y.grain) broken(inOne[i] ? Rule.OwesAfterSaleInOne : Rule.PoolOwesTooMuch, (y.owed - y.owned) * 1e6 / y.owned, kind);
        }
    }

    function people(Picture memory a, Picture memory b, Step memory s) internal {
        for (uint256 j; j < HOLDERS; ++j) {
            (Person memory x, Person memory y) = (a.people[j], b.people[j]);
            address who = holder(j);
            for (uint256 i; i < COINS; ++i) {
                if (!a.assets[i].there || !b.assets[i].there) continue;
                balance(worth(y, i) - worth(x, i), int256(b.assets[i].grain), who, s);
                marks(x, y, i, s.kind == 5 || s.kind == 9 && who == s.from, s.kind);
            }
            if (s.kind != 9 || word(s.call, 2) != uint160(who)) poorer(x, y, s.kind);
            if (y.isolated && !x.isolated && y.debt != 0) broken(Rule.UncountedInIsolation, y.debt, s.kind);
        }
    }

    /// Whether somebody comes to have too little collateral, or even less, by a call that isn't a sale of theirs.
    function poorer(Person memory x, Person memory y, uint256 kind) internal {
        // The average is cut to a hundredth of a percent, so more collateral can count for a little less.
        if (y.health >= WAD || y.health + y.health / (y.threshold + 1) + y.health / 1e9 >= x.health) return;
        // Who pays with their collateral loses more health than the smaller debt gives, once they have little enough.
        bool deep = kind == 5 && x.health < WAD;
        broken(deep ? Rule.PayingMakesWorse : Rule.HealthFalls, x.health > WAD ? WAD - y.health : x.health - y.health, kind);
    }

    function balance(int256 more, int256 grain, address who, Step memory s) internal {
        bool flash = s.kind == 10 || s.kind == 11;
        // Somebody may borrow for whoever lets them, and the borrower of a flash loan pays for it.
        bool agreed = s.kind == 3 && word(s.call, 4) == uint160(who) || flash;
        bool sold = s.kind == 9 && word(s.call, 2) == uint160(who);
        if (who != s.from) {
            if (!agreed && !sold && more < -4 * grain) broken(Rule.OthersLose, uint256(-more / grain), s.kind);
            return;
        }
        bool taker = s.kind == 9 || s.kind == 15 || s.kind == 3 && word(s.call, 4) != uint160(who) || flash;
        if (!taker && more > 4 * grain) broken(Rule.CallerGains, uint256(more / grain), s.kind);
    }

    /// The two bits that say whether somebody lends an asset as collateral and whether they owe it.
    function marks(Person memory x, Person memory y, uint256 i, bool nothing, uint256 kind) internal {
        uint256 at = 2 * IPool(pool).getReserveData(address(coins[i])).id;
        bool lends = y.uses >> (at + 1) & 1 == 1;
        bool lent = x.uses >> (at + 1) & 1 == 1;
        if (lends && y.scaled[i] == 0 && !(lent && x.scaled[i] == 0)) broken(nothing ? Rule.MarkedForNothing : Rule.MarkedWithoutDeposit, 0, kind);
        // Only what this call made wrong.
        if (x.uses >> at & 1 == 1 != (x.raw[i] != 0)) return;
        bool owes = y.uses >> at & 1 == 1;
        if (owes && y.raw[i] == 0) broken(Rule.MarkedWithoutDebt, 0, kind);
        if (!owes && y.raw[i] != 0) broken(Rule.DebtWithoutMark, y.owes[i], kind);
    }

    function which(uint256 asset) internal view returns (uint256 i) {
        while (address(coins[i]) != address(uint160(asset))) ++i;
    }

    function value(uint256 amount, uint256 i) internal view returns (uint256) {
        return amount * prices.getAssetPrice(address(coins[i])) / 10 ** coins[i].decimals();
    }

    /// Whose collateral was sold.
    function sale(Picture memory a, Picture memory b, Step memory s) internal {
        uint256 j;
        while (uint160(holder(j)) != word(s.call, 2)) ++j;
        if (holder(j) == s.from) return;
        (Person memory x, Person memory y) = (a.people[j], b.people[j]);
        if (x.health >= WAD) broken(Rule.SoldWhileHealthy, x.health, 9);
        (uint256 c, uint256 d) = (which(word(s.call, 0)), which(word(s.call, 1)));
        // If both are the same asset, what is lost and what is paid can't be told apart here, but they can by what each token says.
        uint256 paid = x.owes[d] - y.owes[d];
        if (x.health > 0.95e18 && 2 * paid > x.owes[d] + 4 * b.assets[d].grain) broken(Rule.SoldTooMuch, paid * 1e4 / x.owes[d], 9);
        // With a category the price can be another one, so only those without are looked at here.
        if (IPool(pool).getUserEMode(holder(j)) != 0) return;
        cheap(x.lent[c] - y.lent[c], paid, c, d, b);
        // Where the bonus takes more health than the paid debt gives back, a sale has to make it worse.
        uint256 t = IPool(pool).getConfiguration(address(coins[c])).data;
        bool helps = x.health > (t >> 16 & 65535) * (t >> 32 & 65535) * 1e10;
        if (y.debt != 0 && y.health < x.health) broken(helps ? Rule.SaleMakesWorse : Rule.SaleHasToMakeWorse, x.health - y.health, 9);
    }

    function cheap(uint256 lost, uint256 paid, uint256 c, uint256 d, Picture memory b) internal {
        uint256 bonus = IPool(pool).getConfiguration(address(coins[c])).data >> 32 & 65535;
        uint256 allowed = value(paid + 2 * b.assets[d].grain, d) * bonus / 1e4 + value(4 * b.assets[c].grain, c) + 2;
        if (value(lost, c) > allowed) broken(Rule.SoldTooCheap, (value(lost, c) - allowed) * 1e6 / allowed, 9);
    }

    struct Tally {
        uint256[RULES] times;
        uint256[RULES] most;
        uint256[RULES] seedOf;
        uint256[RULES] stepOf;
        uint256[RULES] kindOf;
        uint256 checked;
    }

    function name(uint256 i) internal pure returns (string memory) {
        return [
            "IndexFalls", "OthersLose", "CallerGains", "PoolOwesMore", "PoolOwesTooMuch", "HealthFalls", "MarkedWithoutDeposit",
            "MarkedWithoutDebt", "DebtWithoutMark", "SoldWhileHealthy", "SoldTooMuch", "SoldTooCheap", "SaleMakesWorse", "SaleHasToMakeWorse", "UncountedInIsolation",
            "MarkedForNothing", "OwesAfterSaleInOne", "PayingMakesWorse", "TotalForgetsDebt"
        ][i];
    }

    /// What is known to happen, in the original too. Two can't be helped: selling or paying with collateral at its price makes
    /// it worse for whoever is that deep in debt. `Findings.t.sol` has the shortest history for each of the others.
    function known(uint256 i) internal pure returns (bool) {
        return i == uint256(Rule.SaleHasToMakeWorse) || i >= uint256(Rule.UncountedInIsolation);
    }

    function run(address code, uint256 from) internal {
        use(code);
        mark = vm.snapshotState();
        uint256 count = vm.envOr("HISTORIES", uint256(10));
        from = vm.envOr("SEED", from);
        Tally memory t;
        for (uint256 s = from; s < from + count; ++s) {
            // This takes back what is written here too.
            vm.revertToState(mark);
            mark = vm.snapshotState();
            current = s;
            history(s, 60);
            t.checked += checked;
            for (uint256 i; i < RULES; ++i) {
                t.times[i] += times[i];
                if (times[i] > 0 && most[i] >= t.most[i]) (t.most[i], t.seedOf[i], t.stepOf[i], t.kindOf[i]) = (most[i], seedOf[i], stepOf[i], kindOf[i]);
            }
        }
        bool fine = true;
        for (uint256 i; i < RULES; ++i) {
            if (t.times[i] == 0) continue;
            if (known(i)) {
                emit Known(name(i), t.times[i], t.seedOf[i], t.stepOf[i], t.kindOf[i]);
                continue;
            }
            fine = false;
            emit Broken(name(i), t.times[i], t.most[i], t.seedOf[i], t.stepOf[i], t.kindOf[i]);
        }
        emit Checked("calls", t.checked);
        require(t.checked >= 15 * count, "too few calls went through");
        require(fine, "a rule is broken");
    }

    function testRulesOriginal1() public { run(original, 1000); }
    function testRulesOriginal2() public { run(original, 2000); }
    function testRulesOurs1() public { run(ours, 3000); }
    function testRulesOurs2() public { run(ours, 4000); }
}
