#!/usr/bin/env python3
"""Weekend perp move vs Monday move for trade.xyz (HIP-3) markets on Hyperliquid.

Question: when the US stock market is closed, trade.xyz stock/index perps keep
trading. Does the weekend perp move predict the Monday move after the open?

Data: Hyperliquid's public info endpoint (POST https://api.hyperliquid.xyz/info,
type "candleSnapshot"). Only the most recent 5000 candles per interval are served,
so raw responses are cached and merged on disk; repeated runs grow the history.

Standard library only (Python 3.9+; on Windows also `pip install tzdata`).

Usage:
    python weekend.py                      # fetch, analyse, write site/index.html
    python weekend.py --offline            # use cache/ only
    python weekend.py --coins xyz:XYZ100,xyz:SP500 --intervals 1h,2h
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import html
import json
import math
import os
import random
import sys
import urllib.request
from zoneinfo import ZoneInfo

API_URL = "https://api.hyperliquid.xyz/info"
ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))

INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
               "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000}

# ---------------------------------------------------------------------------
# Market configuration. Session times and discovery bounds are taken from the
# trade.xyz docs (https://docs.trade.xyz/llms-full.txt, read 2026-12-29). They
# can change; check the docs' Specification Index before relying on them.
#   kind "index":     external price from futures 23/5, Sun 18:00 -> Fri 17:00 ET
#   kind "stock24":   external price 24/5, Sun 20:05 -> Fri 20:00 ET
#   kind "commodity": external price 23/5, Sun 18:00 -> Fri 17:00 ET
# bound = discovery bound (+/- 1/max leverage of the last external price).
# ---------------------------------------------------------------------------
MARKETS = {
    "xyz:XYZ100": {"label": "XYZ100 (Nasdaq-100)", "kind": "index", "bound": 0.035},
    "xyz:SP500": {"label": "SP500 (S&P 500)", "kind": "index", "bound": 0.02},
    "xyz:NVDA": {"label": "NVDA", "kind": "stock24", "bound": 0.10},
    "xyz:GOLD": {"label": "GOLD", "kind": "commodity", "bound": 0.04},
}
DEFAULT_COINS = ["xyz:XYZ100", "xyz:SP500", "xyz:NVDA"]

KIND_SESSIONS = {
    # (Friday external end, ET) , (reopen on the evening before next session, ET)
    "index": (dt.time(17, 0), dt.time(18, 0)),
    "commodity": (dt.time(17, 0), dt.time(18, 0)),
    "stock24": (dt.time(20, 0), dt.time(20, 5)),
}

# ---------------------------------------------------------------------------
# NYSE calendar. Source: NYSE Group press releases (ir.theice.com) for
# 2024-2026 and 2026-2028 holiday and early-closing calendars.
# ---------------------------------------------------------------------------
NYSE_HOLIDAYS = {
    dt.date(2025, 1, 1), dt.date(2025, 1, 9), dt.date(2025, 1, 20), dt.date(2025, 2, 17),
    dt.date(2025, 4, 18), dt.date(2025, 5, 26), dt.date(2025, 6, 19), dt.date(2025, 7, 4),
    dt.date(2025, 9, 1), dt.date(2025, 11, 27), dt.date(2025, 12, 25),
    dt.date(2026, 1, 1), dt.date(2026, 1, 19), dt.date(2026, 2, 16), dt.date(2026, 4, 3),
    dt.date(2026, 5, 25), dt.date(2026, 6, 19), dt.date(2026, 7, 3), dt.date(2026, 9, 7),
    dt.date(2026, 11, 26), dt.date(2026, 12, 25),
    dt.date(2027, 1, 1), dt.date(2027, 1, 18), dt.date(2027, 2, 15), dt.date(2027, 3, 26),
    dt.date(2027, 5, 31), dt.date(2027, 6, 18), dt.date(2027, 7, 5), dt.date(2027, 9, 6),
    dt.date(2027, 11, 25), dt.date(2027, 12, 24),
}
NYSE_EARLY_CLOSE = {  # 13:00 ET close
    dt.date(2025, 7, 3), dt.date(2025, 11, 28), dt.date(2025, 12, 24),
    dt.date(2026, 11, 27), dt.date(2026, 12, 24),
    dt.date(2027, 11, 26),
}
OPEN = dt.time(9, 30)


def is_session(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def session_close(d: dt.date) -> dt.time:
    return dt.time(13, 0) if d in NYSE_EARLY_CLOSE else dt.time(16, 0)


def et_ms(d: dt.date, t: dt.time) -> int:
    """ET wall-clock time -> UTC epoch milliseconds (DST handled by zoneinfo)."""
    return int(dt.datetime.combine(d, t, tzinfo=ET).timestamp() * 1000)


def ms_to_utc(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d %H:%M UTC")


def weekend_gaps(start: dt.date, end: dt.date):
    """Yield (last_session, next_session, is_long) for every market closure
    between consecutive NYSE sessions that contains a Saturday.
    Mid-week single holidays (e.g. Thanksgiving Thursday) are not weekends."""
    d = start
    while d <= end and not is_session(d):
        d += dt.timedelta(days=1)
    prev = d
    d = prev + dt.timedelta(days=1)
    while d <= end:
        if is_session(d):
            gap = (d - prev).days
            has_sat = any((prev + dt.timedelta(days=k)).weekday() == 5 for k in range(1, gap))
            if gap > 1 and has_sat:
                yield prev, d, gap > 3
            prev = d
        d += dt.timedelta(days=1)


def anchors(last: dt.date, nxt: dt.date, kind: str, mon_offset_min: int = 90) -> dict:
    """The four reference times (UTC ms) for one weekend.
    A0 fri_close   : NYSE close of the last session (16:00, or 13:00 on early-close days)
    A1 int_start   : end of external pricing on that day (internal/perp-only pricing starts)
    A2 pre_reopen  : external pricing resumes the evening before the next session
                     (docs: internal pricing follows equity holidays); last trade before it
    A3 mon_ref     : next session open (09:30 ET) + mon_offset_min
    """
    ext_end, reopen = KIND_SESSIONS[kind]
    if last in NYSE_EARLY_CLOSE:
        ext_end = min(ext_end, dt.time(17, 0))  # late sessions close 17:00 on early-close days
    eve = nxt - dt.timedelta(days=1)
    open_dt = dt.datetime.combine(nxt, OPEN)
    mon = (open_dt + dt.timedelta(minutes=mon_offset_min)).time()
    return {
        "fri_close": et_ms(last, session_close(last)),
        "int_start": et_ms(last, ext_end),
        "pre_reopen": et_ms(eve, reopen),
        "mon_open": et_ms(nxt, OPEN),
        "mon_ref": et_ms(nxt, mon),
    }


# ---------------------------------------------------------------------------
# Data: fetch + cache
# ---------------------------------------------------------------------------
def fetch_candles(coin: str, interval: str, cache_dir: str) -> str:
    now = int(dt.datetime.now(UTC).timestamp() * 1000)
    body = {"type": "candleSnapshot",
            "req": {"coin": coin, "interval": interval,
                    "startTime": now - 5000 * INTERVAL_MS[interval], "endTime": now}}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode())
    if not isinstance(data, list):
        raise RuntimeError(f"unexpected response for {coin} {interval}: {str(data)[:200]}")
    os.makedirs(cache_dir, exist_ok=True)
    stamp = dt.datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(cache_dir, f"{coin.replace(':', '_')}_{interval}_{stamp}.json")
    with open(path, "w") as f:
        json.dump({"fetched_at": stamp, "url": API_URL, "request": body, "response": data}, f)
    return path


def load_candles(coin: str, interval: str, cache_dir: str) -> list[dict]:
    """Merge every cached response for coin/interval (dedup on open time t; newest file wins)."""
    merged: dict[int, dict] = {}
    pattern = os.path.join(cache_dir, f"{coin.replace(':', '_')}_{interval}_*.json")
    for path in sorted(glob.glob(pattern)):
        with open(path) as f:
            for c in json.load(f)["response"]:
                merged[int(c["t"])] = c
    out = []
    step = INTERVAL_MS[interval]
    for t in sorted(merged):
        c = merged[t]
        o, h, l, cl = (float(c[k]) for k in "ohlc")
        if not (l <= min(o, cl) and h >= max(o, cl)):
            print(f"warning: inconsistent OHLC {coin} {interval} t={t}", file=sys.stderr)
        out.append({"t": t, "end": t + step, "o": o, "h": h, "l": l, "c": cl,
                    "v": float(c.get("v", 0)), "n": int(c.get("n", 0)), "interval": interval})
    return out


# ---------------------------------------------------------------------------
# Pair construction
# ---------------------------------------------------------------------------
def last_close_before(series: dict[str, list[dict]], when: int, not_before: int):
    """Close of the latest candle that ENDS at or before `when` and after `not_before`.
    Tries intervals finest first. Returns (price, candle) or (None, None)."""
    for interval in sorted(series, key=lambda k: INTERVAL_MS[k]):
        best = None
        for c in series[interval]:
            if c["end"] <= when:
                best = c
            else:
                break
        if best is not None and best["end"] > not_before:
            return best["c"], best
    return None, None


def build_pairs(coin: str, series: dict[str, list[dict]], mon_offset_min: int = 90,
                max_stale_min: int = 120) -> list[dict]:
    cfg = MARKETS[coin]
    all_c = [c for v in series.values() for c in v]
    if not all_c:
        return []
    first = dt.datetime.fromtimestamp(min(c["t"] for c in all_c) / 1000, UTC).date()
    last = dt.datetime.fromtimestamp(max(c["end"] for c in all_c) / 1000, UTC).date()
    stale = max_stale_min * 60_000
    rows = []
    for s0, s1, long_ in weekend_gaps(first, last):
        a = anchors(s0, s1, cfg["kind"], mon_offset_min)
        p0, c0 = last_close_before(series, a["fri_close"], a["fri_close"] - stale)
        p1, c1 = last_close_before(series, a["int_start"], a["int_start"] - stale)
        # last perp trade before external pricing resumes; must be a weekend trade
        p2, c2 = last_close_before(series, a["pre_reopen"], a["int_start"])
        # Monday reference: candle must end at least 30 min after the open
        p3, c3 = last_close_before(series, a["mon_ref"], a["mon_open"] + 30 * 60_000 - 1)
        if None in (p0, p1, p2, p3):
            continue
        w = p2 / p0 - 1
        w_int = p2 / p1 - 1
        t_ = p3 / p0 - 1
        rows.append({
            "coin": coin, "last_session": s0.isoformat(), "next_session": s1.isoformat(),
            "long_weekend": long_, "early_close": s0 in NYSE_EARLY_CLOSE,
            "p_fri_close": p0, "p_int_start": p1, "p_pre_reopen": p2, "p_mon_ref": p3,
            "c_fri_close": ms_to_utc(c0["end"]), "c_int_start": ms_to_utc(c1["end"]),
            "c_pre_reopen": ms_to_utc(c2["end"]), "c_mon_ref": ms_to_utc(c3["end"]),
            "intervals": "/".join(sorted({c0["interval"], c1["interval"], c2["interval"], c3["interval"]})),
            "weekend_move": w, "weekend_move_internal": w_int, "total_move": t_,
            "after_reopen_move": p3 / p2 - 1,
            "near_bound": abs(w_int) >= 0.9 * cfg["bound"],
        })
    return rows


# ---------------------------------------------------------------------------
# Statistics (stdlib)
# ---------------------------------------------------------------------------
def ols(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    slope = sxy / sxx if sxx else float("nan")
    return slope, my - slope * mx


def corr(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / math.sqrt(sxx * syy) if sxx and syy else float("nan")


def bootstrap_slope_ci(x, y, reps=2000, seed=0):
    rng = random.Random(seed)
    n = len(x)
    vals = []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        xs, ys = [x[i] for i in idx], [y[i] for i in idx]
        s, _ = ols(xs, ys)
        if not math.isnan(s):
            vals.append(s)
    vals.sort()
    if not vals:
        return float("nan"), float("nan")
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


def metrics(rows: list[dict], xkey="weekend_move", ykey="total_move") -> dict:
    x = [r[xkey] for r in rows]
    y = [r[ykey] for r in rows]
    n = len(x)
    if n < 3:
        return {"n": n}
    slope, icpt = ols(x, y)
    lo, hi = bootstrap_slope_ci(x, y)
    share, _ = ols(y, x)  # slope of weekend move on total move = share priced in
    signed = [(a, b) for a, b in zip(x, y) if a != 0 and b != 0]
    hit = sum((a > 0) == (b > 0) for a, b in signed) / len(signed) if signed else float("nan")
    resid = [r["after_reopen_move"] for r in rows]
    return {"n": n, "corr": corr(x, y), "slope": slope, "intercept": icpt,
            "slope_ci": (lo, hi), "hit_rate": hit, "share_priced_in": share,
            "corr_weekend_vs_after_reopen": corr(x, resid),
            "near_bound": sum(r["near_bound"] for r in rows)}


# ---------------------------------------------------------------------------
# HTML output (inline SVG, no JS libraries)
# ---------------------------------------------------------------------------
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def pct(v, d=2):
    return "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:.{d}f}%"


def num(v, d=2):
    return "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{d}f}"


def scatter_svg(rows, m, title):
    W, H, P = 340, 300, 44
    if not rows:
        return f'<figure class="panel"><figcaption>{esc(title)}</figcaption><p class="muted">No weekend pairs in the data.</p></figure>'
    xs = [r["weekend_move"] for r in rows]
    ys = [r["total_move"] for r in rows]
    lim = max(0.005, max(abs(v) for v in xs + ys)) * 1.1
    sx = lambda v: P + (v + lim) / (2 * lim) * (W - 2 * P)
    sy = lambda v: H - P - (v + lim) / (2 * lim) * (H - 2 * P)
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)} scatter">']
    for tick in (-lim / 1.1, 0, lim / 1.1):
        parts.append(f'<line class="grid" x1="{sx(tick):.1f}" y1="{P}" x2="{sx(tick):.1f}" y2="{H-P}"/>')
        parts.append(f'<line class="grid" x1="{P}" y1="{sy(tick):.1f}" x2="{W-P}" y2="{sy(tick):.1f}"/>')
        parts.append(f'<text class="tick" x="{sx(tick):.1f}" y="{H-P+14}" text-anchor="middle">{tick*100:.1f}%</text>')
        parts.append(f'<text class="tick" x="{P-4}" y="{sy(tick)+4:.1f}" text-anchor="end">{tick*100:.1f}%</text>')
    parts.append(f'<line class="ref" x1="{sx(-lim):.1f}" y1="{sy(-lim):.1f}" x2="{sx(lim):.1f}" y2="{sy(lim):.1f}"/>')
    parts.append(f'<text class="tick" x="{sx(lim*0.95):.1f}" y="{sy(lim*0.95)-6:.1f}" text-anchor="end">y = x</text>')
    if m.get("n", 0) >= 3 and not math.isnan(m["slope"]):
        x0, x1 = min(xs), max(xs)
        parts.append(f'<line class="fit" x1="{sx(x0):.1f}" y1="{sy(m["intercept"]+m["slope"]*x0):.1f}" '
                     f'x2="{sx(x1):.1f}" y2="{sy(m["intercept"]+m["slope"]*x1):.1f}"/>')
    for r in rows:
        tip = (f'{r["last_session"]} → {r["next_session"]}: weekend {pct(r["weekend_move"])}, '
               f'Fri close → Mon ref {pct(r["total_move"])}' + (" (long weekend)" if r["long_weekend"] else ""))
        cls = "dot long" if r["long_weekend"] else "dot"
        parts.append(f'<circle class="{cls}" cx="{sx(r["weekend_move"]):.1f}" cy="{sy(r["total_move"]):.1f}" r="4.5"><title>{esc(tip)}</title></circle>')
    parts.append(f'<text class="axis" x="{W/2}" y="{H-8}" text-anchor="middle">Weekend perp move (Fri close → last trade before reopen)</text>')
    parts.append(f'<text class="axis" transform="translate(12,{H/2}) rotate(-90)" text-anchor="middle">Fri close → Monday reference</text>')
    parts.append("</svg>")
    return f'<figure class="panel"><figcaption>{esc(title)} · n = {m.get("n", 0)}</figcaption>{"".join(parts)}</figure>'


def render_html(results: dict, meta: dict) -> str:
    panels, mrows, trows = [], [], []
    for coin, (rows, m, mi) in results.items():
        label = MARKETS[coin]["label"]
        panels.append(scatter_svg(rows, m, label))
        ci = m.get("slope_ci", (float("nan"), float("nan")))
        mrows.append(
            f"<tr><td>{esc(label)}</td><td>{m.get('n', 0)}</td><td>{num(m.get('corr'))}</td>"
            f"<td>{num(m.get('slope'))} [{num(ci[0])}, {num(ci[1])}]</td><td>{pct(m.get('hit_rate'), 0)}</td>"
            f"<td>{num(m.get('share_priced_in'))}</td><td>{num(m.get('corr_weekend_vs_after_reopen'))}</td>"
            f"<td>{num(mi.get('corr'))}</td><td>{m.get('near_bound', 'n/a')}</td></tr>")
        for r in rows:
            trows.append(
                f"<tr><td>{esc(label)}</td><td>{esc(r['last_session'])}</td><td>{esc(r['next_session'])}"
                f"{' *' if r['long_weekend'] else ''}</td><td>{num(r['p_fri_close'], 4)}<br><small>{esc(r['c_fri_close'])}</small></td>"
                f"<td>{num(r['p_pre_reopen'], 4)}<br><small>{esc(r['c_pre_reopen'])}</small></td>"
                f"<td>{num(r['p_mon_ref'], 4)}<br><small>{esc(r['c_mon_ref'])}</small></td>"
                f"<td>{pct(r['weekend_move'])}</td><td>{pct(r['total_move'])}</td><td>{esc(r['intervals'])}</td></tr>")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Weekend perp move vs Monday — trade.xyz on Hyperliquid</title>
<style>
.viz-root{{color-scheme:light;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--grid:#e6e6e6;--series-1:#257de0;--ref:#9c9c9c}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])) .viz-root{{color-scheme:dark;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--series-1:#338ced;--ref:#777}}}}
body{{margin:0}} .viz-root{{background:var(--surface-1);color:var(--text-primary);font:15px/1.5 system-ui,sans-serif;padding:24px;max-width:1100px;margin:auto}}
.muted,small,figcaption{{color:var(--text-secondary)}} .panels{{display:flex;flex-wrap:wrap;gap:16px}}
.panel{{margin:0;flex:1 1 320px}} svg{{width:100%;height:auto}}
.grid{{stroke:var(--grid);stroke-width:1}} .ref{{stroke:var(--ref);stroke-dasharray:4 4;stroke-width:1.5}}
.fit{{stroke:var(--text-secondary);stroke-width:2}} .dot{{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}}
.dot.long{{fill:none;stroke:var(--series-1);stroke-width:2}} .tick{{font-size:10px;fill:var(--text-secondary)}} .axis{{font-size:11px;fill:var(--text-secondary)}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border-bottom:1px solid var(--grid);padding:4px 6px;text-align:left;vertical-align:top}}
</style></head><body><main class="viz-root">
<h1>Does the weekend perp move predict Monday?</h1>
<p>trade.xyz perps on Hyperliquid keep trading while US markets are closed. Each dot is one weekend:
x = perp move from Friday's NYSE close to the last trade before external pricing resumes (Sunday evening);
y = perp move from Friday's close to the Monday reference ({esc(meta['mon_ref_desc'])}). Dots on the dashed
y = x line mean the weekend price had already got Monday right. Hollow dots are long weekends. Grey line: OLS fit.</p>
<div class="panels">{''.join(panels)}</div>
<h2>Metrics</h2>
<table><tr><th>Market</th><th>n</th><th>corr(W,T)</th><th>slope T on W [95% bootstrap]</th><th>sign hit rate</th>
<th>share priced in (slope W on T)</th><th>corr(W, after-reopen move)</th><th>corr(W<sub>internal</sub>,T)</th><th>weekends near bound</th></tr>
{''.join(mrows)}</table>
<h2>Conclusion</h2><p>{esc(meta.get('conclusion', 'Write the conclusion after reading the real numbers above.'))}</p>
<h2>Method and sources</h2>
<ul>
<li>All prices: close of Hyperliquid candles (last trade price) from <code>POST {esc(API_URL)}</code>,
<code>candleSnapshot</code>, intervals {esc(meta['intervals'])}, fetched {esc(meta['fetched'])}. Raw responses are in <code>cache/</code>.</li>
<li>Friday close = last candle ending at or before 16:00 ET (13:00 on NYSE early-close days). Pre-reopen = last candle ending
at or before the time trade.xyz resumes external pricing (18:00 ET for indices/commodities, 20:05 ET for 24/5 stocks) on the evening before the next NYSE session,
and after internal pricing started. Monday reference = last candle ending at or before {esc(meta['mon_ref_desc'])}, at least 30 min after the open.</li>
<li>Calendar: NYSE holidays and early closes from NYSE Group's published calendars; US time zone via IANA tz (DST ended 1 Nov 2026).</li>
<li>Weekend pricing rules (trade.xyz docs): when the underlying is closed the oracle follows an EWMA of the perp's own order book
(time constant 30 min since 30 Apr 2026; 1 h from 21 Nov 2025; 8 h before), and the mark is held within a discovery bound of
±1/max leverage around the last external price.</li>
<li>Checks: OHLC sanity on every candle; every price in the table below lists the UTC end time of the candle it came from,
so any row can be compared with the candle chart on app.hyperliquid.xyz or trade.xyz.</li>
</ul>
<h2>Caveats</h2><ul>
<li>Small n (one point per weekend); XYZ100 and SP500 weekends are not independent of each other.</li>
<li>The Monday reference is the perp's own price, not the stock or index, to keep the data on chain. After the open the oracle tracks the live spot.</li>
<li>Index perps re-attach to futures-implied prices on Sunday evening, so part of y is Sunday-night futures information, not weekend perp trading.</li>
<li>The weekend move is capped by the discovery bound; big weekend news can be truncated.</li>
<li>Coarser intervals (2h/4h) move an anchor up to one candle earlier; the "interval" column shows which were used.</li>
</ul>
<h2>Every weekend (table view)</h2>
<table><tr><th>Market</th><th>Last session</th><th>Next session (* long)</th><th>Fri close</th><th>Pre-reopen</th><th>Monday ref</th><th>W</th><th>T</th><th>interval</th></tr>
{''.join(trows)}</table>
</main></body></html>"""


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coins", default=",".join(DEFAULT_COINS))
    ap.add_argument("--intervals", default="1h", help="comma list, finest used first, e.g. 1h,2h")
    ap.add_argument("--cache", default=os.path.join(HERE, "cache"))
    ap.add_argument("--out", default=os.path.join(HERE, "site"))
    ap.add_argument("--offline", action="store_true", help="do not fetch, use cache only")
    ap.add_argument("--mon-offset", type=int, default=90, help="minutes after 09:30 ET for the Monday reference")
    ap.add_argument("--exclude-long", action="store_true", help="drop long weekends")
    ap.add_argument("--conclusion", default=None, help="text for the conclusion section")
    args = ap.parse_args(argv)

    coins = [c.strip() for c in args.coins.split(",") if c.strip()]
    intervals = [i.strip() for i in args.intervals.split(",") if i.strip()]
    for c in coins:
        if c not in MARKETS:
            sys.exit(f"unknown coin {c}; add it to MARKETS with its kind and bound")
    if not args.offline:
        for c in coins:
            for i in intervals:
                print("fetched", fetch_candles(c, i, args.cache))
    results, all_rows = {}, []
    for c in coins:
        series = {i: load_candles(c, i, args.cache) for i in intervals}
        for i, s in series.items():
            if s:
                print(f"{c} {i}: {len(s)} candles {ms_to_utc(s[0]['t'])} .. {ms_to_utc(s[-1]['end'])}")
            else:
                print(f"{c} {i}: no cached candles")
        rows = build_pairs(c, series, args.mon_offset)
        if args.exclude_long:
            rows = [r for r in rows if not r["long_weekend"]]
        m = metrics(rows)
        mi = metrics(rows, xkey="weekend_move_internal")
        results[c] = (rows, m, mi)
        all_rows += rows
        print(c, {k: v for k, v in m.items()})
    mon_t = (dt.datetime.combine(dt.date(2000, 1, 3), OPEN) + dt.timedelta(minutes=args.mon_offset)).strftime("%H:%M")
    fetched = sorted(os.path.basename(p) for p in glob.glob(os.path.join(args.cache, "*.json")))
    meta = {"intervals": ",".join(intervals), "mon_ref_desc": f"{mon_t} ET on the next session",
            "fetched": (fetched[0].rsplit("_", 1)[-1][:-5] + " .. " + fetched[-1].rsplit("_", 1)[-1][:-5]) if fetched else "never"}
    if args.conclusion:
        meta["conclusion"] = args.conclusion
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "index.html"), "w") as f:
        f.write(render_html(results, meta))
    write_csv(os.path.join(args.out, "weekend_pairs.csv"), all_rows)
    print("wrote", os.path.join(args.out, "index.html"))


if __name__ == "__main__":
    main()
