# Weekend stock perps, price discovery or noise?

## Why I asked this

On 29 December 2026 a federal judge in New York, Lorna Schofield, halted the CFTC's approval of single-stock perpetual futures on Kalshi, Coinbase Derivatives and Bitnomial, partly over risks to retail traders.[^1] Perps on the same stocks keep trading on Hyperliquid, which the order does not reach, and they trade through the weekend when the stock market is shut. That made me ask whether those weekend prices tell us anything, or are just noise.

## What I found

**Weekend perp prices are real information.** For the US 100, S&P 500 and gold perps, the weekend move was not undone when real prices returned on Sunday evening. Their scores are −0.08, −0.08 and 0.06, close to 0 and far from the −1 that noise would give. So on a Saturday the perp price is a better estimate of where the market will reopen than Friday's close.

**It is an estimate, not the answer.** The reopen hour still moves the price about as much again, in a direction the weekend did not predict. On the US 100 a typical weekend move is 0.23% and a typical reopen move 0.22%.

**The single stock is the weak spot.** NVIDIA gives back about a fifth of its weekend move in the first hour (−0.22, range −0.46 to −0.05). The index and gold perps behave like price discovery, and the one single-stock perp, the product the court halted, is the noisiest of the four. One stock and 46 weekends cannot settle it, but it is where I would look first if US venues bring single-stock perps back.

**Next.** I would turn the question around and ask whether the real market follows the perps, so that the Sunday futures open moves toward the weekend perp price. That needs the CME price beside the chain data, and more single stocks.

## The choices I made

- **The test.** I first compared the weekend move with the Friday-to-Monday move. I dropped it, because the Monday move contains the weekend move, so the two correlate even if the weekend knows nothing. I chose to ask whether the weekend move is undone once real prices return. Noise snaps back and information stays.
- **When to check.** I considered Monday's open, but by then the futures have traded all Sunday night. I chose the first hour after real pricing returns on Sunday evening, so little new news gets in. The cost is a short window.
- **The weekend window.** I start it when outside pricing stops on Friday (17:00 ET for indices and gold, 20:00 ET for NVDA), not at the 16:00 stock close, so futures and after-hours trading do not leak in. Starting at 16:00 gives the same picture.
- **Perps, not tokenized shares.** These are synthetic RWA perps, the category Dune and DefiLlama track as RWA.[^2] They give price exposure to stocks and gold, not ownership. I chose them because they trade all weekend with real depth, and because they are what the ruling is about.
- **The data.** I used Hyperliquid's public endpoint, which serves its chain's trades as hourly candles, instead of running my own node. It is free and needs no key. The cost is that it keeps only the latest 5,000 candles, so the sample is about a year.
- **What I left out.** Who trades and whether they lose money, which is the court's real concern. A comparison with the CME futures print, which is off chain. And tokenized shares, which trade too thinly at weekends to test.

## The result, the reopen test

Weekend move W = perp move from the end of external pricing on Friday (17:00 ET for indices and gold,
20:00 ET for NVDA) to the last trade before external pricing resumes. Reopen jump = perp move in the first
hour after it resumes (Sunday 18:00 to 19:00 ET, or 20:05 to 21:00 ET for NVDA). If W were noise, the jump would
undo it (slope −1). If W is information, the jump is unrelated to it (slope 0).

| Market | Weekends with reopen data | Slope of reopen jump on W [95% bootstrap] | Same, from 30 Apr 2026 (n = 30) |
|---|---|---|---|
| XYZ100 (XYZ U.S. 100 index) | 46 | −0.08 [−0.30, 0.10] | −0.02 [−0.37, 0.25] |
| SP500 | 30 | −0.08 [−0.43, 0.42] | same sample |
| GOLD | 40 | 0.06 [−0.15, 0.33] | 0.01 [−0.27, 0.27] |
| NVDA | 46 | −0.22 [−0.46, −0.05] | −0.19 [−0.49, −0.03] |

- Measuring W from the Friday 16:00 close instead gives the same picture (XYZ100 −0.06, SP500 −0.00,
  GOLD 0.10, NVDA −0.21).
