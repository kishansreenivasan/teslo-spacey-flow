-- 01_current_balance_by_holder.sql  (DuneSQL, free tables: erc20_ethereum.evt_Transfer,
-- tokens.erc20)  -- NOT RUN
-- Question (a): which Derive V3 contract actually holds the tokens, and how much of each?
-- Docs do not say which contract custodies deposits, so measure all five
-- documented mainnet contracts and let the numbers decide.
-- Balance = all-time sum(in) - sum(out) of ERC20 Transfer events (no date filter,
-- so pre-V3 history is included and the result is a true current balance).

WITH holders (holder, holder_name) AS (
    VALUES
    (0x2e7dF4fAf35a1599979C7E764444e112d936ec42, 'SPOT_VAULT'),
    (0xE366CcA474968e33b777E13905829A3b800CFAD3, 'ACTION_MANAGER'),
    (0xd330145C17fB6EF2a21ACf1275Ce683A305F58BB, 'VAPP'),
    (0x7c743D79C9C595cE332314503d84cBBb4E85FA63, 'WITHDRAWAL_OUTBOX'),
    (0xFec48bBC648bd2284520d862Ec67fc68F709915e, 'WITHDRAW_FACTORY')
),
flows AS (
    SELECT t.contract_address AS token, h.holder_name,  CAST(t.value AS double) AS raw_delta
    FROM erc20_ethereum.evt_Transfer t
    JOIN holders h ON t."to" = h.holder
    UNION ALL
    SELECT t.contract_address, h.holder_name, -CAST(t.value AS double)
    FROM erc20_ethereum.evt_Transfer t
    JOIN holders h ON t."from" = h.holder
)
SELECT
    f.holder_name,
    f.token,
    e.symbol,
    e.decimals,
    SUM(f.raw_delta)                           AS balance_raw,
    SUM(f.raw_delta) / POWER(10, e.decimals)   AS balance_units,
    COUNT(*)                                   AS n_transfers
FROM flows f
LEFT JOIN tokens.erc20 e
       ON e.blockchain = 'ethereum' AND e.contract_address = f.token
GROUP BY 1, 2, 3, 4
HAVING ABS(SUM(f.raw_delta)) > 0
ORDER BY f.holder_name, balance_units DESC;

-- Expected (hypothesis, to be confirmed by this query): nearly all balances sit in
-- SPOT_VAULT; ACTION_MANAGER should be ~0 if deposits are forwarded immediately.
-- If ACTION_MANAGER holds material balances, include it in the custody set in 02/03.
-- Note: CAST to double loses precision on 18-decimal tokens beyond ~15 significant
-- digits; fine for shares, use uint256 arithmetic for the balanceOf check in 04.
