// SPDX-License-Identifier: BUSL-1.1
pragma solidity 0.8.26;

import {PoolManager} from "v4-core/PoolManager.sol";
import {TickMath} from "v4-core/libraries/TickMath.sol";

struct Log {
    bytes32[] topics;
    bytes data;
    address emitter;
}

interface Vm {
    function getCode(string calldata) external view returns (bytes memory);
    function readFile(string calldata) external view returns (string memory);
    function parseBytes(string calldata) external pure returns (bytes memory);
    function envString(string calldata) external view returns (string memory);
    function etch(address, bytes calldata) external;
    function deal(address, uint256) external;
    function record() external;
    function accesses(address) external returns (bytes32[] memory reads, bytes32[] memory writes);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function load(address, bytes32) external view returns (bytes32);
    function snapshotState() external returns (uint256);
    function revertToState(uint256) external returns (bool);
}

struct Key {
    address currency0;
    address currency1;
    uint24 fee;
    int24 spacing;
    address hooks;
}

/// Answers every call from the hash of what it is asked, mostly as a hook or a token should.
contract Hook {
    /// Take what the manager owes this contract.
    function collect(address manager, address token, uint256 amount) external returns (bool ok, bytes memory out) {
        return manager.call(abi.encodeWithSignature("take(address,address,uint256)", token, address(this), amount));
    }

    /// What it answers doesn't depend on who asks, so both managers get the same.
    fallback() external payable {
        uint256 r = uint256(keccak256(msg.data));
        bytes4 selector = msg.sig;
        if (r % 97 == 0) {
            assembly {
                mstore(0, r)
                revert(0, and(r, 31))
            }
        }
        if (r % 89 == 0) selector = bytes4(uint32(r >> 9));
        int256 first = int256(int128(int256(r >> 20) % 1000));
        int256 second = int256(int128(int256(r >> 60) % 1000));
        if (r % 7 == 0) first = 0;
        if (r % 83 == 0) first = int256(int128(int256(r >> 11)));
        uint256 delta = (uint256(first) << 128) | uint256(uint128(int128(second)));
        // `afterSwap` gives a single number.
        if (selector == 0xb47b2fb1) delta = uint256(second);
        uint256 fee = r % 3 == 0 ? 0x400000 | ((r >> 100) % 1100000) : (r >> 100) % 0x1000000;
        uint256 size = selector == 0x575e24b4 ? 96 : 64;
        if (r % 29 == 0) size = 32 * ((r >> 120) % 5) + ((r >> 130) % 3) * 31;
        bytes memory out = abi.encode(selector, delta, fee, r, r);
        assembly {
            return(add(out, 32), size)
        }
    }
}

/// A token without checks of who may move what.
contract Token {
    mapping(address => uint256) public balanceOf;
    uint256 public kind;

    function set(address who, uint256 amount) external {
        balanceOf[who] = amount;
    }

    function setKind(uint256 k) external {
        kind = k;
    }

    function transfer(address to, uint256 amount) external {
        balanceOf[msg.sender] -= amount;
        balanceOf[to] += amount;
        uint256 k = kind;
        assembly {
            mstore(0, gt(k, 0))
            // Nothing, `true`, `false` or too little.
            switch k
            case 0 { return(0, 0) }
            case 1 { return(0, 32) }
            case 2 {
                mstore(0, 0)
                return(0, 32)
            }
            default { return(0, 31) }
        }
    }

    function give(address to, uint256 amount) external {
        balanceOf[to] += amount;
    }
}

/// Foundry replaces the empty error of a contract that found no code at an address by a message of its own. It may
/// name an address from an earlier call, so it can do that for only one of the managers. Neither has this text in its
/// code. This takes the message away again.
function plain(bytes memory out) pure returns (bytes memory) {
    if (out.length < 96) return out;
    bytes32 text;
    assembly {
        text := mload(add(out, 96))
    }
    return bytes28(text) == bytes28("call to non-contract address") ? bytes("") : out;
}

