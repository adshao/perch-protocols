// SPDX-License-Identifier: GPL-2.0-or-later
pragma solidity ^0.8.19;

// So that it is compiled.
import {Morpho} from "morpho-blue/Morpho.sol";
import {IMorphoBase, MarketParams} from "morpho-blue/interfaces/IMorpho.sol";
import {Acting, Log, SCRIPT, plain} from "./Acting.sol";

interface Env {
    function envOr(string calldata, string calldata) external view returns (string memory);
}

struct Totals {
    uint256 supplied;
    uint256 supplyShares;
    uint256 borrowed;
    uint256 borrowShares;
    uint256 since;
    uint256 fee;
}

struct Position {
    uint256 supplyShares;
    uint256 borrowShares;
    uint256 collateral;
}

/// The rules that `proofs/` proves of the bytecode from Rattle, tried on the original: after each call, they are worked
/// out anew from what the contract stores. `TARGET` names another contract to try, such as IMorphoBlue.json.
contract RulesTest is Acting {
    bytes32[] ids;
    mapping(bytes32 => MarketParams) terms;
    mapping(bytes32 => Totals) totals;
    mapping(bytes32 => mapping(address => Position)) positions;
    address[] people;
    mapping(address => bool) known;
    mapping(address => mapping(address => bool)) allowed;
    address feeRecipient;

    // What the call at hand did to each market.
    mapping(bytes32 => uint256) badAssets;
    mapping(bytes32 => uint256) badShares;
    mapping(bytes32 => uint256) feeShares;
    mapping(bytes32 => mapping(address => bool)) named;
    mapping(string => uint256) uses;

    event Used(string rule, uint256 times);
    event Broken(string rule, bytes call);

    function make() internal override {
        original = create(vm.getCode(Env(address(vm)).envOr("TARGET", string("Morpho.sol:Morpho"))));
        ours = original;
        meet(address(0));
    }

    function meet(address who) internal {
        if (!known[who]) people.push(who);
        known[who] = true;
    }

    function rule(bool holds, string memory name, bytes memory call) internal {
        ++uses[name];
        if (!holds) emit Broken(name, call);
        require(holds, name);
    }

    /// Whether a * b <= c * d, of any size.
    function atMost(uint256 a, uint256 b, uint256 c, uint256 d) internal pure returns (bool) {
        (uint256 h, uint256 l) = product(a, b);
        (uint256 k, uint256 m) = product(c, d);
        return h < k || (h == k && l <= m);
    }

    function product(uint256 a, uint256 b) internal pure returns (uint256 high, uint256 low) {
        assembly {
            let r := mulmod(a, b, not(0))
            low := mul(a, b)
            high := sub(sub(r, low), lt(r, low))
        }
    }

    /// A share of the first totals is worth no more than one of the second.
    function noLoss(uint256 a, uint256 s, uint256 b, uint256 t) internal pure returns (bool) {
        return atMost(1 + a, 1e6 + t, 1 + b, 1e6 + s);
    }

    function owing(uint256 shares, uint256 assets, uint256 count) internal pure returns (uint256) {
        return (shares * (1 + assets) + (1e6 + count - 1)) / (1e6 + count);
    }

    function readTotals(bytes32 id) internal returns (Totals memory t) {
        (, bytes memory out) = original.call(abi.encodeWithSignature("market(bytes32)", id));
        t = abi.decode(out, (Totals));
    }

    function readPosition(bytes32 id, address who) internal returns (Position memory p) {
        (, bytes memory out) = original.call(abi.encodeWithSignature("position(bytes32,address)", id, who));
        p = abi.decode(out, (Position));
    }

    /// The word that a contract answers, which may be another than the one that was meant.
    function answered(uint256 how, uint256 word) internal pure returns (uint256) {
        return how & 31 == 5 ? how : word;
    }

    /// What is owed grows by this until now.
    function interest(bytes32 id, Totals memory t) internal view returns (uint256) {
        if (terms[id].irm == address(0) || time == t.since) return 0;
        uint256 x = answered(SCRIPT.kind() >> 16, SCRIPT.rate()) * (time - t.since);
        uint256 second = x * x / 2e18;
        return t.borrowed * (x + second + second * x / 3e18) / 1e18;
    }

    function limit(bytes32 id, uint256 collateral) internal view returns (uint256) {
        return collateral * answered(SCRIPT.kind() >> 8, SCRIPT.price()) / 1e36 * terms[id].lltv / 1e18;
    }

    function pair(address from, bytes memory call, bytes memory) internal override returns (bool ok, bytes memory out) {
        vm.recordLogs();
        vm.prank(from);
        (ok, out) = original.call(call);
        ++tries[bytes4(call)];
        if (ok) ++works[bytes4(call)];
        // Without calls from inside of the call, it is one stretch, and the rules are exact.
        bool simple = SCRIPT.kind() & 1 == 0;
        Log[] memory logs = vm.getRecordedLogs();
        // The events of a call that is undone are in it too.
        for (uint256 i; ok && i < logs.length; ++i) {
            if (logs[i].emitter == original) follow(logs[i], call, simple);
        }
        if (!simple) learn();
        for (uint256 i; i < ids.length; ++i) {
            checkMarket(ids[i], call, simple);
        }
        for (uint256 i; i < 3; ++i) {
            checkToken(tokens[i], call);
        }
        for (uint256 i; i < ids.length; ++i) {
            bytes32 id = ids[i];
            (badAssets[id], badShares[id], feeShares[id]) = (0, 0, 0);
            for (uint256 j; j < people.length; ++j) {
                named[id][people[j]] = false;
            }
        }
        out = plain(out);
    }

    /// Some calls from inside may have been undone, so see what is really there.
    function learn() internal {
        feeRecipient = address(uint160(ask(abi.encodeWithSignature("feeRecipient()"))));
        for (uint256 i; i < people.length; ++i) {
            for (uint256 j; j < people.length; ++j) {
                allowed[people[i]][people[j]] =
                    ask(abi.encodeCall(IMorphoBase.isAuthorized, (people[i], people[j]))) != 0;
            }
        }
        for (uint256 i; i < ids.length;) {
            if (readTotals(ids[i]).since != 0) {
                ++i;
                continue;
            }
            ids[i] = ids[ids.length - 1];
            ids.pop();
        }
    }

    function ask(bytes memory call) internal returns (uint256) {
        (, bytes memory out) = original.call(call);
        return abi.decode(out, (uint256));
    }

    /// Learn from an event who has a part in it, and check who asked for it.
    function follow(Log memory log, bytes memory call, bool simple) internal {
        bytes32 kind = log.topics[0];
        if (kind == keccak256("CreateMarket(bytes32,(address,address,address,address,uint256))")) {
            for (uint256 i; i < ids.length; ++i) {
                if (ids[i] == log.topics[1]) return;
            }
            ids.push(log.topics[1]);
            terms[log.topics[1]] = abi.decode(log.data, (MarketParams));
            return;
        }
        if (kind == keccak256("SetFeeRecipient(address)")) {
            feeRecipient = address(uint160(uint256(log.topics[1])));
            return meet(feeRecipient);
        }
        if (kind == keccak256("SetAuthorization(address,address,address,bool)")) {
            address holder = address(uint160(uint256(log.topics[2])));
            meet(holder);
            meet(address(uint160(uint256(log.topics[3]))));
            allowed[holder][address(uint160(uint256(log.topics[3])))] = abi.decode(log.data, (bool));
            return;
        }
        bytes32 id = log.topics.length > 1 ? log.topics[1] : bytes32(0);
        if (kind == keccak256("AccrueInterest(bytes32,uint256,uint256,uint256)")) {
            (, uint256 x, uint256 f) = abi.decode(log.data, (uint256, uint256, uint256));
            Totals memory t = totals[id];
            if (simple) {
                rule(x == interest(id, t), "interest is as the rate and the time say", call);
                uint256 g = x * t.fee / 1e18;
                rule(
                    atMost(f, 1 + (t.supplied + x - g), g, 1e6 + t.supplyShares),
                    "the fee is no more than its part of the interest",
                    call
                );
            }
            feeShares[id] += f;
            return;
        }
        // Topic 3 names who has the position if the caller is indexed, and else topic 2.
        bool taking = kind == keccak256("Withdraw(bytes32,address,address,address,uint256,uint256)")
            || kind == keccak256("Borrow(bytes32,address,address,address,uint256,uint256)")
            || kind == keccak256("WithdrawCollateral(bytes32,address,address,address,uint256)");
        if (taking) {
            address holder = address(uint160(uint256(log.topics[2])));
            address caller = abi.decode(log.data, (address));
            meet(holder);
            named[id][holder] = true;
            rule(caller == holder || allowed[holder][caller], "only the holder or whom they allowed may take", call);
            if (simple && kind != keccak256("Withdraw(bytes32,address,address,address,uint256,uint256)")) {
                checkHealthy(id, holder, call);
            }
            return;
        }
        bool giving = kind == keccak256("Supply(bytes32,address,address,uint256,uint256)")
            || kind == keccak256("Repay(bytes32,address,address,uint256,uint256)")
            || kind == keccak256("SupplyCollateral(bytes32,address,address,uint256)");
        bool closing = kind == keccak256("Liquidate(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)");
        if (!giving && !closing) return;
        address who = address(uint160(uint256(log.topics[3])));
        meet(who);
        named[id][who] = true;
        if (closing) {
            (,,, uint256 bad, uint256 shares) = abi.decode(log.data, (uint256, uint256, uint256, uint256, uint256));
            badAssets[id] += bad;
            badShares[id] += shares;
            if (simple) checkClosed(id, who, bad, shares, call);
        }
    }

    function checkHealthy(bytes32 id, address who, bytes memory call) internal {
        Position memory p = readPosition(id, who);
        Totals memory t = readTotals(id);
        rule(
            p.borrowShares == 0 || owing(p.borrowShares, t.borrowed, t.borrowShares) <= limit(id, p.collateral),
            "who takes stays healthy",
            call
        );
    }

    function checkClosed(bytes32 id, address who, uint256 bad, uint256 shares, bytes memory call) internal {
        Position memory was = positions[id][who];
        Totals memory t = totals[id];
        uint256 owed = owing(was.borrowShares, t.borrowed + interest(id, t), t.borrowShares);
        rule(owed > limit(id, was.collateral), "only the unhealthy are liquidated", call);
        Position memory p = readPosition(id, who);
        if (bad == 0 && shares == 0) return;
        t = readTotals(id);
        rule(p.collateral == 0 && p.borrowShares == 0, "a debt is written off only if nothing is left", call);
        rule(shares <= was.borrowShares, "no more shares are written off than were owed", call);
        rule(
            bad <= owing(shares, t.borrowed + bad, t.borrowShares + shares),
            "no more is written off than the shares come to",
            call
        );
    }

    function checkMarket(bytes32 id, bytes memory call, bool simple) internal {
        Totals memory a = totals[id];
        Totals memory b = readTotals(id);
        uint256 bad = badAssets[id];
        rule(b.fee <= 0.25e18, "the fee is no more than a quarter", call);
        rule(b.borrowed <= b.supplied, "no more is lent than there is", call);
        if (simple || bad == 0) {
            rule(noLoss(a.supplied, a.supplyShares, b.supplied + bad, b.supplyShares), "no share loses", call);
        }
        if (simple) {
            uint256 owed = b.borrowed + bad;
            uint256 x = b.since == a.since || a.since == 0 ? 0 : interest(id, a);
            rule(
                owed == 0 || noLoss(owed, b.borrowShares + badShares[id], a.borrowed + x, a.borrowShares),
                "a debt gets dearer only by the interest",
                call
            );
        }
        (uint256 supply, uint256 debt) = (0, 0);
        for (uint256 i; i < people.length; ++i) {
            address who = people[i];
            Position memory p = readPosition(id, who);
            Position memory was = positions[id][who];
            if (!named[id][who]) {
                rule(
                    p.borrowShares == was.borrowShares && p.collateral == was.collateral, "nobody else is touched", call
                );
                rule(
                    p.supplyShares == was.supplyShares + (who == feeRecipient ? feeShares[id] : 0)
                        || (!simple && who == feeRecipient),
                    "nobody else's shares change, but for the fee",
                    call
                );
            }
            supply += p.supplyShares;
            debt += p.borrowShares;
            positions[id][who] = p;
        }
        rule(supply == b.supplyShares, "the shares add up", call);
        rule(debt == b.borrowShares, "the debts add up", call);
        totals[id] = b;
    }

    /// What it took of a token and hasn't sent is enough for all that it owes in it.
    function checkToken(address token, bytes memory call) internal {
        uint256 due;
        for (uint256 i; i < ids.length; ++i) {
            if (terms[ids[i]].loanToken == token) due += totals[ids[i]].supplied - totals[ids[i]].borrowed;
            if (terms[ids[i]].collateralToken != token) continue;
            for (uint256 j; j < people.length; ++j) {
                due += positions[ids[i]][people[j]].collateral;
            }
        }
        unchecked {
            uint256 has = SCRIPT.took(original, token) - SCRIPT.sent(original, token);
            rule(has < 1 << 255 && has >= due, "it has all that it owes", call);
        }
    }

    function testFuzzRules(uint256 s) public {
        seed = s;
        history(25);
    }

    function play(uint256 s) external {
        for (uint256 i; i < ids.length; ++i) {
            delete totals[ids[i]];
            for (uint256 j; j < people.length; ++j) {
                delete positions[ids[i]][people[j]];
            }
        }
        delete ids;
        make();
        learn();
        seed = s;
        history(25);
    }

    /// How often each rule had something to say.
    function testRulesUsed() public {
        // A call for each, so that its memory is free again, and a new contract.
        for (uint256 i; i < 150; ++i) {
            this.play(i);
        }
        string[8] memory names = [
            "interest is as the rate and the time say",
            "the fee is no more than its part of the interest",
            "only the holder or whom they allowed may take",
            "who takes stays healthy",
            "only the unhealthy are liquidated",
            "a debt is written off only if nothing is left",
            "nobody else is touched",
            "it has all that it owes"
        ];
        for (uint256 i; i < 8; ++i) {
            emit Used(names[i], uses[names[i]]);
            require(uses[names[i]] >= 5, "a rule is hardly used");
        }
    }
}
