// SPDX-License-Identifier: MIT
pragma solidity ^0.8.10;

import {AToken} from "aave-v3-core/protocol/tokenization/AToken.sol";
import {StableDebtToken} from "aave-v3-core/protocol/tokenization/StableDebtToken.sol";
import {VariableDebtToken} from "aave-v3-core/protocol/tokenization/VariableDebtToken.sol";
import {ACLManager} from "aave-v3-core/protocol/configuration/ACLManager.sol";
import {PoolAddressesProvider} from "aave-v3-core/protocol/configuration/PoolAddressesProvider.sol";
import {DefaultReserveInterestRateStrategy} from "aave-v3-core/protocol/pool/DefaultReserveInterestRateStrategy.sol";
import {Pool} from "aave-v3-core/protocol/pool/Pool.sol";
import {PoolConfigurator} from "aave-v3-core/protocol/pool/PoolConfigurator.sol";
import {DataTypes} from "aave-v3-core/protocol/libraries/types/DataTypes.sol";
import {ConfiguratorInputTypes} from "aave-v3-core/protocol/libraries/types/ConfiguratorInputTypes.sol";
import {IPool} from "aave-v3-core/interfaces/IPool.sol";
import {IPoolAddressesProvider} from "aave-v3-core/interfaces/IPoolAddressesProvider.sol";
import {IAaveIncentivesController} from "aave-v3-core/interfaces/IAaveIncentivesController.sol";

struct Log {
    bytes32[] topics;
    bytes data;
    address emitter;
}

interface Vm {
    function envOr(string calldata, uint256) external view returns (uint256);
    function getCode(string calldata) external view returns (bytes memory);
    function prank(address) external;
    function warp(uint256) external;
    function record() external;
    function accesses(address) external returns (bytes32[] memory reads, bytes32[] memory writes);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function load(address, bytes32) external view returns (bytes32);
    function store(address, bytes32, bytes32) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256) external returns (bool);
    function readFile(string calldata) external view returns (string memory);
    function parseJsonString(string calldata, string calldata) external pure returns (string memory);
    function parseJsonUint(string calldata, string calldata) external pure returns (uint256);
    function keyExistsJson(string calldata, string calldata) external view returns (bool);
    function parseBytes(string calldata) external pure returns (bytes memory);
    function toString(address) external pure returns (string memory);
}

Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

/// Foundry puts a message of its own in place of an empty error, if there is no contract at an address.
function plain(bytes memory out) pure returns (bytes memory) {
    if (out.length < 96) return out;
    bytes32 text;
    assembly {
        text := mload(add(out, 96))
    }
    bool none = bytes28(text) == bytes28("call to non-contract address")
        || bytes28(text) == bytes28("delegatecall to non-contract");
    return none ? bytes("") : out;
}

/// A token that anybody can make more of, and that can answer in the ways that tokens do.
contract Coin {
    string public name = "Coin";
    string public symbol = "COIN";
    uint8 public decimals;
    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    uint256 public kind;

    constructor(uint8 d) {
        decimals = d;
    }

    function setKind(uint256 k) external {
        kind = k;
    }

    function mint(address to, uint256 amount) external {
        balanceOf[to] += amount;
        totalSupply += amount;
    }

    function take(address from, uint256 amount) external {
        balanceOf[from] -= amount;
        totalSupply -= amount;
    }

    function approve(address who, uint256 amount) external returns (bool) {
        allowance[msg.sender][who] = amount;
        return true;
    }

    function permit(address owner, address who, uint256 amount, uint256, uint8 v, bytes32, bytes32) external {
        require(v != 9, "bad signature");
        allowance[owner][who] = amount;
    }

    function transfer(address to, uint256 amount) external {
        move(msg.sender, to, amount);
        answer();
    }

    function transferFrom(address from, address to, uint256 amount) external {
        require(allowance[from][msg.sender] >= amount, "not allowed");
        if (allowance[from][msg.sender] != type(uint256).max) allowance[from][msg.sender] -= amount;
        move(from, to, amount);
        answer();
    }

    function move(address from, address to, uint256 amount) internal {
        require(balanceOf[from] >= amount, "too little");
        balanceOf[from] -= amount;
        balanceOf[to] += amount;
    }

    /// `true`, nothing, `false`, too much, or another word than `true`.
    function answer() internal view {
        uint256 k = kind;
        require(k != 5, "refused");
        assembly {
            switch k
            case 0 { mstore(0, 1) return(0, 32) }
            case 1 { return(0, 0) }
            case 2 { mstore(0, 0) return(0, 32) }
            case 3 { mstore(0, 1) return(0, 64) }
            default { mstore(0, 7) return(0, 32) }
        }
    }
}

contract Prices {
    mapping(address => uint256) public getAssetPrice;

    function set(address asset, uint256 price) external {
        getAssetPrice[asset] = price;
    }
}

contract Guard {
    bool public isBorrowAllowed = true;
    bool public isLiquidationAllowed = true;

    function set(bool a, bool b) external {
        (isBorrowAllowed, isLiquidationAllowed) = (a, b);
    }
}