/// Runs the same calls on either manager, and hashes what each gives.
contract Actor is Hook {
    bytes32 public trace;
    uint256 public works;
    uint256 public count;
    bytes[] public answers;
    bool[] public fine;

    receive() external payable {}

    function reset() external {
        delete trace;
        delete works;
        delete count;
        delete answers;
        delete fine;
    }

    function length() external view returns (uint256) {
        return answers.length;
    }

    function one(address manager, bytes memory call, uint256 value) public returns (bool ok, bytes memory out) {
        (ok, out) = manager.call{value: value}(call);
        if (!ok) out = plain(out);
        trace = keccak256(abi.encode(trace, ok, out));
        answers.push(out);
        fine.push(ok);
        ++count;
        if (ok) ++works;
    }

    bytes[] calls;
    uint256[] values;
    Token[2] tokens;
    bool settles;
    bool undoes;
    address hook;

    function plan(bytes[] calldata c, uint256[] calldata v, Token a, Token b, bool s, bool u, address h) external {
        undoes = u;
        hook = h;
        calls = c;
        values = v;
        tokens = [a, b];
        settles = s;
    }

    function run(address manager) external {
        (bool ok, bytes memory out) = manager.call(abi.encodeWithSignature("unlock(bytes)", bytes("some data here")));
        if (!ok) out = plain(out);
        trace = keccak256(abi.encode(trace, ok, out));
        answers.push(out);
        fine.push(ok);
        if (ok) ++works;
    }

    function owed(address manager, address who, address currency) internal returns (int256) {
        bytes32 slot = keccak256(abi.encode(who, currency));
        (, bytes memory out) = manager.call(abi.encodeWithSignature("exttload(bytes32)", slot));
        return abi.decode(out, (int256));
    }

    function unlockCallback(bytes calldata data) external returns (bytes memory) {
        for (uint256 i; i < calls.length; ++i) one(msg.sender, calls[i], values[i]);
        if (settles) {
            for (uint256 i; i < 2; ++i) {
                address token = address(tokens[i]);
                int256 debt = owed(msg.sender, address(this), token);
                if (debt < 0) {
                    one(msg.sender, abi.encodeWithSignature("sync(address)", token), 0);
                    tokens[i].give(msg.sender, uint256(-debt));
                    one(msg.sender, abi.encodeWithSignature("settle()"), 0);
                } else if (debt > 0) {
                    if (debt % 3 == 0) {
                        one(msg.sender, abi.encodeWithSignature("clear(address,uint256)", token, debt), 0);
                    } else {
                        one(msg.sender, abi.encodeWithSignature("take(address,address,uint256)", token, address(this), debt), 0);
                    }
                }
            }
        }
        if (settles && hook != address(0) && hook != address(this)) {
            for (uint256 i; i < 2; ++i) {
                address token = address(tokens[i]);
                int256 debt = owed(msg.sender, hook, token);
                if (debt < 0) {
                    one(msg.sender, abi.encodeWithSignature("sync(address)", token), 0);
                    tokens[i].give(msg.sender, uint256(-debt));
                    one(msg.sender, abi.encodeWithSignature("settleFor(address)", hook), 0);
                } else if (debt > 0) {
                    (bool ok, bytes memory out) = Hook(payable(hook)).collect(msg.sender, token, uint256(debt));
                    answers.push(plain(out));
                    fine.push(ok);
                }
            }
        }
        if (undoes) {
            // What happens in a call that fails is forgotten, unless it is in the reason.
            bytes memory all = abi.encode(answers, fine);
            assembly {
                revert(add(all, 32), mload(all))
            }
        }
        return data;
    }
}

/// Another contract that runs a manager's code on its own storage.
contract Proxy {
    address immutable code;

    constructor(address c) {
        code = c;
    }

    fallback() external payable {
        address to = code;
        assembly {
            calldatacopy(0, 0, calldatasize())
            let ok := delegatecall(gas(), to, 0, calldatasize(), 0, 0)
            returndatacopy(0, 0, returndatasize())
            switch ok
            case 0 { revert(0, returndatasize()) }
            default { return(0, returndatasize()) }
        }
    }
}

