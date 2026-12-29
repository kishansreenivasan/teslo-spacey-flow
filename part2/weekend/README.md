# Weekend perp move vs Monday: trade.xyz on Hyperliquid

**Question.** trade.xyz stock and index perps on Hyperliquid keep trading while the US stock
market is closed. When real-market pricing returns on Sunday evening, is the weekend move undone (noise) or does it stick (information)?

**Status.** Run on 29 Dec 2026. Results and conclusion: `../results.md`. Raw candles are in `cache/`, the page is `site/index.html`.

## Run

Python 3.9 or newer, standard library only (on Windows also `pip install tzdata`).

```bash
python -m unittest -v test_weekend.py      # offline; checks calendar/DST/anchor logic
python weekend.py --offline --intervals 1h,2h   # rebuild the published page from cache/
python weekend.py --intervals 1h,2h        # fetch fresh candles first, then rebuild
python weekend.py --intervals 1h,2h        # add 2h candles to reach further back (see "Sample")
python weekend.py --offline                # rebuild from cache/ only
python weekend.py --exclude-long           # drop long weekends
python weekend.py --conclusion "..."       # put your conclusion into the page
```

Open `site/index.html`. It is a single static file, so it can be hosted on GitHub Pages.

## Data source

Every number comes from one call to Hyperliquid's public info endpoint:

```
POST https://api.hyperliquid.xyz/info
{"type":"candleSnapshot","req":{"coin":"xyz:XYZ100","interval":"1h","startTime":<ms>,"endTime":<ms>}}
```

The `xyz:` prefix selects the trade.xyz HIP-3 dex. The endpoint returns only the most recent
5000 candles per interval. Each raw response is saved in `cache/` with its request body and
fetch time. Runs merge every cached file, so history grows if you re-run every few months.

## Method

For each NYSE closure that contains a Saturday (from the NYSE 2025–2027 holiday calendars),
four perp prices are taken. Each is the close of the latest candle ending at or before the anchor time:

| Anchor | Time (US Eastern; zoneinfo handles DST, which ended 1 Nov 2026) |
|---|---|
| A0 Friday close | 16:00 on the last session (13:00 on early-close days) |
| A1 internal start | end of external pricing: 17:00 for indices/commodities, 20:00 for 24/5 stocks |
| A2 pre-reopen | last trade before external pricing resumes on the evening before the next session (18:00, or 20:05 for stocks). It must be after A1 |
| A2b reopen + 1 h | end of the first full hour after external pricing resumes: 19:00 for indices/commodities, 21:00 for 24/5 stocks |
| A3 Monday ref | next session 09:30 + 90 min (11:00, set with `--mon-offset`). The candle must end at least 30 min after the open |

- Weekend move **W** = A2/A0 − 1; perp-only weekend move = A2/A1 − 1; reopen jump = A2b/A2 − 1. Total move **T** = A3/A0 − 1. After-reopen move = A3/A2 − 1.
- Metrics per market:
  - corr(W, T)
  - OLS slope of T on W, with a 2000-draw bootstrap 95% CI (seed 0). A slope of 1 means the weekend move is an unbiased forecast.
  - sign hit rate
  - weekend share of variance: the slope of W on T (how much of the Friday→Monday variance falls in the weekend window; not a measure of how much traders foresaw)
  - **main test:** slope of the first-hour reopen jump on the perp-only weekend move, with a bootstrap CI. −1 = the weekend move is undone (noise), 0 = it sticks (information). Also shown from 30 Apr 2026 only, with exact Friday anchors only, and with W from the Friday 16:00 close
  - the shuffle null for corr(W, T): the correlation you would see if W simply stuck and the rest were unrelated
  - the hit rate's exact binomial p against 50%, and the always-same-sign baseline
  - corr(W, after-reopen move): positive means continuation, negative means overshoot
  - the same correlation with W measured from A1 (perp-only window)
  - count of weekends within 90% of the discovery bound
- On the hourly grid, 11:00 ET was chosen because 10:30 is not a candle boundary.

## How trade.xyz prices the weekend (why W is a real signal, and its limits)

From the trade.xyz docs (llms-full.txt; Discovery Bounds; Oracle Time Constant changelog):

- When the external market is closed, the oracle follows a continuous-time EWMA of the perp's own
  book. The time constant was 8 h until 21 Nov 2025, 1 h until 30 Apr 2026, and 30 min since.
  The weekend price is therefore set by traders, not by a feed.
- The mark is the median of the oracle, the oracle plus the EWMA basis, and the book's bid, ask and last trade. It is held
  within a **discovery bound** of ±1/max leverage around the last external price: XYZ100 ±3.5%,
  SP500 ±2%, NVDA ±10%, GOLD ±4% (current spec table, with one or two resets). Large weekend moves can be truncated.
- External pricing returns on the next tick at reopen:
  - Indices use futures 23/5 (Sun 18:00 to Fri 17:00 ET).
  - 24/5 stocks run Sun 20:05 to Fri 20:00 ET. The end was 20:00 before 13 Aug 2026.
  - Internal pricing follows equity holidays.

## Sample

| Interval | History at 5000 candles | Weekends (approx.) |
|---|---|---|
| 1h | ~208 days (from ~early Jun 2026) | ~28 per market |
| 2h | ~416 days (from ~early Nov 2025) | ~59 for XYZ100 (window-limited; launched ~13 Oct 2025), ~40 for SP500 (launched ~18–19 Mar 2026) |

2h candles end on even UTC hours. In winter (UTC−5) the 16:00, 18:00 and 11:00 ET anchors fall on odd
UTC hours, so 2h data moves those anchors one hour earlier. The table's `interval` column shows which interval was used.

Longer free history: Hyperliquid's S3 buckets (`hl-mainnet-node-data` fills, `hyperliquid-archive`
L2/asset contexts) are **requester-pays**. AWS transfer costs money, and the buckets hold no candles.

## How to check each number

1. Every row of the table lists the UTC end time of the candle behind each price. Open the same
   market on app.hyperliquid.xyz or trade.xyz, set the chart to 1h, and compare the close of that candle.
2. `cache/*.json` holds the untouched API responses. Re-sending the stored request body returns the same
   candles while they are still in the 5000-candle window.
3. The loader flags any candle whose high/low does not contain its open/close.
4. `test_weekend.py` checks holidays, early closes, long weekends, DST edges (30 Oct – 9 Nov 2026)
   and candle selection with **synthetic** prices. Those tests check logic only and are not results.

## Caveats

- n is small (one point per weekend). XYZ100 and SP500 are close to the same bet, so they are not independent.
- The Monday reference is the perp itself, not the stock, to keep the data on chain. After the open its
  oracle tracks the live spot.
- For indices, part of T comes after the Sunday-evening futures reopen. Look at W against the after-reopen move to separate the two.
- Long-weekend reopen times (rule: the evening before the next session) and the session hours before Aug 2026 come from the docs and have not been tested against data.
- Candle close = last trade, not mark or oracle. A thin weekend book can print stale trades.
