// SPDX-License-Identifier: GPL-3.0-or-later
pragma solidity ^0.8.19;

import {Base, Course, Peer, SCRIPT, Script, Token, plain} from "./Base.sol";

interface IPool {
    function factory() external view returns (address);
    function token0() external view returns (address);
    function token1() external view returns (address);
    function fee() external view returns (uint24);
    function tickSpacing() external view returns (int24);
    function maxLiquidityPerTick() external view returns (uint128);
    function slot0() external view returns (uint160, int24, uint16, uint16, uint16, uint8, bool);
    function feeGrowthGlobal0X128() external view returns (uint256);
    function feeGrowthGlobal1X128() external view returns (uint256);
    function protocolFees() external view returns (uint128, uint128);
    function liquidity() external view returns (uint128);
    function ticks(int24) external view returns (uint128, int128, uint256, uint256, int56, uint160, uint32, bool);
    function tickBitmap(int16) external view returns (uint256);
    function positions(bytes32) external view returns (uint128, uint256, uint256, uint128, uint128);
    function observations(uint256) external view returns (uint32, int56, uint160, bool);
    function observe(uint32[] calldata) external view returns (int56[] memory, uint160[] memory);
    function snapshotCumulativesInside(int24, int24) external view returns (int56, uint160, uint32);
    function initialize(uint160) external;
    function mint(address, int24, int24, uint128, bytes calldata) external returns (uint256, uint256);
    function collect(address, int24, int24, uint128, uint128) external returns (uint128, uint128);
    function burn(int24, int24, uint128) external returns (uint256, uint256);
    function swap(address, bool, int256, uint160, bytes calldata) external returns (int256, int256);
    function flash(address, uint256, uint256, bytes calldata) external;
    function increaseObservationCardinalityNext(uint16) external;
    function setFeeProtocol(uint8, uint8) external;
    function collectProtocol(address, uint128, uint128) external returns (uint128, uint128);
}

interface ICallbacks {
    function uniswapV3MintCallback(uint256, uint256, bytes calldata) external;
    function uniswapV3SwapCallback(int256, int256, bytes calldata) external;
    function uniswapV3FlashCallback(uint256, uint256, bytes calldata) external;
}

/// What the users pay with, at a fixed address, and what they borrowed.
contract Purse {
    Token[2] public tokens;
    uint256[2] public lent;

    function set(Token a, Token b) external {
        tokens = [a, b];
    }

    function lend(uint256 a, uint256 b) external {
        lent = [a, b];
    }

    function pay(address to, uint256 a, uint256 b) external {
        if (a > 0) tokens[0].give(to, a);
        if (b > 0) tokens[1].give(to, b);
    }
}

Purse constant PURSE = Purse(address(0x9a45e));

/// Someone who pays when the pool calls them, but not always enough.
contract User is Peer {
    fallback() external payable {
        uint256 kind = heard();
        (uint256 a, uint256 b) = abi.decode(msg.data[4:], (uint256, uint256));
        unchecked {
            if (msg.sig == ICallbacks.uniswapV3SwapCallback.selector) {
                if (int256(a) < 0) a = 0;
                if (int256(b) < 0) b = 0;
            } else if (msg.sig == ICallbacks.uniswapV3FlashCallback.selector) {
                (a, b) = (a + PURSE.lent(0), b + PURSE.lent(1));
            }
            uint256 k = (kind >> 48) % 16;
            if (k == 1 && a > 0) --a;
            if (k == 2 && b > 0) --b;
            if (k == 3) (a, b) = (0, 0);
            if (k == 4) a += kind >> 200;
            if (k == 5) b += kind >> 200;
        }
        PURSE.pay(msg.sender, a, b);
        answer(kind >> 40, 1);
    }
}

/// Runs another contract's code as its own.
contract Copy {
    address immutable original;

    constructor(address a) {
        original = a;
    }

    fallback() external payable {
        (bool ok, bytes memory out) = original.delegatecall(msg.data);
        assembly {
            if iszero(ok) { revert(add(out, 32), mload(out)) }
            return(add(out, 32), mload(out))
        }
    }
}

