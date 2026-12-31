// SPDX-License-Identifier: GPL-2.0-or-later
pragma solidity ^0.8.19;

import {IMorphoBase, MarketParams, Market, Authorization, Signature, Id} from "morpho-blue/interfaces/IMorpho.sol";

struct Log {
    bytes32[] topics;
    bytes data;
    address emitter;
}

interface Vm {
    function getCode(string calldata) external view returns (bytes memory);
    function etch(address, bytes calldata) external;
    function prank(address) external;
    function warp(uint256) external;
    function addr(uint256) external pure returns (address);
    function sign(uint256, bytes32) external pure returns (uint8, bytes32, bytes32);
    function record() external;
    function accesses(address) external returns (bytes32[] memory reads, bytes32[] memory writes);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function load(address, bytes32) external view returns (bytes32);
}

/// What everybody around the two contracts does next, and what each contract has done so far.
contract Script {
    uint256 public rate;
    uint256 public price;
    uint256 public kind;
    bytes[] public calls;
    mapping(address => uint256) public made;
    mapping(address => bytes32) public trace;
    uint256 public inside;
    /// What a contract took of a token, and what it sent.
    mapping(address => mapping(address => uint256)) public took;
    mapping(address => mapping(address => uint256)) public sent;

    function set(uint256 r, uint256 p, uint256 k, bytes[] calldata c, address a, address b) external {
        (rate, price, kind) = (r, p, k);
        calls = c;
        delete made[a];
        delete made[b];
        delete trace[a];
        delete trace[b];
    }

    function setPrice(uint256 p) external {
        price = p;
    }

    function note(address morpho, bytes32 h) external {
        trace[morpho] = keccak256(abi.encode(trace[morpho], h));
    }

    function move(address morpho, bool out, uint256 value) external {
        mapping(address => uint256) storage sum = out ? sent[morpho] : took[morpho];
        // It may go around, but the difference of the two is right.
        unchecked {
            sum[msg.sender] += value;
        }
    }

    /// The next call to make from inside of a call, if any.
    function next(address morpho) external returns (bytes memory call) {
        uint256 i = made[morpho]++;
        if (i < calls.length) {
            call = calls[i];
            ++inside;
        }
    }
}

Script constant SCRIPT = Script(address(0x5c1197));

/// Plays every part: a token, an oracle, a rate model, and an account that is called back.
contract Peer {
    fallback() external payable {
        uint256 kind = SCRIPT.kind();
        // Nothing can be written while a price is asked for.
        if (msg.sig == 0xa035b1fe) return answer(kind >> 8, SCRIPT.price());
        bytes memory data = msg.data;
        if (msg.sig == 0x23b872dd) {
            // The receiver is the one who asks. Leave it out, since the two differ.
            (address from, address to, uint256 value) = abi.decode(msg.data[4:], (address, address, uint256));
            require(to == msg.sender, "receiver");
            data = abi.encode(msg.sig, from, value);
            SCRIPT.move(msg.sender, false, value);
        }
        if (msg.sig == 0xa9059cbb) SCRIPT.move(msg.sender, true, uint256(bytes32(msg.data[36:68])));
        SCRIPT.note(msg.sender, keccak256(abi.encode(address(this), data, msg.value)));
        if (kind & 1 == 1) {
            bytes memory call = SCRIPT.next(msg.sender);
            if (call.length > 0) {
                (bool ok, bytes memory out) = msg.sender.call(call);
                SCRIPT.note(msg.sender, keccak256(abi.encode(ok, plain(out))));
            }
        }
        if (msg.sig == 0x9451fed4) return answer(kind >> 16, SCRIPT.rate());
        if (msg.sig == 0xa9059cbb || msg.sig == 0x23b872dd) {
            uint256 k = (kind >> 24) % 16;
            // Some tokens answer nothing.
            if (k < 4) return;
            return answer(k == 4 ? 0 : kind >> 28, k == 5 ? 0 : 1);
        }
        answer(kind >> 40, 1);
    }

    /// A word as it should be, or in one of 32 cases each: an error, too little, too much, or another word.
    function answer(uint256 how, uint256 word) internal pure {
        assembly {
            mstore(0, word)
            mstore(32, how)
            switch and(how, 31)
            case 1 { revert(0, 0) }
            case 2 { revert(0, 36) }
            case 3 { return(0, 31) }
            case 4 { return(0, 64) }
            case 5 { return(32, 32) }
            case 6 { return(0, 0) }
            default { return(0, 32) }
        }
    }
}

