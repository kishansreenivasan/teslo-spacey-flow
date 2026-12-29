# Derive V3 custody (explored, not part of the submission)

## B. Derive V3 custody on Ethereum

**Data.** `derive/derive_rpc.py`, standard library only, using free public RPCs:
- latest state from publicnode;
- historical `eth_call` from cloudflare-eth, Tenderly public, dRPC and Merkle (publicnode needs a token for archive calls);
- `eth_getLogs` in 1500-block chunks from Tenderly.

The calls are in `derive/cache/rpc_slim.jsonl.gz` (6,933 entries; block headers cut to number, timestamp and hash;
the full log is 21 MB and isn't committed). Outputs: `derive/out/derive.json`, `daily.csv`, `index.html`.

**Contracts and registry.**
- All five contracts were deployed at blocks 26,097,577–26,097,583. WithdrawFactory came later, at 26,126,021.
- The WithdrawalOutbox emitted 27 `AssetRegistered` logs, and **all 27 name vault = SpotVault 0x2e7dF4fA…ec42**.
- The README's topic0 matches keccak256 of the signature, computed by the script's own keccak. That keccak is
  self-checked against the ERC20 Transfer topic.
- Every registered decimals value matches the token's `decimals()`.
- Registered beyond the README table:
  - AUSD, hemiBTC, kHYPE, LIT;
  - four Strands.DACAP.BitGo tokens on 8 Oct: USDC and USDT;
  - four more on 24 Dec: USDC, USDT, ETH and BTC.

**Which contract holds the tokens.**
- SpotVault holds everything.
- ActionManager holds 10,000 USDC and 0.33 ETH.
- WithdrawFactory holds 0.43 ETH.
- VApp and WithdrawalOutbox hold nothing.
- So the README's inference was right. The Rust SDK's `MAINNET_SPOT_VAULT` (the outbox address) is wrong.

**Latest block 26,738,916 (2026-12-29 22:21 UTC), SpotVault balances**

| Token | Units | USD price (source) | USD |
|---|---|---|---|
| USDC | 30,970,432.10 | 1 (assumed) | 30,970,432 |
| wstETH | 11,379.45 | stEthPerToken × Chainlink ETH/USD | 21,946,283 |
| WBTC | 371.57 | Chainlink BTC/USD | 17,824,774 |
| WETH | 4,746.89 | Chainlink ETH/USD 1,538.82 | 7,304,594 |
| sUSDe | 4,329,649.43 | convertToAssets × 1 | 5,481,694 |
| USDT | 4,104,027.05 | 1 (assumed) | 4,104,027 |
| cbBTC_B | 83.80 | BTC/USD | 4,019,779 |
| weETH | 1,736.15 | getRate × ETH/USD | 2,970,049 |
| cbBTC | 39.26 | BTC/USD 47,971.27 | 1,883,554 |
| XAUT | 206.76 | Chainlink XAU/USD 3,543.37 | 732,633 |
| LBTC | 14.01 | BTC/USD | 671,997 |
| USDe | 171,215.94 | 1 (assumed) | 171,216 |
| wSOL | 140.70 | Chainlink SOL/USD 59.78 | 8,411 |
| AUSD | 20.17 | 1 (assumed) | 20 |
| ActionManager USDC | 10,000 | 1 | 10,000 |

**Not priced** (no on-chain price, so left out of the shares):
- DRV: 103,080,474
- Strands.DACAP.BitGo.USDC: 8,782,315
- Strands.DACAP.BitGo.USDT: 1,402,011
- kHYPE: 362,689
- LIT: 275,637
- HYPE: 190,260
- FXRP: 72,072
- jitoSOL: 236.5

The Strands tokens have no `asset()`, `convertToAssets()`, `pricePerShare()` or `getRate()`; all revert. Their
total supply sits almost entirely in SpotVault. **If they are worth face value, they add about $10.2M of stablecoin-like
collateral. That would raise the stablecoin share from 41.5% to about 47%. The main figures don't assume this.**

**Share of priced USD ($98.10M, latest block):** stablecoins 41.5%, ETH family 32.8%, BTC family 24.9%, XAUT 0.75%,
other 0.01%. DRV and Strands are 0% because they are unpriced. Shares sum to 100%.

**Daily series**, end of each UTC day, 5 Oct to 28 Dec 2026, 85 days. Balances and Chainlink prices are taken at the
same block. Source: `daily.csv`.

| Date | Total priced USD | Stables | ETH | BTC | XAUT | Strands units | DRV units |
|---|---|---|---|---|---|---|---|
| 5 Oct (pre-launch) | 0 | | | | | | |
| 6 Oct | 36.1M | 87.5% | 4.3% | 6.8% | 1.3% | 0 | 0 |
| 15 Oct (peak) | 131.5M | 29.2% | 42.6% | 27.8% | 0.4% | 5.40M | 93.3M |
| 31 Oct | 111.9M | 25.7% | 43.2% | 30.8% | 0.4% | 9.28M | 90.4M |
| 15 Nov | 108.5M | 47.4% | 25.6% | 26.2% | 0.8% | 9.28M | 87.5M |
| 30 Nov | 101.7M | 48.7% | 26.4% | 24.1% | 0.7% | 9.78M | 90.3M |
| 15 Dec | 102.5M | 54.5% | 25.6% | 19.1% | 0.7% | 10.18M | 88.7M |
| 28 Dec | 103.4M | 43.3% | 31.9% | 24.1% | 0.7% | 10.18M | 103.3M |

Mean daily share over the period: stablecoins 43.8%, ETH 29.7%, BTC 25.8%, XAUT 0.7%. Balances went from 0 on 5 Oct
to $131.5M on 15 Oct, which fits the migration of V2 balances in the first ten days. Part of the later fall in
USD is price: ETH/USD was 2,698 on 6 Oct and 1,539 at the end.

**How each number was checked**
- USDC on SpotVault at the latest block: a separate curl `balanceOf` to publicnode gave 0x1c2add9a996e =
  30,970,432.100718 USDC, the same as the script.
- Chainlink feeds: each address is resolved from ENS (`eth-usd.data.eth` etc.), and the script checks `description()`
  at run time. ETH/USD 1,538.82 and BTC/USD 47,971.27 at the latest block, against the Gemini exchange ticker a few
  minutes later: 1,535.77 and 48,062.42. The gap is under 0.2% for both.
- The custody contract comes from both `AssetRegistered.vault` and the balances on all five contracts.
- Day blocks: for each day, the script checks that block N's timestamp is at or before 23:59:59 UTC and that block
  N+1's is after it.

