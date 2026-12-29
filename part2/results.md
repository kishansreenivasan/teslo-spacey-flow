# Part 2 results: first real data run (29 Dec 2026)

Run on Kishan's Mac, 29 Dec 2026, about 22:10 to 23:10 UTC. Every number below was read from the
source named next to it. None are estimated. The raw responses are in the `cache/` folders.

## A. Weekend perp move vs Monday (trade.xyz on Hyperliquid)

**Data.** `POST https://api.hyperliquid.xyz/info` `candleSnapshot`, 1h and 2h candles, 5000 per request,
fetched 2026-12-29T22:12:04Z. Raw files are in `weekend/cache/`. They were fetched with curl, because Python wasn't
installed yet, and saved in the same wrapper format `weekend.py` writes. Every table below comes from `--offline` runs.

**Format check.** The real response is `{"t","T","s","i","o","c","h","l","v","n"}`. All values are strings
except t, T and n. `T = t + interval - 1 ms`. The script uses `t + interval` as the candle end, which is the
same boundary. No hours are left out: every file has 0 gaps between consecutive `t`, and the smallest trade
count `n` is 9 or more. So the script needed no change. Its 10 unit tests pass on Python 3.9.6.

**Main run:** `python3 weekend.py --offline --coins xyz:XYZ100,xyz:SP500,xyz:NVDA,xyz:GOLD --intervals 1h,2h`
(1h where available, from 4 Jun 2026; 2h before that).

| Market | Weekends | First | corr(W,T) | Slope T on W [95% boot CI] | Sign hit | Share priced in | corr(W, after-reopen) | corr(W_int, T) | Near bound |
|---|---|---|---|---|---|---|---|---|---|
| XYZ100 | 59 | 14 Nov 2025 | 0.49 | 1.01 [0.27, 1.76] | 59% | 0.24 | 0.00 | 0.42 | 0 |
| SP500 | 41 | 20 Mar 2026 | 0.43 | 0.87 [0.10, 2.02] | 59% | 0.21 | −0.08 | 0.33 | 0 |
| NVDA | 59 | 14 Nov 2025 | 0.65 | 2.16 [0.33, 3.73] | 68% | 0.20 | 0.41 | 0.31 | 0 |
| GOLD | 53 | 26 Dec 2025 | 0.58 | 1.23 [0.66, 1.82] | 62% | 0.27 | 0.14 | 0.56 | 0 |

**Column definitions.** W = A2/A0 − 1, from the Friday close to the last trade before external pricing resumes.
T = A3/A0 − 1, from the Friday close to Monday 11:00 ET. W_int starts at A1, the end of external pricing,
so it is the move made only on the perp. Mean |W| vs mean |T|: XYZ100 0.47% vs 1.00%, SP500 0.33% vs 0.68%,
NVDA 1.01% vs 2.10%, GOLD 0.62% vs 1.36%.

**Robustness.**

| Run | XYZ100 | SP500 | NVDA | GOLD |
|---|---|---|---|---|
| 1h only (30 weekends each, Jun–Dec 2026): corr / slope [CI] | 0.55 / 1.63 [−0.24, 2.88] | 0.62 / 1.85 [0.19, 3.21] | 0.74 / 3.05 [−0.07, 4.62] | 0.46 / 1.25 [0.19, 2.42] |
| 1h+2h, long weekends dropped: n, corr / slope [CI] | 51, 0.45 / 1.01 [0.03, 1.86] | 35, 0.43 / 0.90 [−0.05, 2.22] | 51, 0.68 / 2.39 [0.24, 3.89] | 45, 0.58 / 1.34 [0.65, 2.07] |

**Discovery bound.** No weekend in any market came within 90% of the bound. The largest |W_int| was
XYZ100 1.72% (10 Apr 2026, bound 3.5%), SP500 1.74% (10 Apr 2026, bound 2.0%, so 87% of it),
NVDA 3.66% (6 Nov 2026, bound 10%) and GOLD 2.49% (27 Feb 2026, bound 4%).

**What it says (draft, for Kishan to judge).** The weekend price points the right way about 60–68% of the time.
The slope is near or above 1 and its CI excludes 0 in the main run. But W is only about a fifth of the eventual
Friday→Monday move. So the weekend perp is a noisy but unbiased direction signal, not a full price. For NVDA, part of
W is Friday after-hours, 16:00–20:00 ET, when external pricing is still live. Its perp-only W_int correlates
with T at just 0.31. n is small, the 1h-only CIs for XYZ100 and NVDA include 0, and XYZ100 and SP500 are close to
the same bet.

**How each number was checked**
- I checked the anchor times by hand for every XYZ100 weekend from 23 Oct to 24 Dec 2026, in `site/weekend_pairs.csv`:
  - EDT weekends: 20:00 / 21:00 / Sun 22:00 / Mon 15:00 UTC.
  - EST weekends: 21:00 / 22:00 / Sun 23:00 / Mon 16:00 UTC.
  - The 1 Nov DST switch and the early closes on 27 Nov and 24 Dec (18:00 UTC) are correct.
- Gaps, OHLC consistency and `T − t` were checked over all 8 cache files. The loader warned about no OHLC rows.
- **Not done:** comparing one candle with the app.hyperliquid.xyz chart. The page asks the visitor to accept a
  HIP-3 deployer disclaimer, and it also shows a restricted-jurisdiction banner for this connection. I did not
  accept the disclaimer. Kishan can open XYZ100 at 1h and compare, for example, the candle ending
  2026-12-21 16:00 UTC (close 27,816).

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

## Mistakes caught during the run

1. **Wrong Chainlink XAU/USD address.** I typed it from memory. The script's `description()` check returned
   empty and stopped the run. I replaced it with the address ENS returns for `xau-usd.data.eth`, which reports
   "XAU / USD".
2. **An RPC sent empty answers that were read as zero.**
   - From block about 26,717,953 (26 Dec), cloudflare-eth.com answered `"0x"` to some `balanceOf` calls.
   - The first version read `"0x"` as zero. That produced a fake 26 Dec drop, from $105.9M to $74.6M, and
     then a crash on 27 Dec.
   - Fix: an empty `eth_call` is now an error that is retried on another node. Tokens are skipped before their
     registration block.
   - Only 23 such answers existed, all from Cloudflare on 26–27 Dec. I reran with the corrected code and 26 Dec
     is $104.6M.
3. Python and git were missing on the machine. Kishan installed Apple's Command Line Tools.

## Limits

- Stablecoins are priced at $1, BTC wrappers at BTC/USD and stETH at 1 ETH.
- Off-chain FalconX collateral is not visible here.
- A balance is all user funds held at Derive. It is not only options margin.