contract PoolTest is Base {
    uint160 constant LOW = 4295128739;
    uint160 constant HIGH = 1461446703485210103287273052203988822378723970342;

    struct Range {
        address owner;
        int24 lower;
        int24 upper;
    }

    IPool pool;
    address copy;
    address[4] users;
    Token[2] tokens;
    Range[] ranges;
    address owner_;
    uint256 ownerKind;
    uint24 rate_;
    int24 spacing;
    bool wide;

    /// What the pool asks for while it is made.
    function parameters() external view returns (address, address, address, uint24, int24) {
        return (address(this), address(tokens[0]), address(tokens[1]), rate_, spacing);
    }

    /// The pool asks its factory, which is this too.
    function owner() external view returns (address) {
        (address to, uint256 k) = (owner_, ownerKind);
        assembly {
            mstore(0, to)
            switch k
            case 1 { revert(0, 32) }
            case 2 { return(0, 31) }
            case 3 { mstore(0, or(to, shl(200, 1))) }
            return(0, 32)
        }
    }

    function call(Course memory c, address from, address to, bytes memory input) internal returns (bool ok) {
        bytes memory out;
        vm.record();
        vm.recordLogs();
        vm.prank(from);
        (ok, out) = to.call{gas: 3_000_000_000}(input);
        bytes4 selector = bytes4(input);
        ++tries[selector];
        if (ok) ++works[selector];
        uint256 i = c.count++;
        c.calls[i] = input;
        c.answers[i] = abi.encode(ok, plain(out));
        c.traces[i] = SCRIPT.trace();
        c.logs[i] = logged(to);
        c.stores[i] = stored(to);
    }

    function call(Course memory c, address from, bytes memory input) internal returns (bool) {
        return call(c, from, address(pool), input);
    }

    function user() internal returns (address) {
        uint256 k = next(40);
        if (k == 0) return address(0);
        if (k == 1) return address(tokens[next(2)]);
        if (k == 2) return address(pool);
        return users[k < 5 ? 3 : next(3)];
    }

    function data() internal returns (bytes memory d) {
        d = new bytes(next(3) == 0 ? next(70) : 0);
        for (uint256 i; i < d.length; ++i) d[i] = bytes1(uint8(seed >> (i % 200)));
    }

    function now_() internal view returns (uint160 price, int24 tick) {
        (price, tick,,,,,) = pool.slot0();
    }

    /// Two ends near the price, or anywhere.
    function ends() internal returns (int24 lower, int24 upper) {
        (, int24 tick) = now_();
        int24 most = 887272 / spacing * spacing;
        uint256 k = next(24);
        if (k == 0) return (-most, most);
        if (k == 1) return (int24(int256(next(1 << 24))), int24(int256(next(1 << 24))));
        if (k == 2) return (tick, tick + spacing);
        if (k == 3) return (-most - spacing, most);
        if (k == 4) return (-most, most + spacing);
        int24 at = tick / spacing;
        int24 wide = k < 8 ? int24(300) : int24(8);
        lower = (at - int24(int256(next(uint24(wide)))) + (k % 3 == 0 ? wide / 2 : int24(0))) * spacing;
        upper = lower + int24(int256(next(uint24(wide))) + (k == 5 ? int256(0) : int256(1))) * spacing;
        if (lower < -most && next(8) != 0) lower = -most;
        if (upper > most && next(8) != 0) upper = most;
    }

    function amount() internal returns (uint128) {
        uint256 k = next(40);
        if (k == 0) return uint128(next(1 << 128));
        if (k == 1) return pool.maxLiquidityPerTick() - uint128(next(2));
        if (k == 2) return uint128(1) << 127;
        if (k == 3) return 0;
        if (k < 8) return uint128(next(1000));
        return uint128(next(1e24) >> next(40));
    }

    function some() internal returns (Range memory r) {
        if (ranges.length > 0 && next(10) != 0) return ranges[next(ranges.length)];
        (r.lower, r.upper) = ends();
        r.owner = user();
    }

    function held(Range memory r) internal view returns (uint128 liquidity) {
        (liquidity,,,,) = pool.positions(keccak256(abi.encodePacked(r.owner, r.lower, r.upper)));
    }

    /// A price between the present one and an end, mostly not far away.
    function limit(bool down) internal returns (uint160) {
        (uint160 price,) = now_();
        uint256 k = next(16);
        if (k == 0) return uint160(next(1 << 160));
        if (k == 1) return down ? LOW : HIGH;
        if (k == 2) return price;
        if (k < 6) return down ? LOW + 1 : HIGH - 1;
        uint256 x = price / (2 + next(200));
        if (down) return price - x > LOW ? uint160(price - x) : LOW + 1;
        return price + x < HIGH ? uint160(price + x) : HIGH - 1;
    }

    function swap() internal returns (bytes memory) {
        bool down = next(2) == 0;
        uint256 k = next(30);
        uint256 x = next(1e24) >> next(60);
        int256 wanted = k == 0 ? int256(next(type(uint256).max)) : k == 1 ? type(int256).min : k == 2 ? int256(0) : int256(x);
        if (next(3) == 0 && k > 1) wanted = -wanted;
        return abi.encodeCall(IPool.swap, (user(), down, wanted, limit(down), data()));
    }

    function agos() internal returns (uint32[] memory out) {
        out = new uint32[](next(5));
        (,, uint16 index,,,,) = pool.slot0();
        (uint32 last,,,) = pool.observations(index);
        for (uint256 i; i < out.length; ++i) {
            uint256 k = next(8);
            (uint32 at,,,) = pool.observations(next(uint256(index) + 3));
            unchecked {
                if (k == 0) out[i] = 0;
                else if (k == 1) out[i] = uint32(next(1 << 32));
                else if (k == 2) out[i] = uint32(block.timestamp) - last;
                else if (k < 6) out[i] = uint32(block.timestamp) - at - uint32(next(4)) + 1;
                else out[i] = uint32(next(3 days));
            }
        }
    }

    function fees() internal returns (uint8, uint8) {
        uint256 k = next(5);
        return (uint8(k == 0 ? next(256) : k == 1 ? 0 : 4 + next(7)), uint8(next(4) == 0 ? next(12) : 4 + next(7)));
    }

    function action() internal returns (bytes memory) {
        uint256 k = next(24);
        Range memory r = some();
        if (k < 3) return abi.encodeCall(IPool.mint, (user(), r.lower, r.upper, amount(), data()));
        if (k < 6) return abi.encodeCall(IPool.burn, (r.lower, r.upper, amount()));
        if (k < 8) return abi.encodeCall(IPool.collect, (user(), r.lower, r.upper, amount(), amount()));
        if (k < 11) return swap();
        if (k == 11) return abi.encodeCall(IPool.flash, (user(), next(1e20), next(1e20), data()));
        if (k == 12) return abi.encodeCall(IPool.increaseObservationCardinalityNext, (uint16(next(40))));
        if (k == 13) {
            (uint8 a, uint8 b) = fees();
            return abi.encodeCall(IPool.setFeeProtocol, (a, b));
        }
        if (k == 14) return abi.encodeCall(IPool.collectProtocol, (user(), amount(), amount()));
        if (k == 15) return abi.encodeCall(IPool.initialize, (limit(true)));
        return look();
    }

    function look() internal returns (bytes memory) {
        uint256 k = next(24);
        Range memory r = some();
        if (k == 0) return abi.encodeCall(IPool.factory, ());
        if (k == 1) return abi.encodeCall(IPool.token0, ());
        if (k == 2) return abi.encodeCall(IPool.token1, ());
        if (k == 3) return abi.encodeCall(IPool.fee, ());
        if (k == 4) return abi.encodeCall(IPool.tickSpacing, ());
        if (k == 5) return abi.encodeCall(IPool.maxLiquidityPerTick, ());
        if (k == 6) return abi.encodeCall(IPool.slot0, ());
        if (k == 7) return abi.encodeCall(IPool.feeGrowthGlobal0X128, ());
        if (k == 8) return abi.encodeCall(IPool.feeGrowthGlobal1X128, ());
        if (k == 9) return abi.encodeCall(IPool.protocolFees, ());
        if (k == 10) return abi.encodeCall(IPool.liquidity, ());
        if (k == 11) return abi.encodeCall(IPool.ticks, (next(2) == 0 ? r.lower : r.upper));
        if (k == 12) return abi.encodeCall(IPool.tickBitmap, (int16((r.lower / spacing) >> 8)));
        if (k == 13) return abi.encodeCall(IPool.positions, (keccak256(abi.encodePacked(r.owner, r.lower, r.upper))));
        if (k == 14) return abi.encodeCall(IPool.observations, (next(4) == 0 ? 65533 + next(4) : next(8)));
        if (k < 19) return abi.encodeCall(IPool.observe, (agos()));
        return abi.encodeCall(IPool.snapshotCumulativesInside, (r.lower, r.upper));
    }

    function plan() internal {
        bytes[] memory calls = new bytes[](next(4) == 0 ? 1 + next(3) : 0);
        for (uint256 i; i < calls.length; ++i) calls[i] = next(2) == 0 ? look() : action();
        uint256 kind = next(1 << 255) & ~uint256(1);
        // Mostly everybody does as they should.
        uint256 k = next(8);
        if (k > 2) kind = (next(2) == 0 ? 0 : 6) << 24;
        if (k == 2) kind = (6 << 24) | (next(8) << 48) | (next(1e20) << 200);
        SCRIPT.set(kind | (calls.length > 0 ? 1 : 0), calls, address(0), 0);
        ownerKind = next(30);
        if (next(8) == 0) owner_ = user();
    }

    function setUp_(bytes memory code) internal returns (Course memory c) {
        c = empty();
        vm.etch(address(SCRIPT), type(Script).runtimeCode);
        vm.etch(address(PURSE), type(Purse).runtimeCode);
        time = 1_600_000_000;
        // Times are kept with 32 bits, which run out in 2106.
        if (next(6) == 0) time = 2 ** 32 - next(3 days);
        vm.warp(time);
        for (uint256 i; i < 4; ++i) {
            users[i] = vm.addr(i + 1);
            // The last user has no code.
            if (i < 3) vm.etch(users[i], type(User).runtimeCode);
        }
        tokens = [new Token(), new Token()];
        PURSE.set(tokens[0], tokens[1]);
        owner_ = users[0];
        uint256 k = next(8);
        (rate_, spacing) = k < 3 ? (3000, int24(60)) : k == 3 ? (500, int24(10)) : k == 4 ? (10000, int24(200)) : k == 5 ? (100, int24(1)) : (uint24(next(1e6)), int24(int256(1 + next(16383))));
        wide = next(6) == 0;
        if (wide) (rate_, spacing) = (uint24(next(1e5)), 16383);
        vm.record();
        pool = IPool(create(code));
        copy = address(new Copy(address(pool)));
        c.stores[ROOM] = stored(address(pool));
    }

    function history(bytes memory code, uint256 steps) internal returns (Course memory c) {
        c = setUp_(code);
        if (next(8) == 0) call(c, users[0], action_());
        uint256 k = next(8);
        uint160 price = k == 0
            ? LOW + uint160(next(1e9))
            : k == 1 ? HIGH - 1 - uint160(next(1 << 120)) : k == 2 ? uint160(LOW + next(1 << 130)) : uint160((1 << 96) + next(1 << 97));
        if (wide) price = (1 << 80) + (uint160(next(1 << 159)) >> next(70));
        call(c, users[0], abi.encodeCall(IPool.initialize, (price)));
        SCRIPT.set(0, new bytes[](0), address(0), 0);
        if (wide) edge(c);
        for (uint256 i; i < 3; ++i) add(c);
        for (uint256 i; i < steps; ++i) step(c);
    }

    /// A lot of liquidity for all prices, and a payment whose product with the price is just below 2^256 or above. The
    /// sum of that and the liquidity doesn't fit in a word. That takes a payment that doesn't reach the next tick, so
    /// the next tick has to be far away.
    function edge(Course memory c) internal {
        int24 most = 887272 / spacing * spacing;
        uint128 much = pool.maxLiquidityPerTick() - uint128(next(1e9));
        if (call(c, users[0], abi.encodeCall(IPool.mint, (users[0], -most, most, much, "")))) {
            ranges.push(Range(users[0], -most, most));
        }
        (uint160 price,) = now_();
        uint256 x = type(uint256).max / price + next(3) - 1;
        x = (x * 1e6 + 1e6 - rate_ - 1) / (1e6 - rate_);
        call(c, users[1], abi.encodeCall(IPool.swap, (users[1], true, int256(x), LOW + 1, "")));
    }

    /// Something to do with a pool that has no price yet.
    function action_() internal returns (bytes memory) {
        uint256 k = next(5);
        if (k == 0) return abi.encodeCall(IPool.mint, (users[0], -60, 60, 5, ""));
        if (k == 1) return abi.encodeCall(IPool.observe, (new uint32[](1)));
        if (k == 2) return abi.encodeCall(IPool.increaseObservationCardinalityNext, (5));
        if (k == 3) return abi.encodeCall(IPool.initialize, (next(2) == 0 ? LOW - 1 : HIGH));
        return abi.encodeCall(IPool.swap, (users[0], true, 5, LOW + 1, ""));
    }

    function add(Course memory c) internal {
        (int24 lower, int24 upper) = ends();
        address who = users[next(3)];
        if (call(c, users[next(3)], abi.encodeCall(IPool.mint, (who, lower, upper, amount(), data())))) {
            ranges.push(Range(who, lower, upper));
        }
    }

    function part(uint256 most) internal returns (uint128) {
        uint256 k = next(12);
        if (k == 0) return uint128(most + 1);
        return uint128(k < 5 || most == 0 ? most : next(most));
    }

    /// All of this is refused, unless it doesn't depend on whose code it is.
    function delegated(Course memory c) internal {
        call(c, users[0], copy, abi.encodeCall(IPool.initialize, (uint160(1 << 96))));
        call(c, users[0], copy, action());
        call(c, users[0], copy, abi.encodeCall(IPool.swap, (users[0], true, 0, LOW + 1, "")));
        call(c, users[0], copy, look());
    }

    function step(Course memory c) internal {
        if (next(2) == 0) {
            time += next(30) == 0 ? next(2 ** 33) : next(1 days);
            vm.warp(time);
        }
        plan();
        uint256 k = next(26);
        Range memory r = some();
        if (next(60) == 0) return delegated(c);
        if (k < 4) {
            add(c);
        } else if (k < 7) {
            call(c, r.owner, abi.encodeCall(IPool.burn, (r.lower, r.upper, next(4) == 0 ? 0 : part(held(r)))));
        } else if (k < 9) {
            uint128 a = next(3) == 0 ? amount() : type(uint128).max;
            call(c, r.owner, abi.encodeCall(IPool.collect, (user(), r.lower, r.upper, a, next(3) == 0 ? 0 : a)));
        } else if (k < 16) {
            call(c, users[next(3)], swap());
        } else if (k == 16) {
            (uint256 a, uint256 b) = (tokens[0].held(address(pool)), tokens[1].held(address(pool)));
            (a, b) = (next(4) == 0 ? 0 : a / (1 + next(9)), next(4) == 0 ? 0 : b / (1 + next(9)) + next(2));
            PURSE.lend(a, b);
            call(c, users[next(3)], abi.encodeCall(IPool.flash, (user(), a, b, data())));
        } else if (k == 17) {
            call(c, user(), abi.encodeCall(IPool.increaseObservationCardinalityNext, (uint16(next(next(8) == 0 ? 200 : 12)))));
        } else if (k == 18) {
            (uint8 a, uint8 b) = fees();
            call(c, next(5) == 0 ? user() : owner_, abi.encodeCall(IPool.setFeeProtocol, (a, b)));
        } else if (k == 19) {
            (uint128 a, uint128 b) = pool.protocolFees();
            call(c, next(5) == 0 ? user() : owner_, abi.encodeCall(IPool.collectProtocol, (user(), part(a), part(b))));
        } else if (k < 23) {
            call(c, user(), look());
        } else if (k == 23) {
            call(c, user(), damage(action()));
        } else {
            call(c, users[next(3)], action());
        }
        // Some amounts are so large that nothing works afterwards.
        for (uint256 i; i < 2; ++i) if (tokens[i].held(address(pool)) >> 200 != 0) tokens[i].put(address(pool), 1 << 200);
    }

    function testFuzzSame(uint256 s) public {
        seed = s;
        uint256 before = vm.snapshotState();
        Course memory a = history(vm.getCode("OriginalPool.json"), STEPS);
        vm.revertToState(before);
        same(a, history(vm.getCode("IUniswapV3Pool.json"), STEPS));
    }

    /// The tick of any price, and with it the price of that tick and the next.
    function testFuzzPrice(uint256 s) public {
        seed = s;
        (rate_, spacing) = (3000, 60);
        address a = create(vm.getCode("OriginalPool.json"));
        address b = create(vm.getCode("IUniswapV3Pool.json"));
        for (uint256 i; i < 50; ++i) {
            uint160 price = uint160(next(HIGH) >> next(160)) + (next(9) == 0 ? 0 : LOW);
            uint256 before = vm.snapshotState();
            (bool x, bytes memory p) = a.call(abi.encodeCall(IPool.initialize, (price)));
            (bool y, bytes memory q) = b.call(abi.encodeCall(IPool.initialize, (price)));
            require(x == y && keccak256(p) == keccak256(q), "different answers");
            require(vm.load(a, 0) == vm.load(b, 0), "different storage");
            vm.revertToState(before);
            seed = uint256(keccak256(abi.encode(s, i)));
        }
    }

    /// How often calls succeed. Two versions that refuse everything are alike too.
    function testRate() public {
        for (uint256 i; i < 60; ++i) {
            seed = i;
            delete ranges;
            history(vm.getCode("IUniswapV3Pool.json"), STEPS);
        }
        rate("mint", IPool.mint.selector);
        rate("burn", IPool.burn.selector);
        rate("collect", IPool.collect.selector);
        rate("swap", IPool.swap.selector);
        rate("flash", IPool.flash.selector);
        rate("increase", IPool.increaseObservationCardinalityNext.selector);
        rate("setFeeProtocol", IPool.setFeeProtocol.selector);
        rate("collectProtocol", IPool.collectProtocol.selector);
        rate("observe", IPool.observe.selector);
        rate("snapshot", IPool.snapshotCumulativesInside.selector);
        for (uint256 i; i < enough.length; ++i) require(enough[i], "too few succeed");
    }
}

