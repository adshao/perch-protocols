// SPDX-License-Identifier: GPL-3.0-or-later
pragma solidity ^0.8.19;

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
    function snapshotState() external returns (uint256);
    function revertToState(uint256) external returns (bool);
}

/// What everybody around the pair does next, and what the pair has asked of them so far.
contract Script {
    uint256 public kind;
    bytes[] public calls;
    uint256 public made;
    bytes32 public trace;
    uint256 public inside;
    address public token;
    uint256 public back;

    function set(uint256 k, bytes[] calldata c, address t, uint256 b) external {
        (kind, calls, made, trace, token, back) = (k, c, 0, 0, t, b);
    }

    function note(bytes32 h) external {
        trace = keccak256(abi.encode(trace, h));
    }

    /// The next call to make from inside of a call, if any.
    function next() external returns (bytes memory call) {
        uint256 i = made++;
        if (i < calls.length) {
            call = calls[i];
            ++inside;
        }
    }
}

Script constant SCRIPT = Script(address(0x5c1197));

/// Whoever the pair calls, who may call back.
contract Peer {
    function heard() internal returns (uint256 kind) {
        kind = SCRIPT.kind();
        SCRIPT.note(keccak256(abi.encode(address(this), msg.sender, msg.data, msg.value)));
        if (kind & 1 == 1) {
            bytes memory call = SCRIPT.next();
            if (call.length > 0) {
                (bool ok, bytes memory out) = msg.sender.call(call);
                SCRIPT.note(keccak256(abi.encode(ok, plain(out))));
            }
        }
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

contract Token is Peer {
    mapping(address => uint256) public held;

    function give(address to, uint256 value) external {
        unchecked {
            held[to] += value;
        }
    }

    function put(address to, uint256 value) external {
        held[to] = value;
    }

    function balanceOf(address who) external view returns (uint256) {
        answer(SCRIPT.kind() >> 8, held[who]);
    }

    function transfer(address to, uint256 value) external returns (bool) {
        uint256 kind = heard();
        require(held[msg.sender] >= value, "not enough");
        unchecked {
            held[msg.sender] -= value;
            // Some tokens keep a part of what is sent.
            held[to] += (kind >> 16) % 8 == 1 ? value - value / 100 : value;
        }
        uint256 k = (kind >> 24) % 16;
        // Some answer nothing.
        if (k < 4) return true_();
        answer(k == 4 ? 0 : kind >> 28, k == 5 ? 0 : 1);
    }

    function true_() internal pure returns (bool) {
        assembly {
            return(0, 0)
        }
    }
}

/// Foundry replaces the empty error of a contract that found no code at an address by a message of its own, which may
/// name an address from an earlier call. This takes the message away again. It also clears what the original leaves in
/// memory after the end of a reason, up to the next word.
function plain(bytes memory out) pure returns (bytes memory) {
    if (out.length < 96) return out;
    if (bytes4(out) == 0x08c379a0) {
        uint256 length;
        assembly {
            length := mload(add(out, 68))
        }
        for (uint256 i = 68 + length; i < out.length; ++i) out[i] = 0;
    }
    bytes32 text;
    assembly {
        text := mload(add(out, 96))
    }
    return bytes28(text) == bytes28("call to non-contract address") ? bytes("") : out;
}

/// What a history did, one entry for each call.
struct Course {
    uint256 count;
    bytes[] calls;
    bytes[] answers;
    bytes32[] traces;
    bytes32[] logs;
    uint256[] stores;
}

abstract contract Base {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 constant STEPS = 40;
    uint256 constant ROOM = 400;

    uint256 seed;
    uint256 time;
    mapping(address => mapping(bytes32 => bytes32)) seen;
    mapping(bytes4 => uint256) tries;
    mapping(bytes4 => uint256) works;
    bool[] enough;

    event Different(uint256 step, bytes original, bytes ours);
    event Which(bytes call);
    event Rate(string name, uint256 tries, uint256 works);

    function next(uint256 below) internal returns (uint256) {
        seed = uint256(keccak256(abi.encode(seed)));
        return seed % below;
    }

    function create(bytes memory code) internal returns (address made) {
        assembly {
            made := create(0, add(code, 32), mload(code))
        }
        require(made != address(0), "not created");
    }

    function empty() internal pure returns (Course memory c) {
        c.calls = new bytes[](ROOM + 1);
        c.answers = new bytes[](ROOM + 1);
        c.traces = new bytes32[](ROOM + 1);
        c.logs = new bytes32[](ROOM + 1);
        c.stores = new uint256[](ROOM + 1);
    }

    /// A word that both versions share, for one that may differ.
    function common(bytes32 word) internal view virtual returns (bytes32) {
        return word;
    }

    function logged(address who) internal returns (bytes32 h) {
        Log[] memory logs = vm.getRecordedLogs();
        for (uint256 i; i < logs.length; ++i) {
            if (logs[i].emitter != who) continue;
            bytes memory data = logs[i].data;
            for (uint256 at = 32; at <= data.length; at += 32) {
                bytes32 word;
                assembly {
                    word := mload(add(data, at))
                }
                word = common(word);
                assembly {
                    mstore(add(data, at), word)
                }
            }
            h = keccak256(abi.encode(h, logs[i].topics, data));
        }
    }

    /// The slots that changed, in any order.
    function stored(address who) internal returns (uint256 sum) {
        (, bytes32[] memory slots) = vm.accesses(who);
        for (uint256 i; i < slots.length; ++i) {
            bytes32 now_ = common(vm.load(who, slots[i]));
            if (seen[who][slots[i]] == now_) continue;
            seen[who][slots[i]] = now_;
            unchecked {
                sum += uint256(keccak256(abi.encode(slots[i], now_)));
            }
        }
    }

    function same(Course memory a, Course memory b) internal {
        for (uint256 i; i < a.count; ++i) {
            string memory what = keccak256(a.calls[i]) != keccak256(b.calls[i])
                ? "different calls"
                : keccak256(a.answers[i]) != keccak256(b.answers[i])
                    ? "different answers"
                    : a.traces[i] != b.traces[i]
                        ? "different calls to others"
                        : a.logs[i] != b.logs[i] ? "different logs" : a.stores[i] != b.stores[i] ? "different storage" : "";
            if (bytes(what).length == 0) continue;
            emit Which(a.calls[i]);
            emit Different(i, a.answers[i], b.answers[i]);
            require(false, what);
        }
        require(a.count == b.count, "different counts");
        require(a.stores[ROOM] == b.stores[ROOM], "different storage from the start");
    }

    function rate(string memory name, bytes4 selector) internal {
        emit Rate(name, tries[selector], works[selector]);
        enough.push(works[selector] >= 10);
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
}
