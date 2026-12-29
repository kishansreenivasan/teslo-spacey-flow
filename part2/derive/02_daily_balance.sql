-- 02_daily_balance.sql  (DuneSQL, free tables: erc20_ethereum.evt_Transfer,
-- tokens.erc20, prices.day)  -- NOT RUN
-- Question (b): daily end-of-day balance per token held in Derive V3 custody since
-- V3 went live (2026-10-06), in token units and USD.
-- Custody set: SPOT_VAULT (+ ACTION_MANAGER in case 01 shows it holds funds).
-- Running balance starts from all-time history, then is displayed from 2026-10-06.

WITH custody (holder) AS (
    VALUES
    (0x2e7dF4fAf35a1599979C7E764444e112d936ec42),   -- SPOT_VAULT
    (0xE366CcA474968e33b777E13905829A3b800CFAD3)    -- ACTION_MANAGER (drop if 01 shows ~0)
),
-- Label/group map. Addresses: see README "Token addresses" (each cross-checked or flagged).
-- price_token = Ethereum contract whose prices.day series values this token.
tokenmap (token, label, grp, price_token) AS (
    VALUES
    (0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48, 'USDC',    'Stablecoins', 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48),
    (0xdAC17F958D2ee523a2206206994597C13D831ec7, 'USDT',    'Stablecoins', 0xdAC17F958D2ee523a2206206994597C13D831ec7),
    (0x4c9EDD5852cd905f086C759E8383e09bff1E68B3, 'USDe',    'Stablecoins', 0x4c9EDD5852cd905f086C759E8383e09bff1E68B3),
    (0x9D39A5DE30e57443BfF2A8307A4256c8797A3497, 'sUSDe',   'Stablecoins', 0x9D39A5DE30e57443BfF2A8307A4256c8797A3497),
    (0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2, 'WETH',    'ETH family',  0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2),
    (0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0, 'wstETH',  'ETH family',  0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0),
    (0xCd5fE23C85820F7B72D0926FC9b05b43E359b7ee, 'weETH',   'ETH family',  0xCd5fE23C85820F7B72D0926FC9b05b43E359b7ee),
    (0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599, 'WBTC',    'BTC family',  0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599),
    (0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf, 'cbBTC',   'BTC family',  0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf),
    (0x2e3023ca882Ee359EBfa69b740bE318dF1B5cD7c, 'cbBTC_B (Derive OFT from Base)', 'BTC family', 0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf),
    (0x8236a87084f8B84306f72007F36F2618A5634494, 'LBTC',    'BTC family',  0x8236a87084f8B84306f72007F36F2618A5634494),
    (0x68749665FF8D2d112Fa859AA293F07A622782F38, 'XAUT',    'XAUT (RWA)',  0x68749665FF8D2d112Fa859AA293F07A622782F38),
    (0xB1D1eae60EEA9525032a6DCb4c1CE336a1dE71BE, 'DRV',     'DRV',         0xB1D1eae60EEA9525032a6DCb4c1CE336a1dE71BE)
    -- HYPE/SOL/jitoSOL/FXRP Derive OFTs (see README) fall into 'Other / unmapped'.
),
deltas AS (
    SELECT CAST(t.evt_block_time AS date) AS day, t.contract_address AS token,  CAST(t.value AS double) AS raw_delta
    FROM erc20_ethereum.evt_Transfer t WHERE t."to"   IN (SELECT holder FROM custody)
      AND t."from" NOT IN (SELECT holder FROM custody)          -- ignore internal moves between custody contracts
    UNION ALL
    SELECT CAST(t.evt_block_time AS date), t.contract_address, -CAST(t.value AS double)
    FROM erc20_ethereum.evt_Transfer t WHERE t."from" IN (SELECT holder FROM custody)
      AND t."to"   NOT IN (SELECT holder FROM custody)
),
daily_delta AS (
    SELECT day, token, SUM(raw_delta) AS raw_delta FROM deltas GROUP BY 1, 2
),
tokens_seen AS (SELECT DISTINCT token FROM daily_delta),
calendar AS (
    SELECT d AS day
    FROM UNNEST(SEQUENCE((SELECT MIN(day) FROM daily_delta), CURRENT_DATE, INTERVAL '1' DAY)) AS c(d)
),
grid AS (
    SELECT c.day, s.token, COALESCE(dd.raw_delta, 0) AS raw_delta
    FROM calendar c CROSS JOIN tokens_seen s
    LEFT JOIN daily_delta dd ON dd.day = c.day AND dd.token = s.token
),
running AS (
    SELECT day, token,
           SUM(raw_delta) OVER (PARTITION BY token ORDER BY day ROWS UNBOUNDED PRECEDING) AS bal_raw
    FROM grid
)
SELECT
    r.day,
    r.token,
    COALESCE(m.label, e.symbol, CAST(r.token AS varchar)) AS label,
    COALESCE(m.grp, 'Other / unmapped')                    AS grp,
    r.bal_raw / POWER(10, e.decimals)                      AS balance_units,
    p.price                                                AS price_usd,
    r.bal_raw / POWER(10, e.decimals) * p.price            AS balance_usd
FROM running r
LEFT JOIN tokenmap m   ON m.token = r.token
LEFT JOIN tokens.erc20 e ON e.blockchain = 'ethereum' AND e.contract_address = r.token
LEFT JOIN prices.day p ON p.blockchain = 'ethereum'
                      AND p.contract_address = COALESCE(m.price_token, r.token)
                      AND CAST(p.timestamp AS date) = r.day
WHERE r.day >= DATE '2026-10-06'
ORDER BY r.day, balance_usd DESC NULLS LAST;

-- Checks to run alongside:
--  * rows with price_usd IS NULL -> token not covered by prices.day (likely XAUT/DRV/OFTs);
--    fall back to prices.usd (minute) averaged per day, or report units only and say so.
--  * if prices.day column names differ in your Dune workspace, check the table schema
--    in the data explorer (expected: blockchain, contract_address, symbol, price, timestamp).
