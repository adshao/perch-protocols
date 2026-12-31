// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {BitMath} from "v4-core/libraries/BitMath.sol";
import {FullMath} from "v4-core/libraries/FullMath.sol";
import {LiquidityMath} from "v4-core/libraries/LiquidityMath.sol";
import {ProtocolFeeLibrary} from "v4-core/libraries/ProtocolFeeLibrary.sol";
import {SqrtPriceMath} from "v4-core/libraries/SqrtPriceMath.sol";
import {SwapMath} from "v4-core/libraries/SwapMath.sol";
import {TickMath} from "v4-core/libraries/TickMath.sol";

interface Vm {
    function readFile(string calldata) external view returns (string memory);
    function parseBytes(string calldata) external pure returns (bytes memory);
    function etch(address, bytes calldata) external;
    function envString(string calldata) external view returns (string memory);
}

/// The original's functions, behind the numbers that `probe.rt` gives them.
contract Original {
    fallback() external {
        uint256 which = uint32(msg.sig);
        (uint256 a, uint256 b, uint256 c, uint256 d) = abi.decode(msg.data[4:], (uint256, uint256, uint256, uint256));
        uint256 r;
        if (which == 1) r = FullMath.mulDiv(a, b, c);
        if (which == 2) r = FullMath.mulDivRoundingUp(a, b, c);
        if (which == 3) r = BitMath.mostSignificantBit(a);
        if (which == 4) r = BitMath.leastSignificantBit(a);
        if (which == 5) r = TickMath.getSqrtPriceAtTick(int24(int256(a)));
        if (which == 6) r = uint256(int256(TickMath.getTickAtSqrtPrice(uint160(a))));
        if (which == 7) r = SqrtPriceMath.getNextSqrtPriceFromInput(uint160(a), uint128(b), c, d != 0);
        if (which == 8) r = SqrtPriceMath.getNextSqrtPriceFromOutput(uint160(a), uint128(b), c, d != 0);
        if (which == 9) r = SqrtPriceMath.getAmount0Delta(uint160(a), uint160(b), uint128(c), d != 0);
        if (which == 10) r = SqrtPriceMath.getAmount1Delta(uint160(a), uint160(b), uint128(c), d != 0);
        if (which == 11) r = uint256(SqrtPriceMath.getAmount0Delta(uint160(a), uint160(b), int128(int256(c))));
        if (which == 12) r = uint256(SqrtPriceMath.getAmount1Delta(uint160(a), uint160(b), int128(int256(c))));
        if (which == 13) {
            uint256 fee = abi.decode(msg.data[132:], (uint256));
            (uint160 next, uint256 paid, uint256 received, uint256 cost) =
                SwapMath.computeSwapStep(uint160(a), uint160(b), uint128(c), int256(d), uint24(fee));
            bytes memory out = abi.encode(next, paid, received, cost);
            assembly { return(add(out, 32), mload(out)) }
        }
        if (which == 14) r = SwapMath.getSqrtPriceTarget(a != 0, uint160(b), uint160(c));
        if (which == 15) r = ProtocolFeeLibrary.calculateSwapFee(uint16(a), uint24(b));
        if (which == 16) r = LiquidityMath.addDelta(uint128(a), int128(int256(b)));
        assembly {
            mstore(0, r)
            return(0, 32)
        }
    }
}

