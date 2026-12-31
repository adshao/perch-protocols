// SPDX-License-Identifier: GPL-3.0-or-later
pragma solidity ^0.8.19;

import {Base, Course, Peer, SCRIPT, Script, Token, plain} from "./Base.sol";

interface IPair {
    function name() external view returns (string memory);
    function symbol() external view returns (string memory);
    function decimals() external view returns (uint8);
    function totalSupply() external view returns (uint256);
    function balanceOf(address) external view returns (uint256);
    function allowance(address, address) external view returns (uint256);
    function approve(address, uint256) external returns (bool);
    function transfer(address, uint256) external returns (bool);
    function transferFrom(address, address, uint256) external returns (bool);
    function DOMAIN_SEPARATOR() external view returns (bytes32);
    function PERMIT_TYPEHASH() external view returns (bytes32);
    function nonces(address) external view returns (uint256);
    function permit(address, address, uint256, uint256, uint8, bytes32, bytes32) external;
    function MINIMUM_LIQUIDITY() external view returns (uint256);
    function factory() external view returns (address);
    function token0() external view returns (address);
    function token1() external view returns (address);
    function getReserves() external view returns (uint112, uint112, uint32);
    function price0CumulativeLast() external view returns (uint256);
    function price1CumulativeLast() external view returns (uint256);
    function kLast() external view returns (uint256);
    function mint(address) external returns (uint256);
    function burn(address) external returns (uint256, uint256);
    function swap(uint256, uint256, address, bytes calldata) external;
    function skim(address) external;
    function sync() external;
    function initialize(address, address) external;
}

/// Someone who swaps, and pays when the pair calls them.
contract User is Peer {
    fallback() external payable {
        uint256 kind = heard();
        if (SCRIPT.token() != address(0)) Token(SCRIPT.token()).give(msg.sender, SCRIPT.back());
        answer(kind >> 40, 1);
    }
}

