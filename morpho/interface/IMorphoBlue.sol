// SPDX-License-Identifier: GPL-2.0-or-later
// After `IMorpho`, `EventsLib`, `IMorphoCallbacks`, `IIrm` and `IOracle` of Morpho Blue, Copyright 2023 Morpho Association.
pragma solidity ^0.8.19;

type Id is bytes32;

struct MarketParams {
    address loanToken;
    address collateralToken;
    address oracle;
    address irm;
    uint256 lltv;
}

struct Position {
    uint256 supplyShares;
    uint128 borrowShares;
    uint128 collateral;
}

struct Market {
    uint128 totalSupplyAssets;
    uint128 totalSupplyShares;
    uint128 totalBorrowAssets;
    uint128 totalBorrowShares;
    uint128 lastUpdate;
    uint128 fee;
}

struct Authorization {
    address authorizer;
    address authorized;
    bool isAuthorized;
    uint256 nonce;
    uint256 deadline;
}

struct Signature {
    uint8 v;
    bytes32 r;
    bytes32 s;
}

interface IMorphoBlue {
    event SetOwner(address indexed newOwner);

    event SetFee(Id indexed id, uint256 newFee);

    event SetFeeRecipient(address indexed newFeeRecipient);

    event EnableIrm(address indexed irm);

    event EnableLltv(uint256 lltv);

    event CreateMarket(Id indexed id, MarketParams marketParams);

    event Supply(Id indexed id, address indexed caller, address indexed onBehalf, uint256 assets, uint256 shares);

    event Withdraw(
        Id indexed id,
        address caller,
        address indexed onBehalf,
        address indexed receiver,
        uint256 assets,
        uint256 shares
    );

    event Borrow(
        Id indexed id,
        address caller,
        address indexed onBehalf,
        address indexed receiver,
        uint256 assets,
        uint256 shares
    );

    event Repay(Id indexed id, address indexed caller, address indexed onBehalf, uint256 assets, uint256 shares);

    event SupplyCollateral(Id indexed id, address indexed caller, address indexed onBehalf, uint256 assets);

    event WithdrawCollateral(
        Id indexed id, address caller, address indexed onBehalf, address indexed receiver, uint256 assets
    );

    event Liquidate(
        Id indexed id,
        address indexed caller,
        address indexed borrower,
        uint256 repaidAssets,
        uint256 repaidShares,
        uint256 seizedAssets,
        uint256 badDebtAssets,
        uint256 badDebtShares
    );

    event FlashLoan(address indexed caller, address indexed token, uint256 assets);

    event SetAuthorization(
        address indexed caller, address indexed authorizer, address indexed authorized, bool newIsAuthorized
    );

    event IncrementNonce(address indexed caller, address indexed authorizer, uint256 usedNonce);

    event AccrueInterest(Id indexed id, uint256 prevBorrowRate, uint256 interest, uint256 feeShares);

    function DOMAIN_SEPARATOR() external view returns (bytes32);

    function owner() external view returns (address);

    function feeRecipient() external view returns (address);

    function isIrmEnabled(address irm) external view returns (bool);

    function isLltvEnabled(uint256 lltv) external view returns (bool);

    function isAuthorized(address authorizer, address authorized) external view returns (bool);

    function nonce(address authorizer) external view returns (uint256);

    function setOwner(address newOwner) external;

    function enableIrm(address irm) external;

    function enableLltv(uint256 lltv) external;

    function setFee(MarketParams memory marketParams, uint256 newFee) external;

    function setFeeRecipient(address newFeeRecipient) external;

    function createMarket(MarketParams memory marketParams) external;

    function supply(
        MarketParams memory marketParams,
        uint256 assets,
        uint256 shares,
        address onBehalf,
        bytes memory data
    ) external returns (uint256 assetsSupplied, uint256 sharesSupplied);

    function withdraw(
        MarketParams memory marketParams,
        uint256 assets,
        uint256 shares,
        address onBehalf,
        address receiver
    ) external returns (uint256 assetsWithdrawn, uint256 sharesWithdrawn);

    function borrow(
        MarketParams memory marketParams,
        uint256 assets,
        uint256 shares,
        address onBehalf,
        address receiver
    ) external returns (uint256 assetsBorrowed, uint256 sharesBorrowed);

    function repay(
        MarketParams memory marketParams,
        uint256 assets,
        uint256 shares,
        address onBehalf,
        bytes memory data
    ) external returns (uint256 assetsRepaid, uint256 sharesRepaid);

    function supplyCollateral(MarketParams memory marketParams, uint256 assets, address onBehalf, bytes memory data)
        external;

    function withdrawCollateral(MarketParams memory marketParams, uint256 assets, address onBehalf, address receiver)
        external;

    function liquidate(
        MarketParams memory marketParams,
        address borrower,
        uint256 seizedAssets,
        uint256 repaidShares,
        bytes memory data
    ) external returns (uint256, uint256);

    function flashLoan(address token, uint256 assets, bytes calldata data) external;

    function setAuthorization(address authorized, bool newIsAuthorized) external;

    function setAuthorizationWithSig(Authorization calldata authorization, Signature calldata signature) external;

    function accrueInterest(MarketParams memory marketParams) external;

    function extSloads(bytes32[] memory slots) external view returns (bytes32[] memory);

    function position(Id id, address user)
        external
        view
        returns (uint256 supplyShares, uint128 borrowShares, uint128 collateral);

    function market(Id id)
        external
        view
        returns (
            uint128 totalSupplyAssets,
            uint128 totalSupplyShares,
            uint128 totalBorrowAssets,
            uint128 totalBorrowShares,
            uint128 lastUpdate,
            uint128 fee
        );

    function idToMarketParams(Id id)
        external
        view
        returns (address loanToken, address collateralToken, address oracle, address irm, uint256 lltv);
}

interface ICallbacks {
    function onMorphoSupply(uint256 assets, bytes calldata data) external;

    function onMorphoSupplyCollateral(uint256 assets, bytes calldata data) external;

    function onMorphoRepay(uint256 assets, bytes calldata data) external;

    function onMorphoLiquidate(uint256 repaidAssets, bytes calldata data) external;

    function onMorphoFlashLoan(uint256 assets, bytes calldata data) external;
}

interface IIrm {
    function borrowRate(MarketParams memory marketParams, Market memory market) external returns (uint256);
}

interface IOracle {
    function price() external view returns (uint256);
}
