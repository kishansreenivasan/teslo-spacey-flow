-- 00_asset_registry.sql  (DuneSQL, free table: ethereum.logs)  -- NOT RUN
-- Purpose: let the chain itself say which ERC20 backs each Derive V3 spot asset
-- and which vault custodies it.
--
-- WithdrawalOutbox (proxy 0x7c743D79C9C595cE332314503d84cBBb4E85FA63, impl
-- 0xda213F6af45A7d6Dc728BAB03fA4a1d81ff2B418; ABI published in
-- github.com/derivexyz/derive-py derive_py/data/abis/ethereum/) emits
--   event AssetRegistered(address indexed asset, address indexed token,
--                         address indexed vault, uint8 decimals)
-- topic0 = keccak256("AssetRegistered(address,address,address,uint8)")
--        = 0xff7417903c2cb5ebcca498edaad5a116d4b2e934bd25ccf5d79fdaff2dd2f22d
--   (computed locally; same keccak code reproduces the well-known ERC20
--    Transfer topic 0xddf252ad...b3ef, so the hash routine is correct)
-- registerAsset can be called again for the same asset, so keep the latest row.

WITH reg AS (
    SELECT
        block_time,
        tx_hash,
        bytearray_substring(topic1, 13, 20) AS spot_asset,   -- protocol asset id (what deposit() takes)
        bytearray_substring(topic2, 13, 20) AS token,        -- underlying ERC20
        bytearray_substring(topic3, 13, 20) AS vault,        -- custody contract (SpotVault)
        bytearray_to_uint256(data)          AS token_decimals,
        ROW_NUMBER() OVER (PARTITION BY topic1 ORDER BY block_number DESC, index DESC) AS rn
    FROM ethereum.logs
    WHERE contract_address = 0x7c743D79C9C595cE332314503d84cBBb4E85FA63
      AND topic0 = 0xff7417903c2cb5ebcca498edaad5a116d4b2e934bd25ccf5d79fdaff2dd2f22d
)
SELECT
    r.block_time AS registered_at,
    r.spot_asset,
    r.token,
    t.symbol,
    t.decimals      AS decimals_tokens_erc20,
    r.token_decimals AS decimals_in_event,      -- should equal decimals_tokens_erc20
    r.vault,
    r.vault = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42 AS vault_is_documented_spot_vault,
    r.tx_hash
FROM reg r
LEFT JOIN tokens.erc20 t
       ON t.blockchain = 'ethereum' AND t.contract_address = r.token
WHERE r.rn = 1
ORDER BY r.block_time;

-- SpotVault (0x2e7dF4fAf35a1599979C7E764444e112d936ec42, impl 0x5D6d9D01...38245)
-- also emits TokenApproved(address indexed token)
-- topic0 = 0x5f5916d70d5479c1795a9d461360dfa5c673bc37904c8ab4fcbdc970b9e90f3d
-- Cross-check: the set of tokens below should match the AssetRegistered tokens.
-- SELECT block_time, bytearray_substring(topic1, 13, 20) AS token
-- FROM ethereum.logs
-- WHERE contract_address = 0x2e7dF4fAf35a1599979C7E764444e112d936ec42
--   AND topic0 = 0x5f5916d70d5479c1795a9d461360dfa5c673bc37904c8ab4fcbdc970b9e90f3d
-- ORDER BY block_time;