contract MathTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant ours = address(0xC407A1);
    address original;
    uint256 used;
    uint256 usedByOriginal;

    event Gas(uint256 which, uint256 ours, uint256 original);

    function setUp() public {
        vm.etch(ours, vm.parseBytes(vm.readFile(vm.envString("RUNTIME"))));
        original = address(new Original());
    }

    function same(uint32 which, uint256 a, uint256 b, uint256 c, uint256 d, uint256 e) internal returns (bool done) {
        bytes memory data = abi.encodePacked(which, a, b, c, d, e);
        uint256 start = gasleft();
        (bool ok, bytes memory out) = ours.call(data);
        uint256 middle = gasleft();
        (bool fine, bytes memory expected) = original.call(data);
        usedByOriginal += middle - gasleft();
        used += start - middle;
        require(ok == fine, "one of them reverts");
        require(keccak256(out) == keccak256(expected), "different answers");
        return ok;
    }

    /// Numbers of every size, and those beside a power of two.
    function any(uint256 seed) internal pure returns (uint256 x) {
        x = uint256(keccak256(abi.encode(seed)));
        uint256 kind = seed % 8;
        if (kind == 0) return x % 4;
        if (kind == 1) return type(uint256).max - (x % 4);
        if (kind == 2) return (uint256(1) << (x % 256)) + ((x >> 8) % 3) - 1;
        return x >> ((x >> 100) % 256);
    }

    function price(uint256 seed) internal pure returns (uint256) {
        int24 tick = int24(int256(uint256(keccak256(abi.encode(seed))) % 1774545) - 887272);
        if (seed % 3 == 0) tick /= 100;
        return TickMath.getSqrtPriceAtTick(tick) + (tick < 887272 ? seed % 2 : 0);
    }

    function testFuzzAnything(uint256 s, uint8 w) public {
        uint32 which = uint32(w) % 16 + 1;
        uint256[5] memory x;
        for (uint256 i; i < 5; ++i) x[i] = any(uint256(keccak256(abi.encode(s, i))));
        if (which >= 7 && which <= 12) x[0] = uint160(x[0]);
        if (which >= 9 && which <= 14) x[1] = uint160(x[1]);
        if (which == 7 || which == 8) x[1] = uint128(x[1]);
        if (which == 9 || which == 10 || which == 13) x[2] = uint128(x[2]);
        if (which == 6 || which == 13) x[0] = uint160(x[0]);
        if (which == 14) x[2] = uint160(x[2]);
        if (which == 5) x[0] = uint256(int256(int24(int256(x[0]))));
        if (which == 11 || which == 12) x[2] = uint256(int256(int128(int256(x[2]))));
        if (which == 16) (x[0], x[1]) = (uint128(x[0]), uint256(int256(int128(int256(x[1])))));
        if (which == 13) x[4] = x[4] % 1000001;
        if (which == 15) (x[0], x[1]) = (x[0] % 1001, x[1] % 1000001);
        same(which, x[0], x[1], x[2], x[3], x[4]);
    }

    function testFuzzPrices(uint256 s, uint128 liquidity, uint128 amount, bool way) public {
        uint256 a = price(s);
        uint256 b = price(uint256(keccak256(abi.encode(s))));
        uint256 l = uint256(liquidity) >> (s % 100);
        uint256 x = uint256(amount) >> (s % 120);
        for (uint32 which = 7; which <= 8; ++which) same(which, a, l, x, way ? 1 : 0, 0);
        for (uint32 which = 9; which <= 10; ++which) same(which, a, b, l, way ? 1 : 0, 0);
        int256 change = way ? int256(uint256(uint128(l) >> 1)) : -int256(uint256(uint128(l) >> 1));
        for (uint32 which = 11; which <= 12; ++which) same(which, a, b, uint256(change), 0, 0);
        uint256 fee = s % 7 == 0 ? 1000000 : s % 10000;
        same(13, a, b, l, uint256(way ? int256(x) : -int256(x)), fee);
        same(6, a, 0, 0, 0, 0);
    }

    function testTicks() public {
        for (int256 tick = -887274; tick <= 887274; tick += 397) {
            bool ok = same(5, uint256(tick), 0, 0, 0, 0);
            require(ok == (tick >= -887272 && tick <= 887272), "range");
        }
        same(6, 4295128738, 0, 0, 0, 0);
        same(6, 4295128739, 0, 0, 0, 0);
        same(6, 1461446703485210103287273052203988822378723970341, 0, 0, 0, 0);
        same(6, 1461446703485210103287273052203988822378723970342, 0, 0, 0, 0);
    }

    function testGas() public {
        uint256 a = TickMath.getSqrtPriceAtTick(1234);
        uint256 b = TickMath.getSqrtPriceAtTick(-60);
        uint256[5][17] memory x;
        x[1] = [uint256(1e30), 1e40, 7e20, 0, 0];
        x[2] = [uint256(1 << 200), 1 << 200, 1 << 190, 0, 0];
        x[3] = [uint256(1 << 200), 0, 0, 0, 0];
        x[5] = [uint256(123456), 0, 0, 0, 0];
        x[6] = [a, 0, 0, 0, 0];
        x[7] = [a, 1e24, 1e18, 1, 0];
        x[8] = [a, 1e24, 1e18, 1, 0];
        x[9] = [a, b, 1e24, 1, 0];
        x[10] = [a, b, 1e24, 1, 0];
        x[13] = [a, b, 1e24, type(uint256).max - 1e18 + 1, 3000];
        for (uint32 i = 1; i < 17; ++i) {
            if (x[i][0] == 0) continue;
            same(i, x[i][0], x[i][1], x[i][2], x[i][3], x[i][4]);
            (used, usedByOriginal) = (0, 0);
            same(i, x[i][0], x[i][1], x[i][2], x[i][3], x[i][4]);
            emit Gas(i, used, usedByOriginal);
        }
    }
}