/// Foundry replaces the empty error of a contract that found no code at an address by a message of its own, which may
/// name an address from an earlier call. This takes the message away again.
function plain(bytes memory out) pure returns (bytes memory) {
    if (out.length < 96) return out;
    bytes32 text;
    assembly {
        text := mload(add(out, 96))
    }
    return bytes28(text) == bytes28("call to non-contract address") ? bytes("") : out;
}

/// Random calls by a few users to two contracts, or to one.
abstract contract Acting {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    address original;
    address ours;
    address owner;
    uint256 seed;
    uint256 time = 1000;
    address[4] users;
    address[3] tokens = [address(0x70001), address(0x70002), address(0x70003)];
    address oracle = address(0x0a01);
    address irm = address(0x1901);
    uint256[4] lltvs = [uint256(0), 0.8e18, 0.945e18, 1e18 - 1];

    mapping(bytes4 => uint256) tries;
    mapping(bytes4 => uint256) works;

    event Which(bytes call);
    event Rate(string name, uint256 tries, uint256 works);

    function setUp() public {
        owner = address(this);
        make();
        vm.etch(address(SCRIPT), type(Script).runtimeCode);
        bytes memory peer = type(Peer).runtimeCode;
        for (uint256 i; i < 4; ++i) {
            users[i] = vm.addr(i + 1);
            vm.etch(users[i], peer);
        }
        // The last token has no code.
        for (uint256 i; i < 2; ++i) {
            vm.etch(tokens[i], peer);
        }
        vm.etch(oracle, peer);
        vm.etch(irm, peer);
        vm.warp(time);
    }

    /// Make `original` and `ours`.
    function make() internal virtual;

    /// Make a call to both, where `same` is for `ours`.
    function pair(address from, bytes memory call, bytes memory same) internal virtual returns (bool, bytes memory);

    function create(bytes memory code) internal returns (address made) {
        code = abi.encodePacked(code, abi.encode(address(this)));
        assembly {
            made := create(0, add(code, 32), mload(code))
        }
        require(made != address(0), "not created");
    }

    function next(uint256 below) internal returns (uint256) {
        seed = uint256(keccak256(abi.encode(seed)));
        return seed % below;
    }

    function both(address from, bytes memory call) internal returns (bool, bytes memory) {
        return pair(from, call, call);
    }

    // Random calls.

    MarketParams[3] markets;

    function market() internal returns (MarketParams memory) {
        if (next(40) != 0) return markets[next(3)];
        return MarketParams(tokens[next(3)], tokens[next(3)], oracle, next(2) == 0 ? irm : address(0), lltvs[next(4)]);
    }

    function user() internal returns (address) {
        return next(40) == 0 ? address(0) : users[next(next(3) == 0 ? 4 : 2)];
    }

    /// Mostly amounts that go together, and sometimes any word.
    function amount() internal returns (uint256) {
        uint256 k = next(40);
        if (k == 0) return next(type(uint256).max) >> next(256);
        if (k == 1) return type(uint256).max - next(3);
        if (k == 2) return next(4);
        if (k == 3) return uint256(type(uint128).max) + next(3) - 1;
        return next(1e21) >> next(12);
    }

    /// Assets or shares: one of the two is zero, but for a few.
    function sizes() internal returns (uint256 a, uint256 b) {
        uint256 k = next(30);
        if (k == 0) return (0, 0);
        if (k == 1) return (amount(), amount());
        return k % 2 == 0 ? (amount(), 0) : (uint256(0), next(5) == 0 ? amount() : amount() % 2 ** 200 * 1e6);
    }

    /// What a user has: shares of the supply, shares of the debt, or collateral.
    function exact(MarketParams memory m, address who, uint256 kind) internal returns (uint256) {
        (, bytes memory out) =
            original.call(abi.encodeWithSignature("position(bytes32,address)", keccak256(abi.encode(m)), who));
        (uint256 a, uint256 b, uint256 c) = abi.decode(out, (uint256, uint256, uint256));
        return kind == 0 ? a : kind == 1 ? b : c;
    }

    /// Often all of it, and at times more.
    function all(MarketParams memory m, address who, uint256 kind) internal returns (uint256) {
        uint256 most = exact(m, who, kind);
        uint256 k = next(8);
        return k == 0 ? most + 1 : k < 5 ? most : next(most + 1);
    }

    address last;
    bool[] enough;

    /// Somebody who owes something, if there is anybody.
    function debtor(MarketParams memory m, address who) internal returns (MarketParams memory, address) {
        uint256 from = next(12);
        for (uint256 i; i < 12; ++i) {
            uint256 j = (from + i) % 12;
            bytes32 id = keccak256(abi.encode(markets[j / 4]));
            (, bytes memory out) = original.call(abi.encodeWithSignature("position(bytes32,address)", id, users[j % 4]));
            (, uint256 owed,) = abi.decode(out, (uint256, uint256, uint256));
            if (owed > 0) return (markets[j / 4], users[j % 4]);
        }
        return (m, who);
    }

    function data() internal returns (bytes memory d) {
        d = new bytes(next(3) == 0 ? next(70) : 0);
        for (uint256 i; i < d.length; ++i) {
            d[i] = bytes1(uint8(seed >> (i % 200)));
        }
    }

    function action() internal returns (bytes memory) {
        uint256 k = next(24);
        MarketParams memory m = market();
        (uint256 a, uint256 b) = sizes();
        address who = user();
        address to = user();
        if (who != address(0)) last = who;
        if (k < 4) return abi.encodeCall(IMorphoBase.supply, (m, a, b, who, data()));
        if (k < 7) {
            if (next(2) == 0) (a, b) = (0, all(m, who, 0));
            return abi.encodeCall(IMorphoBase.withdraw, (m, a, b, who, to));
        }
        if (k < 11) return abi.encodeCall(IMorphoBase.supplyCollateral, (m, a, who, data()));
        if (k < 13) {
            return abi.encodeCall(IMorphoBase.withdrawCollateral, (m, next(2) == 0 ? a / 8 : all(m, who, 2), who, to));
        }
        if (k < 17) {
            return
                abi.encodeCall(IMorphoBase.borrow, (m, next(2) == 0 ? a / 4 : a, b, next(2) == 0 ? users[0] : who, to));
        }
        if (k < 19) {
            if (next(3) != 0) (m, who) = debtor(m, who);
            if (next(2) == 0) (a, b) = (0, all(m, who, 1));
            return abi.encodeCall(IMorphoBase.repay, (m, a, b, who, data()));
        }
        if (k < 23) {
            if (next(6) != 0) (m, who) = debtor(m, who);
            (uint256 owed, uint256 held) = (exact(m, who, 1), exact(m, who, 2));
            // Around the price at which the debt goes bad.
            if (held > 0 && next(4) != 0) SCRIPT.setPrice(owed * 1e30 / held * (1 + next(200)) / 100 + next(2));
            uint256 how = next(4);
            if (how == 0) (a, b) = (0, all(m, who, 1));
            // All of the collateral, or all but the last unit.
            if (how == 1) (a, b) = (next(3) == 0 && held > 0 ? held - 1 : all(m, who, 2), 0);
            if (how == 2) (a, b) = (0, all(m, who, 1) / (1 + next(20)));
            return abi.encodeCall(IMorphoBase.liquidate, (m, who, a, b, data()));
        }
        k = next(11);
        if (k > 7) k = 1;
        if (k == 0) return abi.encodeCall(IMorphoBase.accrueInterest, (m));
        if (k == 1) return abi.encodeCall(IMorphoBase.flashLoan, (tokens[next(3)], a, data()));
        if (k < 6) return abi.encodeCall(IMorphoBase.setAuthorization, (to, next(4) != 0));
        if (k == 6) return abi.encodeCall(IMorphoBase.createMarket, (m));
        return abi.encodeCall(IMorphoBase.setFee, (m, next(0.26e18)));
    }

    function look() internal returns (bytes memory) {
        uint256 k = next(8);
        bytes32 id = keccak256(abi.encode(market()));
        if (k == 0) return abi.encodeWithSignature("market(bytes32)", id);
        if (k == 1) return abi.encodeWithSignature("position(bytes32,address)", id, user());
        if (k == 2) return abi.encodeWithSignature("idToMarketParams(bytes32)", id);
        if (k == 3) return abi.encodeCall(IMorphoBase.isAuthorized, (user(), user()));
        if (k == 4) return abi.encodeCall(IMorphoBase.nonce, (user()));
        if (k == 5) return abi.encodeCall(IMorphoBase.isLltvEnabled, (lltvs[next(4)]));
        if (k == 6) return abi.encodeCall(IMorphoBase.isIrmEnabled, (next(2) == 0 ? irm : address(this)));
        bytes32[] memory slots = new bytes32[](next(6));
        for (uint256 i; i < slots.length; ++i) {
            slots[i] = next(2) == 0 ? bytes32(next(10)) : keccak256(abi.encode(id, 3));
        }
        return abi.encodeCall(IMorphoBase.extSloads, (slots));
    }

    function administer() internal returns (bytes memory) {
        uint256 k = next(6);
        if (k == 0) return abi.encodeCall(IMorphoBase.setOwner, (next(3) == 0 ? address(this) : user()));
        if (k == 1) return abi.encodeCall(IMorphoBase.enableIrm, (next(2) == 0 ? irm : user()));
        if (k == 2) return abi.encodeCall(IMorphoBase.enableLltv, (next(2) == 0 ? 1e18 + next(3) - 1 : next(2e18)));
        if (k == 3) return abi.encodeCall(IMorphoBase.setFeeRecipient, (user()));
        uint256 fee = next(5) == 0 ? 0.25e18 + next(3) - 1 : next(0.25e18);
        return abi.encodeCall(IMorphoBase.setFee, (market(), fee));
    }

    /// Change, cut or extend a call.
    function damage(bytes memory input) internal returns (bytes memory) {
        uint256 k = next(4);
        if (k == 0) {
            uint256 length = next(input.length + 1);
            assembly {
                mstore(input, length)
            }
            return input;
        }
        if (k == 1) return bytes.concat(input, bytes32(next(1 << 255)));
        if (input.length < 36) return input;
        uint256 at = 4 + 32 * next((input.length - 4) / 32);
        uint256 x = k == 2 ? next(400) : (uint256(1) << next(256)) - next(2);
        assembly {
            let place := add(add(input, 32), at)
            mstore(place, add(mload(place), x))
        }
        return input;
    }

    function sign(address morpho, Authorization memory a, uint256 key) internal returns (bytes memory) {
        bytes32 domain = keccak256(
            abi.encode(keccak256("EIP712Domain(uint256 chainId,address verifyingContract)"), block.chainid, morpho)
        );
        bytes32 h = keccak256(
            abi.encode(
                keccak256(
                    "Authorization(address authorizer,address authorized,bool isAuthorized,uint256 nonce,uint256 deadline)"
                ),
                a
            )
        );
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", domain, h)));
        return abi.encodeCall(IMorphoBase.setAuthorizationWithSig, (a, Signature(v, r, s)));
    }

    function permit() internal {
        uint256 key = next(4) + 1;
        address holder = vm.addr(key);
        (, bytes memory out) = original.call(abi.encodeCall(IMorphoBase.nonce, (holder)));
        Authorization memory a =
            Authorization(holder, user(), next(2) == 0, abi.decode(out, (uint256)), time + next(20) * 100);
        uint256 k = next(12);
        if (k == 0) a.nonce += 1;
        if (k == 1) a.deadline = time - next(2);
        if (k == 2) key = key % 4 + 1;
        (bytes memory x, bytes memory y) = (sign(original, a, key), sign(ours, a, key));
        if (k == 3) {
            // No signature at all.
            uint256 at = 4 + 32 * (6 + next(2));
            assembly {
                mstore(add(add(x, 32), at), 0)
                mstore(add(add(y, 32), at), 0)
            }
        }
        pair(user(), x, y);
    }

    function plan() internal {
        bytes[] memory calls = new bytes[](next(3) == 0 ? 1 + next(3) : 0);
        for (uint256 i; i < calls.length; ++i) {
            calls[i] = action();
        }
        uint256 rate = next(20) == 0 ? next(1 << 255) >> next(255) : next(1e11);
        uint256 price = next(20) == 0 ? next(1 << 255) >> next(255) : next(4e36);
        // Prices fall, and debts go bad.
        if (next(3) == 0) price = 1e30 + next(5e35);
        // Most answers are as they should be.
        uint256 kind = next(1 << 255);
        kind = (kind & ~uint256(1)) | (calls.length > 0 ? 1 : 0);
        if (next(6) != 0) kind = (kind & 1) | ((next(2) == 0 ? 0 : 6) << 24);
        SCRIPT.set(rate, price, kind, calls, original, ours);
    }

    function quiet(uint256 rate, uint256 price) internal {
        SCRIPT.set(rate, price, 0, new bytes[](0), original, ours);
    }

    function history(uint256 steps) internal {
        quiet(1e9, 1e36);
        (, bytes memory out) = original.call(abi.encodeCall(IMorphoBase.owner, ()));
        address now_ = abi.decode(out, (address));
        if (now_ != address(this)) both(now_, abi.encodeCall(IMorphoBase.setOwner, (address(this))));
        both(address(this), abi.encodeCall(IMorphoBase.enableIrm, (irm)));
        if (next(8) != 0) both(address(this), abi.encodeCall(IMorphoBase.enableIrm, (address(0))));
        for (uint256 i; i < 4; ++i) {
            both(address(this), abi.encodeCall(IMorphoBase.enableLltv, (lltvs[i])));
        }
        if (next(8) != 0) both(address(this), abi.encodeCall(IMorphoBase.setFeeRecipient, (users[next(4)])));
        for (uint256 i; i < 3; ++i) {
            markets[i] = MarketParams(
                tokens[next(20) == 0 ? 2 : next(2)],
                tokens[next(20) == 0 ? 2 : next(2)],
                next(20) == 0 ? address(0x999) : oracle,
                next(4) == 0 ? address(0) : irm,
                lltvs[next(3) == 0 ? next(4) : 1 + next(2)]
            );
            both(address(this), abi.encodeCall(IMorphoBase.createMarket, (markets[i])));
            if (next(2) == 0) both(address(this), abi.encodeCall(IMorphoBase.setFee, (markets[i], next(0.25e18))));
            // Something to lend, and something to borrow against.
            both(users[1], abi.encodeCall(IMorphoBase.supply, (markets[i], 1e21, 0, users[1], "")));
            both(users[0], abi.encodeCall(IMorphoBase.supplyCollateral, (markets[i], 1e21, users[0], "")));
        }
        for (uint256 i; i < steps; ++i) {
            if (next(2) == 0) {
                time += next(6) == 0 ? next(400 days) : next(2 days);
                vm.warp(time);
            }
            plan();
            uint256 k = next(20);
            if (k == 0) {
                permit();
            } else if (k == 1) {
                both(next(4) == 0 ? user() : address(this), administer());
            } else if (k == 2) {
                both(user(), look());
            } else if (k == 3) {
                both(user(), damage(next(3) == 0 ? look() : action()));
            } else {
                bytes memory call = action();
                both(next(2) == 0 ? last : user(), call);
            }
        }
    }
}