- Weekend moves are small, with standard deviation 0.5% (SP500) to 0.8% (GOLD), 1.3% for NVDA. The largest
  was NVDA at 3.7%. No weekend came within 90% of trade.xyz's price cap, so the cap did not shape the result.
- 30 Apr 2026 is when trade.xyz's weekend oracle switched to a 30-minute average of its own order book.

## Why correlation and hit rate are not the evidence

My first draft read the correlation between W and the Friday-to-Monday move T (0.43 to 0.65) and the
sign hit rate (59 to 68%) as "a weak but real hint". That was a mistake. T contains W, so the two correlate
even if the weekend knows nothing extra.

| Market | Weekends | corr(W, T) | Corr if W simply sticks (shuffle null) | Sign hit | Binomial p | Always-same-sign baseline |
|---|---|---|---|---|---|---|
| XYZ100 | 59 | 0.49 | 0.49 | 35/59 | 0.19 | 51% |
| SP500 | 41 | 0.43 | 0.49 | 24/41 | 0.35 | 66% |
| GOLD | 53 | 0.58 | 0.49 | 32/52 | 0.13 | 54% |
| NVDA | 59 | 0.65 | 0.36 | 40/59 | 0.01 | 56% |

Only NVDA beats chance, and its Friday-close weekend window includes four hours of after-hours stock trading.

## Data and how each number was checked

- **Source.** Hyperliquid L1 public info endpoint, `POST https://api.hyperliquid.xyz/info`,
  `candleSnapshot` for `xyz:XYZ100`, `xyz:SP500`, `xyz:GOLD`, `xyz:NVDA`, 1-hour and 2-hour candles, fetched
  29 Dec 2026 22:12 UTC. Raw responses are in `weekend/cache/`. Free, no key.
- **Format.** Each candle has open, high, low, close, volume and trade count. Every file was checked for
  gaps between consecutive candles (none) and for high/low containing open/close.
- **Anchors.** Times are US Eastern with daylight saving handled by the IANA time zone database. NYSE
  holidays and early closes come from NYSE Group's published calendars. Anchor times were walked by hand for
  XYZ100 from October to December 2026, across the 1 Nov clock change and the early closes.
- **Reproduction.** An independent reviewer re-ran the script from the cache and got byte-identical output,
  and recomputed correlations, hit rates and the reopen slopes with separate code.
- **External check.** One candle to compare by eye is the XYZ100 1-hour candle ending 21 Dec 2026 16:00 UTC,
  close 27,816, on the trade.xyz chart.
- **Tests.** `weekend/test_weekend.py`, 13 offline tests of calendar, DST and candle-selection logic using
  labelled synthetic prices.

## Limits

- These are synthetic perps that track an index, a stock and gold, not tokenized securities.
- Samples are small, 30 to 46 weekends per market with reopen data, from one venue, in one year.
- XYZ100 and SP500 are nearly the same bet, so read them as one result.
- The reopen jump uses the perp's own price, not the CME futures print, to keep the data on chain. If the
  perp lagged its oracle, the slope would be pulled toward 0.
- Before June 2026 only 2-hour candles exist, which cannot place the reopen hour in summer and can move the
  Friday anchor an hour early in winter. Restricting to exact anchors or to 1-hour data changes little
  (XYZ100 −0.01 and −0.02).
- Candle close is the last trade, not the mark price.
- One outlier to verify. On Monday 23 Nov 2026, the perps rose sharply after the reopen (NVDA +33.6% Friday
  to Monday 11:00 ET, XYZ100 +6.8%). It does not change the main reopen test, which ends an hour after the
  Sunday reopen, but it dominates the Friday-to-Monday chart for NVDA. Check it against the trade.xyz chart.

[^1]: "Single-Stock Perpetuals Face US Court Halt on 3 Exchanges," *crypto.news*, December 29, 2026.

[^2]: Dune, "RWA" data catalog, accessed December 29, 2026. DefiLlama, "trade.xyz," RWA platform page, accessed December 29, 2026.
