# Weekend stock perps, price discovery or noise?

**Dashboard** https://kishansreenivasan.github.io/teslo-spacey-flow/part2/weekend/site/

Weekend prices on trade.xyz's onchain perps carry real information. When real prices return on Sunday evening, the weekend move holds for the US 100, S&P 500 and gold perps, with scores near 0 rather than the −1 that noise would give. The page explains the test, the data and how each number was checked.

## Run it

Python 3.9 or newer, standard library only.

```bash
cd part2/weekend
python3 weekend.py --offline --intervals 1h,2h   # rebuild the page from the saved data
python3 weekend.py --intervals 1h,2h             # fetch fresh candles first
python3 -m unittest test_weekend.py              # run the tests
```

## Data

Every price comes from one public call, with no key needed.

```
POST https://api.hyperliquid.xyz/info
{"type":"candleSnapshot","req":{"coin":"xyz:XYZ100","interval":"1h","startTime":<ms>,"endTime":<ms>}}
```

## Files

- `weekend/weekend.py` fetches the candles, runs the test and writes the page
- `weekend/cache/` holds the raw replies
- `weekend/site/index.html` is the page
- `weekend/test_weekend.py` holds the tests
- `ai-log.md` is the AI log