contract PairTest is Base {
    IPair pair;
    address[4] users;
    Token[2] tokens;
    address collector;
    uint256 feeKind;
    uint256 sent;

    /// The pair asks its factory, which is this.
    function feeTo() external view returns (address) {
        (address to, uint256 k) = (collector, feeKind);
        assembly {
            mstore(0, to)
            switch k
            case 1 { revert(0, 32) }
            case 2 { return(0, 31) }
            case 3 { mstore(0, or(to, shl(200, 1))) }
            return(0, 32)
        }
    }

    function call(Course memory c, address from, bytes memory input) internal returns (bool ok) {
        bytes memory out;
        vm.record();
        vm.recordLogs();
        vm.prank(from);
        (ok, out) = address(pair).call{value: sent, gas: 20_000_000}(input);
        sent = 0;
        bytes4 selector = bytes4(input);
        ++tries[selector];
        if (ok) ++works[selector];
        uint256 i = c.count++;
        c.calls[i] = input;
        c.answers[i] = abi.encode(ok, plain(out));
        c.traces[i] = SCRIPT.trace();
        c.logs[i] = logged(address(pair));
        c.stores[i] = stored(address(pair));
    }

    /// Mostly amounts that go together, and sometimes any word.
    function amount() internal returns (uint256) {
        uint256 k = next(60);
        if (k == 0) return next(type(uint256).max) >> next(256);
        if (k == 1) return type(uint256).max - next(3);
        if (k == 2) return uint256(type(uint112).max) + next(3) - 1;
        if (k < 6) return next(3000);
        return next(1e24) >> next(24);
    }

    function user() internal returns (address) {
        uint256 k = next(40);
        if (k == 0) return address(0);
        if (k == 1) return address(tokens[next(2)]);
        if (k < 5) return address(pair);
        return users[next(4)];
    }

    /// Often all of it, and at times more.
    function part(uint256 most) internal returns (uint256) {
        uint256 k = next(12);
        if (k == 0) return most == type(uint256).max ? most : most + 1;
        return k < 5 || most == 0 ? most : next(most);
    }

    function data() internal returns (bytes memory d) {
        d = new bytes(1 + next(70));
        for (uint256 i; i < d.length; ++i) d[i] = bytes1(uint8(seed >> (i % 200)));
    }

    /// A swap for as much as there is to get, give or take one, and the payment for it.
    function swap() internal returns (bytes memory, address pays, uint256 paid) {
        (uint256 r0, uint256 r1,) = pair.getReserves();
        uint256 side = next(2);
        (uint256 from, uint256 to) = side == 0 ? (r0, r1) : (r1, r0);
        uint256 out;
        unchecked {
            if (next(4) != 0) {
                paid = 1 + next(from + 1) >> next(20);
                out = paid * 997 * to / (from * 1000 + paid * 997 + 1);
                if (next(4) == 0) out = out + next(3) - 1;
            } else {
                // A loan: the same token comes back, with the fee.
                out = next(to + 2);
                side = 1 - side;
                paid = out * 1000 / 997 + next(3);
            }
        }
        pays = address(tokens[side]);
        bool first = next(4) != 0 ? side == 1 : side == 0;
        if (paid == 0 || out > type(uint112).max) out = next(100);
        // The loan takes from the side that is paid.
        if (paid >= out && paid <= out * 1004 / 1000 + 3 && next(8) != 0) first = side == 0;
        else if (next(8) != 0) first = side == 1;
        uint256 other = next(20) == 0 ? next(1000) : 0;
        return (
            abi.encodeCall(IPair.swap, (first ? out : other, first ? other : out, user(), next(3) == 0 ? data() : bytes(""))),
            pays,
            paid
        );
    }

    function action() internal returns (bytes memory) {
        uint256 k = next(12);
        address who = user();
        if (k == 0) return abi.encodeCall(IPair.approve, (who, next(3) == 0 ? type(uint256).max : amount()));
        if (k < 3) return abi.encodeCall(IPair.transfer, (who, part(pair.balanceOf(users[next(2)]))));
        if (k < 5) {
            address owner = users[next(2)];
            return abi.encodeCall(IPair.transferFrom, (owner, who, part(pair.balanceOf(owner))));
        }
        if (k == 5) return abi.encodeCall(IPair.skim, (who));
        if (k == 6) return abi.encodeCall(IPair.sync, ());
        if (k == 7) return abi.encodeCall(IPair.mint, (who));
        if (k == 8) return abi.encodeCall(IPair.burn, (who));
        if (k == 9) return abi.encodeCall(IPair.initialize, (who, user()));
        (bytes memory input,,) = swap();
        return k == 10 ? look() : input;
    }

    function look() internal returns (bytes memory) {
        uint256 k = next(17);
        if (k == 0) return abi.encodeCall(IPair.name, ());
        if (k == 1) return abi.encodeCall(IPair.symbol, ());
        if (k == 2) return abi.encodeCall(IPair.decimals, ());
        if (k == 3) return abi.encodeCall(IPair.totalSupply, ());
        if (k == 4) return abi.encodeCall(IPair.balanceOf, (user()));
        if (k == 5) return abi.encodeCall(IPair.allowance, (user(), user()));
        if (k == 6) return abi.encodeCall(IPair.DOMAIN_SEPARATOR, ());
        if (k == 7) return abi.encodeCall(IPair.PERMIT_TYPEHASH, ());
        if (k == 8) return abi.encodeCall(IPair.nonces, (user()));
        if (k == 9) return abi.encodeCall(IPair.MINIMUM_LIQUIDITY, ());
        if (k == 10) return abi.encodeCall(IPair.factory, ());
        if (k == 11) return abi.encodeCall(IPair.token0, ());
        if (k == 12) return abi.encodeCall(IPair.token1, ());
        if (k == 13) return abi.encodeCall(IPair.getReserves, ());
        if (k == 14) return abi.encodeCall(IPair.price0CumulativeLast, ());
        if (k == 15) return abi.encodeCall(IPair.price1CumulativeLast, ());
        return abi.encodeCall(IPair.kLast, ());
    }

    function permit() internal returns (bytes memory input) {
        uint256 key = next(4) + 1;
        address owner = vm.addr(key);
        uint256 k = next(8);
        uint256 nonce = pair.nonces(owner) + (k == 0 ? 1 : 0);
        uint256 deadline = k == 1 ? time - next(2) : k == 2 ? type(uint256).max : time + next(1000);
        // Nobody signs for the zero address, and that is what a wrong signature gives.
        if (k == 6) (owner, nonce) = (address(0), pair.nonces(address(0)));
        (address to, uint256 value) = (user(), amount());
        bytes32 h = keccak256(abi.encode(pair.PERMIT_TYPEHASH(), owner, to, value, nonce, deadline));
        h = keccak256(abi.encodePacked("\x19\x01", pair.DOMAIN_SEPARATOR(), h));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(k == 3 ? key % 4 + 1 : key, h);
        if (k == 4 || k == 6) r = 0;
        input = abi.encodeCall(IPair.permit, (owner, to, value, deadline, v, r, s));
        // Bits of `v` that don't count.
        if (k == 5) input[4 + 32 * 4] = 0x01;
    }

    function plan() internal {
        bytes[] memory calls = new bytes[](next(3) == 0 ? 1 + next(3) : 0);
        for (uint256 i; i < calls.length; ++i) calls[i] = action();
        // Most answers are as they should be.
        uint256 kind = next(1 << 255) & ~uint256(1);
        if (next(6) != 0) kind = (next(2) == 0 ? 0 : 6) << 24;
        SCRIPT.set(kind | (calls.length > 0 ? 1 : 0), calls, address(0), 0);
        feeKind = next(60);
        if (next(8) == 0) collector = next(3) == 0 ? address(0) : user();
    }

    function setBack(address token, uint256 value) internal {
        bytes[] memory calls = new bytes[](SCRIPT.kind() & 1 == 0 ? 0 : 1);
        if (calls.length > 0) calls[0] = action();
        SCRIPT.set(SCRIPT.kind(), calls, token, value);
    }

    function history(bytes memory code, uint256 steps) internal returns (Course memory c) {
        c = empty();
        vm.etch(address(SCRIPT), type(Script).runtimeCode);
        time = 1_600_000_000;
        // Times are kept with 32 bits, which run out in 2106.
        if (next(8) == 0) time = 2 ** 32 - next(3 days);
        vm.warp(time);
        for (uint256 i; i < 4; ++i) {
            users[i] = vm.addr(i + 1);
            // The last user has no code.
            if (i < 3) vm.etch(users[i], type(User).runtimeCode);
        }
        tokens = [new Token(), new Token()];
        vm.record();
        pair = IPair(create(code));
        c.stores[ROOM] = stored(address(pair));
        call(c, next(8) == 0 ? users[0] : address(this), abi.encodeCall(IPair.initialize, (address(tokens[0]), address(tokens[1]))));
        if (pair.token0() == address(0)) return c;
        // Something to start with.
        for (uint256 i; i < 2; ++i) tokens[i].put(address(pair), next(10) == 0 ? amount() : 1e18 + next(1e24));
        call(c, users[0], abi.encodeCall(IPair.mint, (users[0])));
        for (uint256 i; i < steps; ++i) step(c);
    }

    function put(uint256 a, uint256 b) internal {
        tokens[0].put(address(pair), a);
        tokens[1].put(address(pair), b);
    }

    /// Cases that random amounts miss.
    function edge(Course memory c) internal {
        SCRIPT.set(0, new bytes[](0), address(0), 0);
        feeKind = 0;
        uint256 k = next(5);
        uint256 most = type(uint112).max;
        if (k == 0) {
            // The most that a reserve can be, give or take one.
            put(next(2) == 0 ? most + next(3) - 1 : 1e20, next(2) == 0 ? most + next(3) - 1 : 1e20);
            call(c, users[0], abi.encodeCall(IPair.sync, ()));
            put(1e20, 1e20);
            call(c, users[0], abi.encodeCall(IPair.sync, ()));
        } else if (k == 1) {
            // A swap that pays the fee to the last unit: with 997 more for each 1000 that come in, the reserve doubles.
            uint256 m = 1 + next(1e18);
            uint256 n = 1 + next(1e18);
            bool first = next(2) == 0;
            put(first ? 997 * m : 2 * n, first ? 2 * n : 997 * m);
            call(c, users[0], abi.encodeCall(IPair.sync, ()));
            tokens[first ? 0 : 1].give(address(pair), 1000 * m - (next(3) == 0 ? 1 : 0));
            call(c, users[0], abi.encodeCall(IPair.swap, (first ? 0 : n, first ? n : 0, users[0], "")));
        } else if (k == 4) {
            // An allowance without end stays as it is, and one less doesn't.
            uint256 value = type(uint256).max - next(2);
            call(c, users[0], abi.encodeCall(IPair.approve, (users[1], value)));
            value = part(pair.balanceOf(users[0]));
            call(c, users[1], abi.encodeCall(IPair.transferFrom, (users[0], users[2], value)));
        } else {
            // Almost nothing left for many shares, and then a lot again: the number of shares grows without bound.
            for (uint256 i; i < 2 + k; ++i) {
                (uint256 a, uint256 b) = (1 + next(3), 1 + next(3));
                put(a, b);
                call(c, users[0], abi.encodeCall(IPair.sync, ()));
                uint256 more = k == 2 ? next(4) : type(uint256).max / (pair.totalSupply() + 1) / (1 + next(2));
                if (more > 2 ** 100) more = 2 ** 60;
                put(a + a * more, b + b * more);
                call(c, users[0], abi.encodeCall(IPair.mint, (users[0])));
            }
        }
    }

    function step(Course memory c) internal {
        if (next(2) == 0) {
            time += next(20) == 0 ? next(2 ** 33) : next(1 days);
            vm.warp(time);
        }
        plan();
        address who = user();
        if (next(60) == 0) return edge(c);
        uint256 k = next(20);
        if (next(100) == 0) sent = 1;
        if (k < 3) {
            (uint256 r0, uint256 r1,) = pair.getReserves();
            uint256 x = 1 + next(30);
            // In proportion, or not.
            tokens[0].give(address(pair), next(4) == 0 ? amount() : r0 / x);
            tokens[1].give(address(pair), next(4) == 0 ? amount() : r1 / x);
            call(c, who, abi.encodeCall(IPair.mint, (who)));
        } else if (k < 6) {
            address owner = users[next(2)];
            uint256 shares = pair.balanceOf(owner);
            if (next(8) != 0) shares /= 1 + next(20);
            vm.prank(owner);
            try pair.transfer(address(pair), shares) {} catch {}
            call(c, who, abi.encodeCall(IPair.burn, (user())));
        } else if (k < 13) {
            (bytes memory input, address pays, uint256 paid) = swap();
            // Pay before, or when called.
            if (next(3) != 0 || input.length < 4 + 32 * 6) Token(pays).give(address(pair), paid);
            else setBack(pays, paid);
            call(c, who, input);
        } else if (k == 13) {
            call(c, who, permit());
        } else if (k == 14) {
            call(c, who, look());
        } else if (k == 15) {
            call(c, who, damage(next(3) == 0 ? permit() : action()));
        } else if (k == 16) {
            tokens[next(2)].give(address(pair), amount());
            call(c, who, next(2) == 0 ? abi.encodeCall(IPair.skim, (user())) : abi.encodeCall(IPair.sync, ()));
        } else {
            call(c, users[next(4)], action());
        }
        // Some amounts are so large that nothing works afterwards.
        for (uint256 i; i < 2; ++i) {
            if (tokens[i].held(address(pair)) > type(uint112).max && next(3) != 0) {
                (uint256 r0, uint256 r1,) = pair.getReserves();
                tokens[i].put(address(pair), i == 0 ? r0 : r1);
            }
        }
    }

    function testFuzzSame(uint256 s) public {
        seed = s;
        uint256 before = vm.snapshotState();
        Course memory a = history(vm.getCode("OriginalPair.json"), STEPS);
        vm.revertToState(before);
        same(a, history(vm.getCode("IUniswapV2Pair.json"), STEPS));
    }

    /// How often calls succeed. Two versions that refuse everything are alike too.
    function testRate() public {
        for (uint256 i; i < 100; ++i) {
            seed = i;
            history(vm.getCode("IUniswapV2Pair.json"), STEPS);
        }
        rate("mint", IPair.mint.selector);
        rate("burn", IPair.burn.selector);
        rate("swap", IPair.swap.selector);
        rate("skim", IPair.skim.selector);
        rate("sync", IPair.sync.selector);
        rate("transfer", IPair.transfer.selector);
        rate("transferFrom", IPair.transferFrom.selector);
        rate("permit", IPair.permit.selector);
        for (uint256 i; i < enough.length; ++i) require(enough[i], "too few succeed");
    }
}