interface IFactory {
    function owner() external view returns (address);
    function feeAmountTickSpacing(uint24) external view returns (int24);
    function getPool(address, address, uint24) external view returns (address);
    function parameters() external view returns (address, address, address, uint24, int24);
    function createPool(address, address, uint24) external returns (address);
    function setOwner(address) external;
    function enableFeeAmount(uint24, int24) external;
}

contract FactoryTest is Base {
    IFactory factory;
    address copy;
    bytes32 codeHash;
    mapping(bytes32 => uint256) numbers;
    uint256 count;

    /// The addresses of pools depend on their code. Their numbers don't.
    function common(bytes32 word) internal view override returns (bytes32) {
        return numbers[word] == 0 ? word : bytes32(numbers[word]);
    }

    function account() internal returns (address) {
        return address(uint160(next(6)));
    }

    function fee() internal returns (uint24) {
        uint256 k = next(8);
        return k < 2 ? 500 : k < 4 ? 3000 : k == 4 ? 10000 : k == 5 ? uint24(999998 + next(4)) : uint24(next(4));
    }

    function spacing() internal returns (int24) {
        uint256 k = next(8);
        if (k == 0) return -int24(int256(next(3)));
        return int24(int256(k == 1 ? 16382 + next(4) : 1 + next(300)));
    }

    function place(address a, address b, uint24 f) internal view returns (address) {
        bytes32 salt = keccak256(a < b ? abi.encode(a, b, f) : abi.encode(b, a, f));
        return address(uint160(uint256(keccak256(abi.encodePacked(bytes1(0xff), factory, salt, codeHash)))));
    }

    function call(Course memory c, address from, address to, bytes memory input) internal {
        vm.record();
        vm.recordLogs();
        vm.prank(from);
        (bool ok, bytes memory out) = to.call{gas: 20_000_000}(input);
        bytes4 selector = bytes4(input);
        ++tries[selector];
        if (ok) ++works[selector];
        uint256 i = c.count++;
        c.calls[i] = input;
        if (ok && selector == IFactory.createPool.selector) check(input, abi.decode(out, (address)));
        if (ok && out.length == 32) out = abi.encode(common(bytes32(out)));
        c.answers[i] = abi.encode(ok, plain(out));
        c.logs[i] = logged(to);
        c.stores[i] = stored(to);
    }

    function check(bytes memory input, address made) internal {
        uint256[3] memory words;
        for (uint256 j; j < 3; ++j) {
            uint256 word;
            assembly {
                word := mload(add(add(input, 36), mul(32, j)))
            }
            words[j] = word;
        }
        (address a, address b, uint24 f) = (address(uint160(words[0])), address(uint160(words[1])), uint24(words[2]));
        require(made == place(a, b, f), "different place");
        IPoolMade p = IPoolMade(made);
        require(p.factory() == address(factory) && p.fee() == f, "different terms");
        require(p.token0() == (a < b ? a : b) && p.token1() == (a < b ? b : a), "different tokens");
        require(p.tickSpacing() == factory.feeAmountTickSpacing(f), "different spacing");
        numbers[bytes32(uint256(uint160(made)))] = 1e6 + ++count;
        // The most liquidity for a tick depends on the spacing.
        logs_ = keccak256(abi.encode(logs_, p.maxLiquidityPerTick()));
    }

    bytes32 logs_;

    function history(bytes memory code, bytes memory pool, uint256 steps) internal returns (Course memory c) {
        c = empty();
        codeHash = keccak256(pool);
        vm.record();
        vm.recordLogs();
        factory = IFactory(create(code));
        c.logs[ROOM] = logged(address(factory));
        c.stores[ROOM] = stored(address(factory));
        copy = address(new Copy(address(factory)));
        for (uint256 i; i < steps; ++i) {
            uint256 k = next(12);
            bytes memory input;
            if (k < 5) input = abi.encodeCall(IFactory.createPool, (account(), account(), fee()));
            else if (k < 8) input = abi.encodeCall(IFactory.enableFeeAmount, (fee(), spacing()));
            else if (k == 8) input = abi.encodeCall(IFactory.setOwner, (next(2) == 0 ? account() : address(this)));
            else if (k == 9) input = abi.encodeCall(IFactory.getPool, (account(), account(), fee()));
            else if (k == 10) input = abi.encodeCall(IFactory.feeAmountTickSpacing, (fee()));
            else input = next(2) == 0 ? abi.encodeCall(IFactory.owner, ()) : abi.encodeCall(IFactory.parameters, ());
            if (next(8) == 0) input = damage(input);
            address who = next(3) == 0 ? account() : factory.owner();
            if (next(20) == 0) call(c, who, copy, input);
            else call(c, who, address(factory), input);
        }
        c.traces[0] = logs_;
    }

    function testFuzzSame(uint256 s) public {
        seed = s;
        uint256 before = vm.snapshotState();
        Course memory a = history(vm.getCode("OriginalFactory.json"), vm.getCode("OriginalPool.json"), STEPS);
        vm.revertToState(before);
        Course memory b = history(vm.getCode("IUniswapV3Factory.json"), vm.getCode("IUniswapV3Pool.json"), STEPS);
        require(a.logs[ROOM] == b.logs[ROOM], "different logs from the start");
        same(a, b);
    }

    function testRate() public {
        for (uint256 i; i < 20; ++i) {
            seed = i;
            history(vm.getCode("IUniswapV3Factory.json"), vm.getCode("IUniswapV3Pool.json"), STEPS);
        }
        rate("createPool", IFactory.createPool.selector);
        rate("enableFeeAmount", IFactory.enableFeeAmount.selector);
        rate("setOwner", IFactory.setOwner.selector);
        for (uint256 i; i < enough.length; ++i) require(enough[i], "too few succeed");
    }
}

interface IPoolMade {
    function factory() external view returns (address);
    function token0() external view returns (address);
    function token1() external view returns (address);
    function fee() external view returns (uint24);
    function tickSpacing() external view returns (int24);
    function maxLiquidityPerTick() external view returns (uint128);
}
