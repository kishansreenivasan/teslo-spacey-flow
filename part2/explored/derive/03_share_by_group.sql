-- 03_share_by_group.sql  (DuneSQL)  -- NOT RUN
-- Question (c): share of Derive V3 on-chain collateral (USD) by group, daily since 2026-10-06.
-- Groups: Stablecoins (USDC, USDT, USDe, sUSDe) / ETH family / BTC family / XAUT (RWA) / DRV / Other.
--
-- Input: query 02 saved on Dune. Replace query_0000000 with its numeric id
-- (Dune "query views": SELECT * FROM query_<id>). If query views are not available
-- on your plan, paste the body of 02 (without its final ORDER BY) as a CTE named daily.

WITH daily AS (
    SELECT * FROM query_0000000          -- <- id of 02_daily_balance.sql
),
by_group AS (
    SELECT day, grp,
           SUM(balance_usd)                                   AS usd,
           COUNT_IF(balance_usd IS NULL AND balance_units > 0) AS unpriced_tokens
    FROM daily
    GROUP BY 1, 2
)
SELECT
    day,
    grp,
    usd,
    usd / SUM(usd) OVER (PARTITION BY day)  AS share_of_priced_usd,
    unpriced_tokens                          -- >0 means the share understates this group
FROM by_group
ORDER BY day, usd DESC;

-- Chart: stacked area (or 100% stacked bar, weekly) of share_of_priced_usd by grp.
-- Headline table: latest day only:
-- SELECT grp, usd, share_of_priced_usd FROM <above> WHERE day = (SELECT MAX(day) FROM daily);