/// Whoever gets a flash loan. It can call the pool before the loan comes back.
contract Receiver {
    bool public answer;
    bytes public call;
    address public pool;

    event Heard(bytes data, bool ok, bytes out);

    function set(address p, bool a, bytes calldata c) external {
        (pool, answer, call) = (p, a, c);
    }

    function run(address to, bytes calldata data) external {
        (bool ok,) = to.call(data);
        require(ok);
    }

    fallback() external {
        bytes memory c = call;
        bool ok;
        bytes memory out;
        if (c.length > 0) {
            delete call;
            (ok, out) = pool.call(c);
        }
        emit Heard(msg.data, ok, ok ? out : plain(out));
        bool a = answer;
        assembly {
            mstore(0, a)
            return(0, 32)
        }
    }
}

/// Aave with everything around its pool, which is a proxy whose code can be changed.
contract World {
    bytes32 constant CODE = 0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc;
    string constant ARTIFACT = "code/ILendingPool.json";
    uint256 constant COINS = 5;

    PoolAddressesProvider provider;
    ACLManager roles;
    Prices prices;
    Guard guard;
    Receiver receiver;
    address configurator;
    address original;
    address ours;
    address pool;
    address[4] parts;
    address strategy;
    address otherStrategy;
    Coin[COINS] coins;
    address[4] users;

    function linked() internal returns (bytes memory code) {
        string memory text = vm.readFile(ARTIFACT);
        code = bytes(vm.parseJsonString(text, ".bytecode.object"));
        string[4] memory names = ["Supplying", "Borrowing", "Flashing", "Liquidating"];
        for (uint256 i; i < 4; ++i) {
            parts[i] = create(vm.getCode(string(abi.encodePacked("code/ILendingPool", names[i], ".json"))));
            // Each part's address is in the code once.
            string memory key = string(abi.encodePacked(".bytecode.linkReferences['src/contract.rt'].", names[i]));
            require(!vm.keyExistsJson(text, string(abi.encodePacked(key, "[1]"))), "a part is named twice");
            uint256 place = vm.parseJsonUint(text, string(abi.encodePacked(key, "[0].start")));
            bytes memory name = bytes(vm.toString(parts[i]));
            for (uint256 j; j < 40; ++j) code[2 + 2 * place + j] = name[2 + j];
        }
        code = vm.parseBytes(string(code));
    }

    function create(bytes memory code) internal returns (address made) {
        assembly {
            made := create(0, add(code, 32), mload(code))
        }
        require(made != address(0), "not created");
    }

    function use(address code) internal {
        vm.store(pool, CODE, bytes32(uint256(uint160(code))));
    }

    /// The contracts that don't depend on the pool.
    function around() internal {
        provider = new PoolAddressesProvider("test", address(this));
        provider.setACLAdmin(address(this));
        roles = new ACLManager(provider);
        provider.setACLManager(address(roles));
        roles.addPoolAdmin(address(this));
        roles.addEmergencyAdmin(address(this));
        roles.addRiskAdmin(address(this));
        prices = new Prices();
        guard = new Guard();
        receiver = new Receiver();
        provider.setPriceOracle(address(prices));
        original = address(new Pool(provider));
        ours = create(abi.encodePacked(linked(), abi.encode(provider)));
        for (uint256 i; i < 4; ++i) users[i] = address(uint160(0x1111 * (i + 1)));
        strategy = address(
            new DefaultReserveInterestRateStrategy(
                provider, 0.8e27, 0.01e27, 0.04e27, 0.75e27, 0.02e27, 0.75e27, 0.01e27, 0.08e27, 0.2e27
            )
        );
        otherStrategy = address(
            new DefaultReserveInterestRateStrategy(provider, 0.45e27, 0, 0.07e27, 3e27, 0.07e27, 3e27, 0.02e27, 0.05e27, 0.1e27)
        );
        uint8[COINS] memory digits = [18, 6, 8, 18, 0];
        for (uint256 i; i < COINS; ++i) coins[i] = new Coin(digits[i]);
    }

    /// The pool itself, with four assets.
    function start(address code) internal {
        provider.setPoolImpl(code);
        pool = provider.getPool();
        provider.setPoolConfiguratorImpl(address(new PoolConfigurator()));
        configurator = provider.getPoolConfigurator();
        ConfiguratorInputTypes.InitReserveInput[] memory list = new ConfiguratorInputTypes.InitReserveInput[](4);
        address a = address(new AToken(IPool(pool)));
        address s = address(new StableDebtToken(IPool(pool)));
        address v = address(new VariableDebtToken(IPool(pool)));
        for (uint256 i; i < 4; ++i) {
            list[i].aTokenImpl = a;
            list[i].stableDebtTokenImpl = s;
            list[i].variableDebtTokenImpl = v;
            list[i].underlyingAssetDecimals = coins[i].decimals();
            list[i].interestRateStrategyAddress = i == 2 ? otherStrategy : strategy;
            list[i].underlyingAsset = address(coins[i]);
            list[i].treasury = address(0x7ea5);
        }
        PoolConfigurator(configurator).initReserves(list);
    }
}
