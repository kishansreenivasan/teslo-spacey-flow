-- 04_sanity_checks.sql  (DuneSQL, free tables)  -- NOT RUN
-- Run each block separately.

-- (1) Exact balance per token in SPOT_VAULT, uint256 arithmetic, at a fixed block.
--     Compare each row to Etherscan: token page -> Contract -> Read -> balanceOf(
--     0x2e7dF4fAf35a1599979C7E764444e112d936ec42) at the same block (or the
--     Etherscan "Token Holdings" view of the SpotVault address). Must match exactly;
--     a mismatch means a rebasing token, a missed transfer, or a non-standard event.
WITH x AS (
    SELECT contract_address AS token,
           SUM(CASE WHEN "to"   = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42 THEN CAST(value AS int256) ELSE 0 END)
         - SUM(CASE WHEN "from" = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42 THEN CAST(value AS int256) ELSE 0 END) AS bal_raw
    FROM erc20_ethereum.evt_Transfer
    WHERE (  "to" = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42
          OR "from" = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42)
      AND evt_block_number <= 99999999          -- <- set to the block you check on Etherscan
    GROUP BY 1
)
SELECT x.token, e.symbol, e.decimals, x.bal_raw
FROM x LEFT JOIN tokens.erc20 e ON e.blockchain = 'ethereum' AND e.contract_address = x.token
WHERE x.bal_raw <> 0
ORDER BY e.symbol;

-- (2) Tokens in custody that are NOT in the AssetRegistered list (query 00) -> dust,
--     airdrops or spam sent to the vault; exclude them from the shares and say so.

-- (3) Migration lump: largest inflows into SPOT_VAULT in the first days of V3.
--     Expect large one-off transfers from Derive V2 / Derive Chain bridge escrows
--     around 2026-10-06. Label them in the chart; they are migrated collateral,
--     not new deposits.
SELECT evt_block_time, evt_tx_hash, contract_address AS token, "from", CAST(value AS double) AS raw_value
FROM erc20_ethereum.evt_Transfer
WHERE "to" = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42
  AND evt_block_time BETWEEN TIMESTAMP '2026-09-25' AND TIMESTAMP '2026-10-13'
ORDER BY raw_value DESC
LIMIT 50;

-- (4) Deposits seen by the ActionManager: one PublicActionQueued per deposit / withdraw.
--     topic0 = keccak256("PublicActionQueued(uint256,address,uint64,bytes,bytes32)")
--            = 0xea5d2d4aa41b860cc464a7033c748b8a87630dac2abbd1ce7db29afd94154c76
--     topic3 = actionType; compare with DEPOSIT_TYPE / DEPOSIT_TO_NEW_SUBACCOUNT_TYPE /
--     WITHDRAWAL_TYPE (read the constants on Etherscan: ActionManager -> Read as Proxy).
--     Daily count of deposits should track the count of inflow transfers into custody.
SELECT CAST(block_time AS date) AS day,
       bytearray_to_uint256(topic3) AS action_type,
       COUNT(*) AS n
FROM ethereum.logs
WHERE contract_address = 0xE366CcA474968e33b777E13905829A3b800CFAD3
  AND topic0 = 0xea5d2d4aa41b860cc464a7033c748b8a87630dac2abbd1ce7db29afd94154c76
GROUP BY 1, 2
ORDER BY 1, 2;

-- (5) Withdrawals paid out: WithdrawalOutbox WithdrawalPaid(bytes32 indexed id,
--     address indexed asset, address indexed recipient, uint128 paid, uint128 remaining)
--     topic0 = 0xf2943ca98348eb40458ae53edc880f453b41be578afa1bdb8803c1de6d5565d9
--     Sum of paid per asset should match outflows from custody (asset here is the
--     protocol spot asset; map to token with query 00).

-- (6) Native ETH held by the custody contracts (deposits revert on native ETH per the
--     ABI error NativeEthDirectDepositNotSupported, but the outbox has receive()).
--     Check on Etherscan: the ETH balance shown on each contract page should be ~0.