interface IFactory {
    function feeTo() external view returns (address);
    function feeToSetter() external view returns (address);
    function getPair(address, address) external view returns (address);
    function allPairs(uint256) external view returns (address);
    function allPairsLength() external view returns (uint256);
    function createPair(address, address) external returns (address);
    function setFeeTo(address) external;
    function setFeeToSetter(address) external;
}

contract FactoryTest is Base {
    IFactory factory;
    bytes32 codeHash;
    mapping(bytes32 => uint256) numbers;
    uint256 count;

    /// The addresses of pairs depend on their code. Their numbers don't.
    function common(bytes32 word) internal view override returns (bytes32) {
        return numbers[word] == 0 ? word : bytes32(numbers[word]);
    }

    function account() internal returns (address) {
        return address(uint160(next(8)));
    }

    /// Where the pair of two tokens has to be.
    function place(address a, address b) internal view returns (address) {
        bytes32 salt = keccak256(a < b ? abi.encodePacked(a, b) : abi.encodePacked(b, a));
        return address(uint160(uint256(keccak256(abi.encodePacked(bytes1(0xff), factory, salt, codeHash)))));
    }

    function call(Course memory c, address from, bytes memory input) internal {
        vm.record();
        vm.recordLogs();
        vm.prank(from);
        (bool ok, bytes memory out) = address(factory).call{gas: 20_000_000}(input);
        bytes4 selector = bytes4(input);
        ++tries[selector];
        if (ok) ++works[selector];
        uint256 i = c.count++;
        c.calls[i] = input;
        if (ok && selector == IFactory.createPair.selector) {
            (address a, address b) = abi.decode(tail(input), (address, address));
            address made = abi.decode(out, (address));
            require(made == place(a, b), "different place");
            require(IPair(made).factory() == address(factory), "different factory");
            require(IPair(made).token0() == (a < b ? a : b) && IPair(made).token1() == (a < b ? b : a), "different tokens");
            require(IPair(made).DOMAIN_SEPARATOR() == domain(made), "different domain");
            numbers[bytes32(uint256(uint160(made)))] = 1e6 + ++count;
        }
        if (ok && out.length == 32) out = abi.encode(common(bytes32(out)));
        c.answers[i] = abi.encode(ok, plain(out));
        c.logs[i] = logged(address(factory));
        c.stores[i] = stored(address(factory));
    }

    function domain(address at) internal view returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256("Uniswap V2"),
                keccak256("1"),
                block.chainid,
                at
            )
        );
    }

    /// The arguments, with the bits taken off that Solidity ignored then.
    function tail(bytes memory input) internal pure returns (bytes memory out) {
        out = new bytes(64);
        for (uint256 i; i < 64; ++i) if (i % 32 >= 12) out[i] = input[i + 4];
    }

    function history(bytes memory code, bytes memory pair, uint256 steps) internal returns (Course memory c) {
        c = empty();
        codeHash = keccak256(pair);
        vm.record();
        factory = IFactory(create(abi.encodePacked(code, abi.encode(address(this)))));
        c.stores[ROOM] = stored(address(factory));
        for (uint256 i; i < steps; ++i) {
            uint256 k = next(12);
            bytes memory input;
            if (k < 5) input = abi.encodeCall(IFactory.createPair, (account(), account()));
            else if (k == 5) input = abi.encodeCall(IFactory.setFeeTo, (account()));
            else if (k == 6) input = abi.encodeCall(IFactory.setFeeToSetter, (next(2) == 0 ? account() : address(this)));
            else if (k == 7) input = abi.encodeCall(IFactory.allPairs, (next(10)));
            else if (k == 8) input = abi.encodeCall(IFactory.getPair, (account(), account()));
            else if (k == 9) input = abi.encodeCall(IFactory.allPairsLength, ());
            else if (k == 10) input = abi.encodeCall(IFactory.feeTo, ());
            else input = abi.encodeCall(IFactory.feeToSetter, ());
            if (next(8) == 0) input = damage(input);
            call(c, next(3) == 0 ? account() : factory.feeToSetter(), input);
        }
    }

    function testFuzzSame(uint256 s) public {
        seed = s;
        uint256 before = vm.snapshotState();
        Course memory a = history(vm.getCode("OriginalFactory.json"), vm.getCode("OriginalPair.json"), STEPS);
        vm.revertToState(before);
        same(a, history(vm.getCode("IUniswapV2Factory.json"), vm.getCode("IUniswapV2Pair.json"), STEPS));
    }

    function testRate() public {
        for (uint256 i; i < 20; ++i) {
            seed = i;
            history(vm.getCode("IUniswapV2Factory.json"), vm.getCode("IUniswapV2Pair.json"), STEPS);
        }
        rate("createPair", IFactory.createPair.selector);
        rate("setFeeTo", IFactory.setFeeTo.selector);
        rate("setFeeToSetter", IFactory.setFeeToSetter.selector);
        rate("allPairs", IFactory.allPairs.selector);
        for (uint256 i; i < enough.length; ++i) require(enough[i], "too few succeed");
    }
}