contract TwinTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant TOKEN0 = address(0x1000000000000000000000000000000000000001);
    address constant TOKEN1 = address(0x2000000000000000000000000000000000000002);

    address original;
    address ours;
    Actor actor;
    uint256 seed;

    event Different(uint256 step, bytes original, bytes ours);
    event Which(bytes call);

    function setUp() public {
        // Above this size, solc gets the offsets of the contracts inside this one wrong, without a word.
        require(address(this).code.length < 65536, "test too large");
        original = create(vm.getCode("PoolManager.sol:PoolManager"));
        ours = create(vm.parseBytes(vm.readFile(vm.envString("RUNTIME"))));
        actor = new Actor();
        vm.etch(TOKEN0, address(new Token()).code);
        vm.etch(TOKEN1, address(new Token()).code);
        vm.deal(address(actor), 1e30);
    }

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

    function some(uint256 most) internal returns (uint256) {
        return next(most) >> next(80);
    }

    // The state after each part.

    function compareLogs() internal {
        Log[] memory logs = vm.getRecordedLogs();
        uint256 n;
        bytes32 a;
        bytes32 b;
        for (uint256 i; i < logs.length; ++i) {
            bytes32 h = keccak256(abi.encode(logs[i].topics, logs[i].data));
            if (logs[i].emitter == original) (a, n) = (keccak256(abi.encode(a, h)), n + 1);
            if (logs[i].emitter == ours) b = keccak256(abi.encode(b, h));
        }
        require(a == b, "different logs");
    }

    function compareStorage() internal {
        (, bytes32[] memory a) = vm.accesses(original);
        (, bytes32[] memory b) = vm.accesses(ours);
        for (uint256 i; i < a.length; ++i) require(vm.load(original, a[i]) == vm.load(ours, a[i]), "different storage");
        for (uint256 i; i < b.length; ++i) require(vm.load(original, b[i]) == vm.load(ours, b[i]), "different storage");
    }

    /// The same call from this contract to both, outside of `unlock`.
    function both(bytes memory call, uint256 value) internal returns (bool, bytes memory) {
        vm.record();
        vm.recordLogs();
        vm.deal(address(this), 1e30);
        (bool ok, bytes memory out) = original.call{value: value}(call);
        (bool fine, bytes memory answer) = ours.call{value: value}(call);
        if (!ok) out = plain(out);
        if (!fine) answer = plain(answer);
        if (ok != fine || keccak256(out) != keccak256(answer)) {
            emit Which(call);
            emit Different(0, out, answer);
            require(false, "different answers");
        }
        compareLogs();
        compareStorage();
        return (ok, out);
    }

    function lock(bytes[] memory calls, uint256[] memory values, bool settles) internal {
        actor.plan(calls, values, Token(TOKEN0), Token(TOKEN1), settles, next(3) == 0, hook);
        vm.record();
        vm.recordLogs();
        actor.reset();
        actor.run(original);
        bytes32 trace = actor.trace();
        bytes[] memory answers = new bytes[](actor.length());
        bool[] memory fine = new bool[](answers.length);
        for (uint256 i; i < answers.length; ++i) (answers[i], fine[i]) = (actor.answers(i), actor.fine(i));
        for (uint256 i; i < answers.length; ++i) {
            tallies.push(i < calls.length ? Tally(bytes4(calls[i]), fine[i]) : Tally(bytes4(uint32(i + 1 == answers.length ? 1 : 0)), fine[i]));
        }
        uint256 count = actor.count();
        actor.reset();
        actor.run(ours);
        if (trace != actor.trace()) {
            for (uint256 i; i < answers.length && i < actor.length(); ++i) {
                if (keccak256(answers[i]) != keccak256(actor.answers(i)) || fine[i] != actor.fine(i)) {
                    if (i < calls.length) emit Which(calls[i]);
                    emit Different(i, answers[i], actor.answers(i));
                    break;
                }
            }
            require(false, "different answers");
        }
        require(count == actor.count(), "different counts");
        compareLogs();
        compareStorage();
    }

    // Random calls.

    function key(uint256 kind) internal returns (Key memory k) {
        k = Key(TOKEN0, TOKEN1, uint24(some(20000)), int24(int256(next(200))) + 1, address(0));
        if (kind % 4 == 1) k.currency0 = address(0);
        if (kind % 4 >= 2) {
            // Every set of permissions that the manager accepts, and some that it doesn't.
            uint256 flags = next(1 << 14);
            // Hooks that take part in swaps, for half of them.
            if (next(2) == 0) flags |= 0xcc;
            if (flags & 0x80 == 0) flags &= ~uint256(8);
            if (flags & 0x40 == 0) flags &= ~uint256(4);
            if (flags & 0x400 == 0) flags &= ~uint256(2);
            if (flags & 0x100 == 0) flags &= ~uint256(1);
            k.hooks = address(uint160(0xabcd << 100 | flags));
            vm.etch(k.hooks, type(Hook).runtimeCode);
            hook = k.hooks;
            if (next(5) == 0) {
                // The hooks aren't asked about what they do themselves.
                vm.etch(k.hooks, type(Actor).runtimeCode);
                actor = Actor(payable(k.hooks));
                vm.deal(k.hooks, 1e30);
            }
            if (next(2) == 0) k.fee = 0x800000;
        }
        if (next(20) == 0) k.fee = uint24(next(1 << 24));
    }

    function tick(Key memory k) internal returns (int24) {
        if (next(40) == 0) return int24(int256(next(1 << 24)) - (1 << 23));
        // Ticks beside the pool's price, where most rules change.
        if (next(4) == 0) return start + (int24(int256(next(3))) - 1) * k.spacing;
        int256 t = int256(next(next(5) == 0 ? 1774544 : 6000));
        t = next(5) == 0 ? t - 887272 : t - 3000;
        if (t > 887272) t = 887272;
        return next(30) == 0 ? int24(t) : int24(t / k.spacing * k.spacing);
    }

    address hook;

    /// The tick at which the pool starts, a multiple of the spacing in most runs.
    int24 start;

    function price() internal returns (uint160) {
        if (next(3) == 0) return TickMath.getSqrtPriceAtTick(start) + uint160(next(3)) - 1;
        if (next(12) == 0) return (next(2) == 0 ? TickMath.MIN_SQRT_PRICE : TickMath.MAX_SQRT_PRICE) + uint160(next(3)) - 1;
        if (next(30) == 0) return uint160(next(1 << 160));
        int256 t = next(6) == 0 ? int256(next(1774544)) - 887272 : int256(next(12000)) - 6000;
        return TickMath.getSqrtPriceAtTick(int24(t)) + uint160(next(1000));
    }

    function hookData() internal returns (bytes memory data) {
        data = new bytes(next(3) == 0 ? next(100) : 0);
        for (uint256 i; i < data.length; ++i) data[i] = bytes1(uint8(seed >> (i % 200)));
    }

    int24[8] lowers;
    int24[8] uppers;
    int256[8] sizes;
    uint256 ranges;

    function modify(Key memory k) internal returns (bytes memory) {
        int24 lower = tick(k);
        int24 upper = tick(k);
        if (lower > upper && next(20) != 0) (lower, upper) = (upper, lower);
        int256 size = int256(some(1e24));
        if (next(50) == 0) size = int256(next(type(uint256).max)) >> next(200);
        if (next(6) == 0 && k.spacing > 0) {
            // Beside the most that a tick may have, or half of it.
            int24 least = TickMath.MIN_TICK / k.spacing - (TickMath.MIN_TICK % k.spacing < 0 ? int24(1) : int24(0));
            uint256 most = type(uint128).max / uint24(TickMath.MAX_TICK / k.spacing - least + 1);
            size = int256(next(2) == 0 ? most + next(3) - 1 : most / 2 + next(2));
            if (next(2) == 0) upper = lower + k.spacing;
        }
        if (ranges > 0 && next(3) == 0) {
            // Something for a range that may have liquidity already.
            uint256 i = next(ranges < 8 ? ranges : 8);
            (lower, upper) = (lowers[i], uppers[i]);
            size = next(4) == 0 ? int256(0) : next(3) == 0 ? -sizes[i] : -int256(next(uint256(sizes[i] < 0 ? -sizes[i] : sizes[i]) + 1));
        } else {
            (lowers[ranges % 8], uppers[ranges % 8], sizes[ranges % 8]) = (lower, upper, size);
            ++ranges;
        }
        return abi.encodeWithSignature(
            "modifyLiquidity((address,address,uint24,int24,address),(int24,int24,int256,bytes32),bytes)",
            k, lower, upper, size, bytes32(next(20) == 0 ? next(4) : 0), hookData()
        );
    }

    function swap(Key memory k) internal returns (bytes memory) {
        bool way = next(2) == 0;
        uint160 limit = way ? TickMath.MIN_SQRT_PRICE + 1 : TickMath.MAX_SQRT_PRICE - 1;
        if (next(3) == 0) limit = price();
        int256 amount = int256(some(1e24)) * (next(2) == 0 ? int256(1) : int256(-1));
        if (next(50) == 0) amount = int256(next(type(uint256).max)) >> next(200);
        return abi.encodeWithSignature(
            "swap((address,address,uint24,int24,address),(bool,int256,uint160),bytes)", k, way, amount, limit, hookData()
        );
    }

    function other(Key memory k) internal returns (bytes memory, uint256) {
        uint256 kind = next(16);
        uint256 amount = next(20) == 0 ? next(type(uint256).max) >> next(255) : some(1e20);
        address token = next(8) == 0 ? address(0) : next(2) == 0 ? TOKEN0 : TOKEN1;
        address who = next(2) == 0 ? address(actor) : address(uint160(next(4)));
        if (kind < 4) {
            return (abi.encodeWithSignature(
                "donate((address,address,uint24,int24,address),uint256,uint256,bytes)", k, some(1e22), some(1e22), hookData()
            ), 0);
        }
        if (kind == 4) return (abi.encodeWithSignature("sync(address)", token), 0);
        if (kind == 5) return (abi.encodeWithSignature("settle()"), next(3) == 0 ? some(1e18) : 0);
        if (kind == 6) return (abi.encodeWithSignature("settleFor(address)", who), next(3) == 0 ? some(1e18) : 0);
        if (kind == 7) return (abi.encodeWithSignature("take(address,address,uint256)", token, who, amount), 0);
        uint256 id = uint160(token) | (next(3) == 0 ? next(1 << 90) << 160 : 0);
        if (kind == 8) return (abi.encodeWithSignature("mint(address,uint256,uint256)", who, id, amount), 0);
        if (kind == 9) return (abi.encodeWithSignature("burn(address,uint256,uint256)", who, id, amount), 0);
        if (kind == 10) return (abi.encodeWithSignature("clear(address,uint256)", token, amount), 0);
        if (kind == 11) return (abi.encodeWithSignature("unlock(bytes)", hookData()), 0);
        if (kind == 12) return (abi.encodeWithSignature("exttload(bytes32)", keccak256(abi.encode(who, token))), 0);
        if (kind == 13) return (abi.encodeWithSignature("transfer(address,uint256,uint256)", who, id, amount), 0);
        if (kind == 14) return (abi.encodeWithSignature("settle()"), 0);
        return (abi.encodeWithSignature(
            "updateDynamicLPFee((address,address,uint24,int24,address),uint24)", k, uint24(next(1100000))
        ), 0);
    }

    /// Several transactions on one pool.
    /// forge-config: default.fuzz.runs = 2000
    function testFuzzPool(uint256 s) public {
        seed = s;
        Key memory k = key(next(4));
        start = int24(int256(next(4000)) - 2000) / k.spacing * k.spacing;
        if (next(8) == 0) (original, ours) = (address(new Proxy(original)), address(new Proxy(ours)));
        Token(TOKEN0).setKind(next(9) == 0 ? 2 + next(2) : next(2));
        Token(TOKEN0).set(original, 1e30);
        Token(TOKEN0).set(ours, 1e30);
        Token(TOKEN1).set(original, 1e30);
        Token(TOKEN1).set(ours, 1e30);
        vm.deal(original, 1e30);
        vm.deal(ours, 1e30);
        both(
            abi.encodeWithSignature("initialize((address,address,uint24,int24,address),uint160)", k, price()), 0
        );
        if (next(3) == 0) {
            both(abi.encodeWithSignature("setProtocolFeeController(address)", address(this)), 0);
            uint24 fee = uint24(next(1100) | (next(1100) << 12));
            both(abi.encodeWithSignature("setProtocolFee((address,address,uint24,int24,address),uint24)", k, fee), 0);
        }
        for (uint256 round; round < 4; ++round) {
            uint256 n = 1 + next(6);
            bytes[] memory calls = new bytes[](n);
            uint256[] memory values = new uint256[](n);
            for (uint256 i; i < n; ++i) {
                uint256 kind = next(10);
                if (round == 0 && i < 2 || kind < 3) calls[i] = modify(k);
                else if (kind < 7) calls[i] = swap(k);
                else (calls[i], values[i]) = other(k);
                if (next(25) == 0 && calls[i].length >= 164) {
                    // A bit just above a number of 24 bits or an address.
                    uint256 at = 4 + 32 * next(5) + (next(2) == 0 ? 28 : 11);
                    calls[i][at] = bytes1(uint8(calls[i][at]) ^ 1);
                } else if (next(25) == 0) {
                    uint256 at = next(calls[i].length);
                    calls[i][at] = bytes1(uint8(calls[i][at]) ^ uint8(1 << next(8)));
                }
            }
            lock(calls, values, next(5) != 0);
        }
        if (next(2) == 0) {
            address token = next(2) == 0 ? k.currency0 : k.currency1;
            both(abi.encodeWithSignature("protocolFeesAccrued(address)", token), 0);
            both(abi.encodeWithSignature("collectProtocolFees(address,address,uint256)", address(1), token, some(3)), 0);
        }
    }

    /// Functions that need no pool, and input that no compiler writes.
    /// forge-config: default.fuzz.runs = 4000
    function testFuzzInput(uint256 s) public {
        seed = s;
        string[34] memory names = [
            "unlock(bytes)", "initialize((address,address,uint24,int24,address),uint160)",
            "modifyLiquidity((address,address,uint24,int24,address),(int24,int24,int256,bytes32),bytes)",
            "swap((address,address,uint24,int24,address),(bool,int256,uint160),bytes)",
            "donate((address,address,uint24,int24,address),uint256,uint256,bytes)", "sync(address)",
            "take(address,address,uint256)", "settle()", "settleFor(address)", "clear(address,uint256)",
            "mint(address,uint256,uint256)", "burn(address,uint256,uint256)",
            "updateDynamicLPFee((address,address,uint24,int24,address),uint24)", "protocolFeesAccrued(address)",
            "setProtocolFee((address,address,uint24,int24,address),uint24)", "setProtocolFeeController(address)",
            "collectProtocolFees(address,address,uint256)", "protocolFeeController()", "owner()",
            "transferOwnership(address)", "isOperator(address,address)", "balanceOf(address,uint256)",
            "allowance(address,address,uint256)", "transfer(address,uint256,uint256)",
            "transferFrom(address,address,uint256,uint256)", "approve(address,uint256,uint256)",
            "setOperator(address,bool)", "supportsInterface(bytes4)", "extsload(bytes32)", "extsload(bytes32,uint256)",
            "extsload(bytes32[])", "exttload(bytes32)", "exttload(bytes32[])", "nothing()"
        ];
        for (uint256 i; i < 12; ++i) {
            bytes memory data = abi.encodePacked(bytes4(keccak256(bytes(names[next(34)]))));
            uint256 n = next(14);
            for (uint256 j; j < n; ++j) {
                uint256 kind = next(12);
                uint256 word = next(3);
                if (kind == 0) word = next(type(uint256).max) >> next(256);
                if (kind == 1) word = uint256(-int256(next(300)));
                if (kind == 2) word = uint160(address(this));
                if (kind == 3) word = 32 * next(16);
                if (kind == 4) word = next(500);
                if (kind == 5) word = uint160(TOKEN0);
                if (kind == 6) word = uint256(0x01ffc9a7) << 224;
                data = abi.encodePacked(data, word);
            }
            if (next(6) == 0) {
                uint256 cut = next(data.length + 1);
                assembly {
                    mstore(data, cut)
                }
            }
            if (bytes4(data) == 0x35fd631a && data.length > 67) {
                // The original writes as many words as it is asked for, whatever that costs.
                uint256 many = next(20);
                assembly {
                    mstore(add(data, 68), many)
                }
            }
            both(data, next(9) == 0 ? next(5) : 0);
        }
    }

    function who() internal returns (address) {
        uint256 kind = next(4);
        return kind == 0 ? address(actor) : kind == 1 ? address(this) : address(uint160(kind));
    }

    /// The manager's own tokens, moved by two accounts.
    /// forge-config: default.fuzz.runs = 2000
    function testFuzzClaims(uint256 s) public {
        seed = s;
        for (uint256 round; round < 8; ++round) {
            uint256 n = 1 + next(5);
            bytes[] memory calls = new bytes[](n);
            for (uint256 i; i < n; ++i) {
                uint256 kind = next(8);
                uint256 id = uint160(next(2) == 0 ? TOKEN0 : TOKEN1);
                uint256 amount = next(6) == 0 ? type(uint256).max - next(2) : next(100);
                if (kind < 2) calls[i] = abi.encodeWithSignature("mint(address,uint256,uint256)", who(), id, amount);
                if (kind == 2) calls[i] = abi.encodeWithSignature("burn(address,uint256,uint256)", who(), id, amount);
                if (kind == 3) calls[i] = abi.encodeWithSignature("transfer(address,uint256,uint256)", who(), id, amount);
                if (kind == 4) {
                    calls[i] = abi.encodeWithSignature("transferFrom(address,address,uint256,uint256)", who(), who(), id, amount);
                }
                if (kind == 5) {
                    if (next(2) == 0) amount = type(uint256).max;
                    calls[i] = abi.encodeWithSignature("approve(address,uint256,uint256)", who(), id, amount);
                }
                if (kind == 6) calls[i] = abi.encodeWithSignature("setOperator(address,bool)", who(), next(3) == 0);
                if (kind == 7) calls[i] = abi.encodeWithSignature("balanceOf(address,uint256)", who(), id);
            }
            if (next(2) == 0) lock(calls, new uint256[](n), true);
            else for (uint256 i; i < n; ++i) both(calls[i], 0);
        }
    }

    /// How often each kind of call works, to see that the other tests test something.
    function testRates() public {
        for (uint256 s = 1; s <= 150; ++s) {
            uint256 mark = vm.snapshotState();
            this.testFuzzPool(s);
            Tally[] memory found = tallies;
            vm.revertToState(mark);
            for (uint256 i; i < found.length; ++i) {
                if (found[i].worked) ++works[found[i].call];
                if (++all[found[i].call] == 1) kinds.push(found[i].call);
            }
        }
        for (uint256 i; i < kinds.length; ++i) emit Rate(kinds[i], works[kinds[i]], all[kinds[i]]);
    }

    struct Tally {
        bytes4 call;
        bool worked;
    }

    Tally[] tallies;
    bytes4[] kinds;
    mapping(bytes4 => uint256) works;
    mapping(bytes4 => uint256) all;

    event Rate(bytes4 call, uint256 works, uint256 all);

    function unlockCallback(bytes calldata data) external returns (bytes memory) {
        // Shapes that Solidity's decoder takes or refuses.
        uint256 r = uint256(keccak256(data));
        if (r % 3 == 0) return data;
        bytes memory out = abi.encode(r % 5 == 0 ? r : (r >> 9) % 100, (r >> 20) % 80, r, r, r);
        uint256 size = (r >> 40) % 161;
        assembly {
            return(add(out, 32), size)
        }
    }

    receive() external payable {}
}
