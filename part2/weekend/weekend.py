#!/usr/bin/env python3
"""Weekend perp move vs Monday move for trade.xyz (HIP-3) markets on Hyperliquid.

Question: when the US stock market is closed, trade.xyz stock/index perps keep
trading. Does the weekend perp move predict the Monday move after the open?

Data: Hyperliquid's public info endpoint (POST https://api.hyperliquid.xyz/info,
type "candleSnapshot"). Only the most recent 5000 candles per interval are served,
so raw responses are cached and merged on disk; repeated runs grow the history.

Standard library only (Python 3.9+; on Windows also `pip install tzdata`).

Usage:
    python3 weekend.py                      # fetch, analyse, write site/index.html
    python3 weekend.py --offline            # use cache/ only
    python3 weekend.py --coins xyz:XYZ100,xyz:SP500 --intervals 1h,2h
"""
from __future__ import annotations

import argparse
import re
import base64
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
    "xyz:XYZ100": {"label": "XYZ100 (XYZ U.S. 100 index)", "kind": "index", "bound": 0.035},
    "xyz:SP500": {"label": "SP500 (S&P 500)", "kind": "index", "bound": 0.02},
    "xyz:NVDA": {"label": "NVDA", "kind": "stock24", "bound": 0.10},
    "xyz:GOLD": {"label": "GOLD", "kind": "commodity", "bound": 0.04},
}
DEFAULT_COINS = ["xyz:XYZ100", "xyz:SP500", "xyz:GOLD", "xyz:NVDA"]
ORACLE_REGIME_START = dt.date(2026, 4, 30)  # oracle EWMA time constant 30 min from here (trade.xyz changelog)

KIND_SESSIONS = {
    # (Friday external end, ET) , (reopen on the evening before next session, ET)
    "index": (dt.time(17, 0), dt.time(18, 0)),
    "commodity": (dt.time(17, 0), dt.time(18, 0)),
    "stock24": (dt.time(20, 0), dt.time(20, 5)),
}
# End of the first full hour after external pricing resumes (Sunday evening).
REOPEN_1H = {"index": dt.time(19, 0), "commodity": dt.time(19, 0), "stock24": dt.time(21, 0)}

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
        "reopen_1h": et_ms(eve, REOPEN_1H[kind]),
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
        # first hour after external pricing resumes: must end after the reopen
        p4, c4 = last_close_before(series, a["reopen_1h"], a["pre_reopen"])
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
            "p_reopen_1h": p4, "c_reopen_1h": ms_to_utc(c4["end"]) if c4 else "",
            "reopen_gap": (p4 / p2 - 1) if p4 else None,
            "fri_anchor_lag_min": (a["fri_close"] - c0["end"]) // 60_000,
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


def binom_two_sided_p(k: int, n: int) -> float:
    """Exact two-sided binomial test against p = 0.5."""
    if n == 0:
        return float("nan")
    pk = [math.comb(n, i) / 2 ** n for i in range(n + 1)]
    obs = pk[k]
    return min(1.0, sum(v for v in pk if v <= obs * (1 + 1e-9)))


def slope_block(x, y):
    if len(x) < 3:
        return {"n": len(x)}
    s, i = ols(x, y)
    lo, hi = bootstrap_slope_ci(x, y)
    return {"n": len(x), "slope": s, "intercept": i, "ci": (lo, hi), "corr": corr(x, y)}


def reversal_tests(rows: list[dict], wkey: str) -> dict:
    """Noise vs discovery. If the weekend price is noise that reverts when real
    pricing returns, the later move undoes it: slope of later move on W = -1.
    If it is real and sticks: slope = 0."""
    g = [r for r in rows if r.get("reopen_gap") is not None]
    out = {"gap": slope_block([r[wkey] for r in g], [r["reopen_gap"] for r in g]),
           "monday": slope_block([r[wkey] for r in rows], [r["after_reopen_move"] for r in rows])}
    later = [r for r in g if r["last_session"] >= ORACLE_REGIME_START.isoformat()]
    out["gap_post_regime"] = slope_block([r[wkey] for r in later], [r["reopen_gap"] for r in later])
    clean = [r for r in g if r["fri_anchor_lag_min"] == 0]
    out["gap_exact_fri_anchor"] = slope_block([r[wkey] for r in clean], [r["reopen_gap"] for r in clean])
    return out


def hit_and_null(rows: list[dict], reps=2000, seed=0) -> dict:
    """Sign hit rate with its binomial p and an 'always guess the common sign' baseline,
    and the correlation corr(W, T) you would see if the weekend move simply stuck and
    the rest were unrelated (shuffle the after-reopen move across weekends)."""
    x = [r["weekend_move"] for r in rows]
    t = [r["total_move"] for r in rows]
    signed = [(a, b) for a, b in zip(x, t) if a != 0 and b != 0]
    k = sum((a > 0) == (b > 0) for a, b in signed)
    n = len(signed)
    ups = sum(b > 0 for b in t if b != 0)
    nz = sum(1 for b in t if b != 0)
    rng = random.Random(seed)
    after = [r["after_reopen_move"] for r in rows]
    sims = []
    for _ in range(reps if len(rows) >= 3 else 0):
        sh = after[:]
        rng.shuffle(sh)
        sims.append(corr(x, [(1 + a) * (1 + b) - 1 for a, b in zip(x, sh)]))
    sims.sort()
    return {"hits": k, "signed": n, "hit_p": binom_two_sided_p(k, n),
            "baseline": max(ups, nz - ups) / nz if nz else float("nan"),
            "null_corr": sims[len(sims) // 2] if sims else float("nan")}


# ---------------------------------------------------------------------------
# HTML output (inline SVG, no JS libraries)
# ---------------------------------------------------------------------------
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def pct(v, d=2):
    return "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:.{d}f}%"


def num(v, d=2):
    return "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{d}f}"


def scatter_xy(rows, xkey, ykey, title, xlabel, ylabel, refs, fit=None):
    """Generic scatter. refs: list of (slope, label) reference lines through 0."""
    W, H, P = 340, 300, 44
    pts = [(r[xkey], r[ykey], r) for r in rows if r.get(ykey) is not None]
    if not pts:
        return f'<figure class="panel"><figcaption>{esc(title)}</figcaption><p class="muted">No weekend pairs in the data.</p></figure>'
    lim = max(0.005, max(max(abs(a), abs(b)) for a, b, _ in pts)) * 1.1
    sx = lambda v: P + (v + lim) / (2 * lim) * (W - 2 * P)
    sy = lambda v: H - P - (v + lim) / (2 * lim) * (H - 2 * P)
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)} scatter">']
    for tick in (-lim / 1.1, 0, lim / 1.1):
        parts.append(f'<line class="grid" x1="{sx(tick):.1f}" y1="{P}" x2="{sx(tick):.1f}" y2="{H-P}"/>')
        parts.append(f'<line class="grid" x1="{P}" y1="{sy(tick):.1f}" x2="{W-P}" y2="{sy(tick):.1f}"/>')
        parts.append(f'<text class="tick" x="{sx(tick):.1f}" y="{H-P+14}" text-anchor="middle">{tick*100:.1f}%</text>')
        parts.append(f'<text class="tick" x="{P-4}" y="{sy(tick)+4:.1f}" text-anchor="end">{tick*100:.1f}%</text>')
    for k, lab in refs:
        x0, x1 = -lim, lim
        parts.append(f'<line class="ref" x1="{sx(x0):.1f}" y1="{sy(k*x0):.1f}" x2="{sx(x1):.1f}" y2="{sy(k*x1):.1f}"/>')
        xe = lim * 0.95
        parts.append(f'<text class="tick" x="{sx(xe):.1f}" y="{sy(k*xe)-6:.1f}" text-anchor="end">{esc(lab)}</text>')
    if fit and fit.get("n", 0) >= 3 and not math.isnan(fit["slope"]):
        xs = [a for a, _, _ in pts]
        x0, x1 = min(xs), max(xs)
        parts.append(f'<line class="fit" x1="{sx(x0):.1f}" y1="{sy(fit["intercept"]+fit["slope"]*x0):.1f}" '
                     f'x2="{sx(x1):.1f}" y2="{sy(fit["intercept"]+fit["slope"]*x1):.1f}"/>')
    for a, b, r in pts:
        tip = f'{r["last_session"]} → {r["next_session"]}, weekend {pct(a)}, first hour {pct(b)}' + (" (long weekend)" if r["long_weekend"] else "")
        cls = "dot long" if r["long_weekend"] else "dot"
        parts.append(f'<circle class="{cls}" cx="{sx(a):.1f}" cy="{sy(b):.1f}" r="4.5"><title>{esc(tip)}</title></circle>')
    parts.append(f'<text class="axis" x="{W/2}" y="{H-8}" text-anchor="middle">{esc(xlabel)}</text>')
    parts.append(f'<text class="axis" transform="translate(12,{H/2}) rotate(-90)" text-anchor="middle">{esc(ylabel)}</text>')
    parts.append("</svg>")
    return f'<figure class="panel"><figcaption>{esc(title)} · n = {len(pts)}</figcaption>{"".join(parts)}</figure>'


def ci_txt(b):
    if b.get("n", 0) < 3:
        return "n/a"
    return f"{num(b['slope'])} [{num(b['ci'][0])}, {num(b['ci'][1])}]"


DEFAULT_CONCLUSION = (
    "Draft, to be edited. For the US 100 index, S&P 500 and gold perps, the weekend move was not undone when "
    "real prices came back on Sunday evening, so weekend trading there looks like small but genuine price discovery. "
    "The single stock, NVDA, partly snaps back (about a fifth of its weekend move). The data says nothing about who trades or how they fare.")
CONCLUSION_HTML = (
    "<p><strong>Weekend prices carry real information.</strong> For the US 100, S&amp;P 500 and gold, the weekend move "
    "held when real prices came back. Scores −0.08, −0.08 and 0.06, near 0.</p>"
    "<p><strong>The reopen adds news, not a correction.</strong> The first hour moves the price about as much again "
    "(0.22% against 0.23% on the US 100), but in no set direction.</p>"
    "<p><strong>NVIDIA is close behind.</strong> It keeps about four fifths of its weekend move (−0.22). "
    "It is the product the court halted, so it is where I would look next.</p>"
    "<p><strong>Next.</strong> Does the real market follow the perps? That needs the CME price beside the chain data.</p>")

WHY_HTML = (
    "<p>On 29 December 2026 Judge Lorna Schofield halted US approval of single-stock perps on Kalshi, Coinbase Derivatives "
    "and Bitnomial.<sup>1</sup> The same kind of perps trade on Hyperliquid all weekend while the stock market is shut. "
    "I was curious whether those weekend prices mean anything.</p>")

TEST_HTML = (
    "<h2>How I test it</h2>"
    "<p class=\"muted\">At the weekend only traders set the perp price. On Sunday evening trade.xyz switches back to real "
    "futures prices. An hour later the real market has given its verdict.</p>"
    '<div class="scroll chart"><svg viewBox="0 0 720 250" role="img" aria-label="The weekend test. If the weekend move holds after the Sunday reopen it was information, if it snaps back it was noise">'
    '<rect x="90" y="28" width="380" height="172" rx="8" fill="var(--surface-2)"/>'
    '<text class="axis" x="280" y="50" text-anchor="middle">Weekend, only traders set the price</text>'
    '<line class="grid" x1="90" y1="28" x2="90" y2="200"/><line class="grid" x1="470" y1="28" x2="470" y2="200"/><line class="grid" x1="620" y1="28" x2="620" y2="200"/>'
    '<line class="ref" x1="40" y1="160" x2="690" y2="160"/>'
    '<text class="reflab" x="44" y="152">Friday price</text>'
    '<polyline fill="none" stroke="var(--series-1)" stroke-width="3" stroke-linejoin="round" points="40,160 90,160 140,150 190,156 240,130 290,138 340,112 390,118 440,96 470,92"/>'
    '<polyline fill="none" stroke="var(--series-1)" stroke-width="3" stroke-linejoin="round" points="470,92 520,88 570,95 620,90"/>'
    '<polyline fill="none" stroke="var(--ref)" stroke-width="3" stroke-dasharray="6 5" stroke-linejoin="round" points="470,92 520,130 570,152 620,160"/>'
    '<circle cx="620" cy="90" r="5" fill="var(--series-1)"/><circle cx="620" cy="160" r="5" fill="var(--ref)"/>'
    '<text class="rowlab" x="630" y="86">Holds</text><text class="reflab" x="630" y="102">information, 0</text>'
    '<text class="rowlab" x="630" y="148">Undone</text><text class="reflab" x="630" y="176">noise, −1</text>'
    '<text class="tick" x="90" y="220" text-anchor="middle">Fri 5 pm ET</text><text class="tick" x="90" y="236" text-anchor="middle">real prices stop</text>'
    '<text class="tick" x="470" y="220" text-anchor="middle">Sun 6 pm ET</text><text class="tick" x="470" y="236" text-anchor="middle">real prices return</text>'
    '<text class="tick" x="620" y="220" text-anchor="middle">1 hour later</text><text class="tick" x="620" y="236" text-anchor="middle">the verdict</text>'
    "</svg></div>")

CHOICES_HTML = (
    "<h2>The choices I made</h2><ul>"
    "<li><strong>The test.</strong> I dropped comparing the weekend with Friday to Monday, because Monday already contains the weekend. "
    "I check whether the real market undoes the weekend move instead.</li>"
    "<li><strong>The window.</strong> The first hour after the Sunday reopen, before a night of futures trading brings in new news.</li>"
    "<li><strong>Perps, not tokenized shares.</strong> Dune and DefiLlama both list these as RWA perps.<sup>2,3</sup> "
    "They set a price for real stocks while markets are shut, with real depth, and US courts are ruling on them.</li>"
    "<li><strong>The data.</strong> Hyperliquid's public endpoint, free with no key. It keeps about a year of candles.</li>"
    "</ul>")

SOURCE_HTML = (
    "<h2>Data and checks</h2><ul>"
    "<li>Every price is a one-hour or two-hour candle from Hyperliquid's public endpoint, built by its nodes from the trades on its chain.<sup>4</sup> "
    "The raw replies are in the repository, so every number rebuilds offline.</li>"
    "<li>One candle matches the trade.xyz chart exactly, the US 100 at 4 pm UTC on 21 December 2026, at 27,816.</li>"
    "<li>A second AI agent re-ran the study and got identical output. 13 tests cover the calendar and candle picking.</li>"
    "<li>Market hours and the price cap are from trade.xyz's docs, holidays from NYSE.<sup>5,6,7,8</sup></li></ul>"
    "<h2>Limits</h2><ul>"
    "<li>Synthetic perps that track real assets, one venue, one year, 30 to 46 weekends per market.</li>"
    "<li>I read the real price through the perp an hour after the reopen, not from CME, which is off chain. "
    "If the perp took longer to catch up, the score would look closer to 0.</li>"
    "<li>Before March 2026 only two-hour candles remain, so the first hour is a two-hour window there. "
    "Using hourly weekends alone gives the same answer. March to May 2026 is missing, because two-hour candles "
    "cannot isolate the reopen in summer time.</li></ul>"
    "<h2>Run it yourself</h2>"
    "<p>In <code>part2/weekend</code>, <code>python3 weekend.py --offline --intervals 1h,2h</code> rebuilds this page. "
    "Python 3.9 or newer, nothing to install.</p>")


def dotwhisker_svg(items):
    """items: list of (label, slope, lo, hi, n). One row per market, x = slope."""
    W, rowh, top, left, right = 720, 58, 40, 190, 70
    H = top + rowh * len(items) + 60
    xmin, xmax = -1.25, 0.75
    sx = lambda v: left + (v - xmin) / (xmax - xmin) * (W - left - right)
    p = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Reopen slope by market with 95% intervals">']
    for t in (-1, -0.5, 0, 0.5):
        p.append(f'<line class="grid" x1="{sx(t):.1f}" y1="{top-10}" x2="{sx(t):.1f}" y2="{H-50}"/>')
        p.append(f'<text class="tick" x="{sx(t):.1f}" y="{H-30}" text-anchor="middle">{t:+.1f}'.replace("+0.0", "0") + '</text>')
    for t, lab, anchor in ((-1, "−1 undone (noise)", "start"), (0, "0 sticks (information)", "start")):
        p.append(f'<line class="ref" x1="{sx(t):.1f}" y1="{top-10}" x2="{sx(t):.1f}" y2="{H-50}"/>')
        p.append(f'<text class="reflab" x="{sx(t)+4:.1f}" y="{top-16}" text-anchor="{anchor}">{esc(lab)}</text>')
    for i, (label, s, lo, hi, n) in enumerate(items):
        y = top + rowh * i + rowh / 2
        p.append(f'<text class="rowlab" x="{left-12}" y="{y-1:.1f}" text-anchor="end">{esc(label)}</text>')
        p.append(f'<text class="tick" x="{left-12}" y="{y+18:.1f}" text-anchor="end">{n} weekends</text>')
        tip = f"{label}, slope {s:.2f}, 95% interval {lo:.2f} to {hi:.2f}, {n} weekends"
        p.append(f'<g class="hit"><title>{esc(tip)}</title>'
                 f'<rect x="{left}" y="{y-rowh/2:.1f}" width="{W-left-right}" height="{rowh}" fill="transparent"/>'
                 f'<line class="whisk" x1="{sx(lo):.1f}" y1="{y:.1f}" x2="{sx(hi):.1f}" y2="{y:.1f}"/>'
                 f'<line class="whisk" x1="{sx(lo):.1f}" y1="{y-6:.1f}" x2="{sx(lo):.1f}" y2="{y+6:.1f}"/>'
                 f'<line class="whisk" x1="{sx(hi):.1f}" y1="{y-6:.1f}" x2="{sx(hi):.1f}" y2="{y+6:.1f}"/>'
                 f'<circle class="dot" cx="{sx(s):.1f}" cy="{y:.1f}" r="6"/></g>')
        p.append(f'<text class="val" x="{W-right+14}" y="{y+4:.1f}">{s:+.2f}</text>'.replace("-", "−"))
    p.append(f'<text class="axis" x="{(left + W - right)/2:.1f}" y="{H-4}" text-anchor="middle">Slope of the first-hour reopen jump on the weekend move (dot) with 95% bootstrap interval</text>')
    p.append("</svg>")
    return "".join(p)


def font_face() -> str:
    """Embed Part 1's font so both parts match. Without it the page falls back to the system font."""
    path = os.path.join(HERE, "..", "..", "src", "fonts", "Geist.woff2")
    if not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return f'@font-face{{font-family:Geist;src:url(data:font/woff2;base64,{data}) format("woff2");font-weight:100 900}}'


FONT_FACE = font_face()


def ai_log_html():
    """Render ../ai-log.md (headings, bullets, paragraphs, bold) as simple HTML."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ai-log.md")
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return ""
    out, inlist = [], False
    def inline(t):
        t = esc(t)
        t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', t)
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    for ln in lines:
        if ln.startswith("- "):
            if not inlist:
                out.append("<ul>"); inlist = True
            out.append(f"<li>{inline(ln[2:])}</li>"); continue
        if inlist:
            out.append("</ul>"); inlist = False
        if ln.startswith("## "):
            out.append(f"<h3>{inline(ln[3:])}</h3>")
        elif ln.startswith("# "):
            out.append(f"<h2>{inline(ln[2:].replace('**',''))}</h2>")
        elif ln.strip():
            out.append(f"<p>{inline(ln)}</p>")
    if inlist:
        out.append("</ul>")
    return "".join(out)


def render_html(results: dict, meta: dict) -> str:
    items, panels, prow, srow, trows = [], [], [], [], []
    total_weekends = 0
    for coin, (rows, m, mi, rev, revA0, hn) in results.items():
        label = MARKETS[coin]["label"]
        short = label.split(" (")[0]
        g = rev["gap"]
        total_weekends += m.get("n", 0)
        if g.get("n", 0) >= 3:
            items.append((label.replace(" (XYZ U.S. 100 index)", " · US 100 index").replace(" (S&P 500)", " · S&P 500"),
                          g["slope"], g["ci"][0], g["ci"][1], g["n"]))
        panels.append(scatter_xy(
            rows, "weekend_move_internal", "reopen_gap", short,
            "Weekend move", "Reopen jump",
            [(0, "0"), (-1, "−1")], g))
        prow.append(
            f"<tr><td>{esc(label)}</td><td>{g.get('n', 0)}</td><td>{ci_txt(g)}</td><td>{num(g.get('corr'))}</td>"
            f"<td>{ci_txt(revA0['gap'])}</td><td>{ci_txt(rev['monday'])}</td>"
            f"<td>{ci_txt(rev['gap_post_regime'])} <small>n={rev['gap_post_regime'].get('n', 0)}</small></td>"
            f"<td>{ci_txt(rev['gap_exact_fri_anchor'])} <small>n={rev['gap_exact_fri_anchor'].get('n', 0)}</small></td></tr>")
        srow.append(
            f"<tr><td>{esc(label)}</td><td>{m.get('n', 0)}</td><td>{num(m.get('corr'))}</td><td>{num(hn['null_corr'])}</td>"
            f"<td>{hn['hits']}/{hn['signed']}</td><td>{num(hn['hit_p'])}</td><td>{pct(hn['baseline'], 0)}</td>"
            f"<td>{num(m.get('share_priced_in'))}</td><td>{m.get('near_bound', 'n/a')}</td></tr>")
        for r in rows:
            gap = pct(r["reopen_gap"]) if r.get("reopen_gap") is not None else "n/a"
            trows.append(
                f"<tr><td>{esc(short)}</td><td>{esc(r['last_session'])}</td><td>{esc(r['next_session'])}"
                f"{' *' if r['long_weekend'] else ''}</td><td>{num(r['p_int_start'], 4)}<br><small>{esc(r['c_int_start'])}</small></td>"
                f"<td>{num(r['p_pre_reopen'], 4)}<br><small>{esc(r['c_pre_reopen'])}</small></td>"
                f"<td>{num(r['p_reopen_1h'], 4) if r.get('p_reopen_1h') else 'n/a'}<br><small>{esc(r.get('c_reopen_1h', ''))}</small></td>"
                f"<td>{pct(r['weekend_move_internal'])}</td><td>{gap}</td><td>{esc(r['intervals'])}</td></tr>")
    sources = "".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for t, u in SOURCES)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Weekend stock perps, price discovery or noise?</title>
<meta name="claude:search" content="A one-page data dashboard testing whether weekend trading in on-chain stock, index and gold perpetual futures on Hyperliquid is price discovery or noise. It shows a dot-and-interval chart of reopen slopes per market, small scatter plots of every weekend, and folded method, limits and sources. Also known as a weekend price discovery study or event study.">
<style>
{FONT_FACE}
:root{{color-scheme:light dark;--surface-1:light-dark(#fff,#0a1230);--surface-2:light-dark(#f5f8fe,#0d1739);--text-primary:light-dark(#04060c,#eef2fb);--text-secondary:light-dark(#575c66,#a9b6d3);--grid:light-dark(#d3dae7,#33457c);--series-1:light-dark(#285de1,#8fb1f7);--ref:light-dark(#8a93a6,#7f8fb8)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--surface-1);color:var(--text-primary);font:16px/1.55 Geist,system-ui,-apple-system,"Segoe UI",Arial,sans-serif}}
.bar{{position:sticky;top:0;z-index:5;display:flex;align-items:center;justify-content:space-between;height:56px;padding:0 max(16px,2vw);background:var(--surface-1);border-bottom:1px solid var(--grid)}}
.bar a{{color:inherit;text-decoration:none;white-space:nowrap;font-weight:700}} .bar .back{{font-size:14px;font-weight:500;line-height:1;padding:13px 19px;border:1px solid var(--grid);border-radius:99px}} .bar .back:hover{{border-color:currentColor}} .bar .right{{display:flex;align-items:center;gap:4px}} dialog{{border:0;padding:0;margin:0 0 0 auto;width:min(720px,100vw);max-width:none;height:100vh;height:100dvh;max-height:none;background:var(--surface-1);color:var(--text-primary);overflow:auto}} dialog::backdrop{{background:#0007}} .dh{{position:sticky;top:0;display:flex;align-items:center;gap:16px;padding:16px 28px;background:var(--surface-1);border-bottom:1px solid var(--grid)}} .dh b{{flex:1}} .dh .x{{background:none;border:0;color:inherit;font-size:28px;line-height:1;cursor:pointer}} .doc{{padding:8px 28px 48px;max-width:70ch}} .doc h2{{margin:24px 0 8px}} .doc h3{{font-size:19px;font-weight:500;margin:28px 0 8px}} .doc ul{{padding-left:20px}} .bar .right .back{{white-space:nowrap;display:inline-flex;align-items:center}} @media (max-width:600px){{.bar>a:first-child{{display:none}} .bar{{justify-content:flex-end}} .bar .nav{{padding:10px 7px;font-size:14px}} .bar .pill{{padding:11px 14px;margin-left:2px}}}} .bar .nav{{background:none;border:0;padding:10px 12px;border-radius:8px;color:inherit;font:inherit;font-size:15px;font-weight:400;cursor:pointer;white-space:nowrap}} .bar .nav:hover{{background:var(--surface-2)}} .bar .pill{{margin-left:6px;display:inline-flex;align-items:center;font-size:14px;font-weight:500;line-height:1;padding:13px 19px;border:1px solid var(--grid);border-radius:99px;white-space:nowrap}} .bar .pill:hover{{border-color:currentColor}}
:focus-visible{{outline:3px solid var(--series-1);outline-offset:3px}}
.hero{{margin:12px;border-radius:20px;color:#fff;display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:32px 64px;align-items:end;padding:clamp(56px,8vw,112px) max(32px,calc((100vw - 1064px)/2));background:radial-gradient(max(1100px,85vw) 900px at 100% 0,#285de1 0,#1f4bbe 18%,#163177 40%,#0b1a45 66%,#03060d 100%),#03060d}}
.hero p{{margin:0;color:#d5dff5;font-size:17px}} .hero .sub{{margin-top:22px}}
h1{{font-weight:300;font-size:clamp(40px,4.8vw,68px);line-height:1.03;letter-spacing:-.04em;margin:0;text-wrap:balance}}
h2{{font-weight:300;font-size:clamp(28px,3vw,40px);line-height:1.08;letter-spacing:-.03em;margin:clamp(48px,5vw,68px) 0 16px;text-wrap:balance}}
.viz-root{{max-width:1104px;margin:auto;padding:0 32px 72px}} .viz-root>p,.viz-root>ul,.src{{max-width:76ch}} .viz-root>ul{{padding-left:20px}} li{{margin-bottom:8px}}
strong{{font-weight:600}} .muted,small,figcaption{{color:var(--text-secondary)}}
.answer{{background:var(--surface-2);border:1px solid var(--grid);border-radius:12px;padding:clamp(22px,3vw,36px);margin:clamp(40px,5vw,64px) 0 16px;display:grid;grid-template-columns:1fr 1fr;gap:24px 48px}}
.answer p{{margin:0}} .answer strong{{display:block;font-weight:400;font-size:21px;line-height:1.25;letter-spacing:-.015em;margin-bottom:8px}}
.tiles{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}} .tile{{border:1px solid var(--grid);border-radius:12px;padding:20px 24px}}
.tile b{{display:block;font-size:44px;font-weight:300;line-height:1.1;letter-spacing:-.03em}} .tile span{{color:var(--text-secondary);font-size:14px}}
.panels{{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;margin-top:24px}} .panel{{margin:0;border:1px solid var(--grid);border-radius:12px;padding:20px}} svg{{width:100%;height:auto;display:block}}
a{{color:var(--series-1);text-underline-offset:3px;overflow-wrap:anywhere}} .grid{{stroke:var(--grid);stroke-width:1}} .ref{{stroke:var(--ref);stroke-dasharray:4 4;stroke-width:1.5}}
.fit{{stroke:var(--text-secondary);stroke-width:2}} .dot{{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}}
.dot.long{{fill:none;stroke:var(--series-1);stroke-width:2}} .whisk{{stroke:var(--series-1);stroke-width:2;stroke-linecap:round}}
.hit:hover .whisk{{stroke-width:3}} .tick{{font-size:11px;fill:var(--text-secondary)}} .axis{{font-size:12px;fill:var(--text-secondary)}}
.rowlab{{font-size:14px;fill:var(--text-primary)}} .val{{font-size:13px;fill:var(--text-primary);font-weight:600}} .reflab{{font-size:11px;fill:var(--text-secondary)}}
.scroll{{overflow-x:auto}} table{{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}}
td,th{{border-bottom:1px solid var(--grid);padding:8px;text-align:left;vertical-align:top}} th{{font-weight:600}} code{{font-size:.9em;overflow-wrap:anywhere}}
details{{border-top:1px solid var(--grid);padding:18px 0}} summary{{cursor:pointer;font-size:17px;font-weight:500}} summary:hover{{color:var(--series-1)}}
.src{{font-size:14px;color:var(--text-secondary);padding-left:20px}} sup{{font-size:11px;line-height:0}}
footer{{margin-top:56px;padding-top:20px;border-top:1px solid var(--grid);color:var(--text-secondary);font-size:14px}}
@media (max-width:860px){{.hero{{grid-template-columns:1fr;padding:56px 32px}} .answer{{grid-template-columns:1fr}}}}
@media (max-width:600px){{.hero{{margin:8px;padding:40px 20px;border-radius:16px}} .viz-root{{padding:0 20px 56px}} .tiles,.panels{{grid-template-columns:1fr;gap:12px}} .panel{{padding:14px}} .chart,.chart svg{{overflow:visible}} .chart .rowlab{{font-size:19px}} .chart .tick{{font-size:17px}} .chart .reflab{{font-size:17px}} .chart .val{{font-size:20px}} .chart .axis{{font-size:15px}} .bar .back{{padding:11px 14px}}}}
</style><script>try{{const t=localStorage.getItem('theme');if(t)document.documentElement.dataset.theme=t}}catch{{}}</script></head><body>
<header class="bar"><a href="#">Weekend stock perps</a><span class="right"><a class="nav" href="../../../">Home</a><button id="open-log" class="nav">AI log</button><button id="theme" class="nav" aria-label="Switch between light and dark">Dark</button><a class="pill" href="{esc(REPO_URL)}" target="_blank" rel="noopener">Repository</a></span></header>
<main><div class="hero"><div><h1>Weekend stock perps, price discovery or noise?</h1>
<p class="sub">trade.xyz perps on Hyperliquid, {esc(meta['period'])}.</p></div>
{WHY_HTML}</div>
<div class="viz-root">
<div class="answer">{meta.get('conclusion_html') or '<p>' + esc(meta.get('conclusion', DEFAULT_CONCLUSION)) + '</p>'}</div>
<div class="tiles">
<div class="tile"><b>{len(results)}</b><span>markets, the US 100 index, the S&amp;P 500, gold and NVIDIA</span></div>
<div class="tile"><b>{sum(it[4] for it in items)}</b><span>market weekends, over 46 calendar weekends</span></div>
<div class="tile"><b>0</b><span>weekends near trade.xyz’s price cap</span></div>
</div>
{TEST_HTML}
<h2>The result</h2>
<p class="muted">How much of the weekend move the real market takes back. Bars show the 95% range.</p>
<div class="scroll chart">{dotwhisker_svg(items)}</div>
<h2>Every weekend</h2>
<p class="muted">One dot per weekend. A flat cloud means the weekend move held.</p>
<div class="panels">{''.join(panels)}</div>
{CHOICES_HTML}
{SOURCE_HTML}
<h2>Details</h2>
<details><summary>Full results and robustness checks</summary><div class="scroll">
<table><tr><th>Market</th><th>n</th><th>slope [95%]</th><th>corr</th><th>weekend from Fri 4 pm close</th><th>to Monday 11 am ET</th><th>from 30 Apr 2026 only</th><th>exact Friday anchor only</th></tr>
{''.join(prow)}</table></div>
<p class="muted">Weekends from 30 Apr 2026, since when trade.xyz's weekend oracle has followed a 30-minute average of its own order book.</p></details>
<details><summary>Why correlation and hit rate are not the evidence</summary>
<p>The Friday-to-Monday move contains the weekend move, so the two correlate even if the weekend knows nothing extra. "Null"
is the correlation you get if the weekend move simply sticks and the rest is unrelated (shuffle, 2000 draws). Hit rates are
shown with an exact binomial p against 50% and the "always guess the more common sign" baseline.</p><div class="scroll">
<table><tr><th>Market</th><th>n</th><th>corr(W,T)</th><th>null corr</th><th>sign hits</th><th>binomial p</th><th>always-same-sign</th><th>weekend share of variance</th><th>near price cap</th></tr>
{''.join(srow)}</table></div></details>
<details><summary>Method</summary><ul>
<li>Prices are the close (last trade) of Hyperliquid candles from <code>POST {esc(API_URL)}</code>, <code>candleSnapshot</code>, intervals
{esc(meta['intervals'])}, fetched {esc(meta['fetched'])}. This is Hyperliquid L1 data from its public endpoint. Raw responses are in the repo's <code>cache/</code>.</li>
<li>Weekend move = from the end of external pricing on Friday (5 pm ET for indices and gold, 8 pm ET for NVDA) to the last
trade before external pricing resumes the evening before the next NYSE session. Reopen jump = the first hour after it resumes
(6 to 7 pm ET, or 8.05 to 9 pm ET for NVDA). Times in US Eastern with daylight saving from the IANA database. NYSE holidays and early closes from NYSE Group's calendars.</li>
<li>Slope by ordinary least squares, 95% interval from 2000 bootstrap resamples of weekends (seed 0).</li>
<li>trade.xyz weekend pricing, from its docs. With the underlying closed, the oracle follows an average of the perp's own order book,
and the mark is held within ±1/max leverage of the last real price (US 100 3.5%, S&amp;P 500 2%, gold 4%, NVDA 10%).</li>

</ul></details>
<details><summary>Every weekend as a table</summary><div class="scroll">
<table><tr><th>Market</th><th>Last session</th><th>Next session (* long)</th><th>End of ext. pricing</th><th>Pre-reopen</th><th>Reopen + 1 h</th><th>Weekend move</th><th>Reopen jump</th><th>interval</th></tr>
{''.join(trows)}</table></div></details>
<h2>Sources</h2><ol class="src">{sources}</ol>
<footer>Code, raw data and run instructions at <a href="{esc(REPO_URL)}">{esc(REPO_URL)}</a></footer>
</div></main>
<dialog id="log" aria-label="AI log"><div class="dh"><b>AI log</b><a href="ai-log.pdf" target="_blank" rel="noopener">Open as PDF</a><button class="x" id="logx" aria-label="Close">×</button></div><article class="doc">{ai_log_html()}</article></dialog>
<script>const dlg=document.getElementById('log');document.getElementById('open-log').onclick=()=>dlg.showModal();document.getElementById('logx').onclick=()=>dlg.close();dlg.onclick=e=>{{if(e.target===dlg)dlg.close()}};
const root=document.documentElement,btn=document.getElementById('theme'),dark=()=>root.dataset.theme?root.dataset.theme==='dark':matchMedia('(prefers-color-scheme:dark)').matches,name=()=>btn.textContent=dark()?'Light':'Dark';
btn.onclick=()=>{{root.dataset.theme=dark()?'light':'dark';try{{localStorage.setItem('theme',root.dataset.theme)}}catch{{}}name()}};name();</script></body></html>"""


REPO_URL = "https://github.com/kishansreenivasan/teslo-spacey-flow/tree/main/part2"


SOURCES = [
    ("Single-stock perpetuals face US court halt on 3 exchanges, crypto.news, 29 Dec 2026", "https://crypto.news/single-stock-perpetuals-cftc-approval-halted"),
    ("Dune, RWA dataset, which includes Hyperliquid synthetic RWA perps, accessed 29 Dec 2026", "https://dune.com/docs/data-catalog/curated/rwa/overview.md"),
    ("DefiLlama, RWA platform page for trade.xyz, accessed 29 Dec 2026", "https://defillama.com/rwa/platform/trade-xyz"),
    ("Hyperliquid, API docs, info endpoint (candleSnapshot)", "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint"),
    ("trade.xyz, docs (oracle, trading sessions, discovery bounds)", "https://docs.trade.xyz/llms-full.txt"),
    ("trade.xyz, discovery bounds", "https://docs.trade.xyz/xyz-perps-specification/overview/discovery-bounds"),
    ("trade.xyz, oracle time constant changelog", "https://docs.trade.xyz/changelog/oracle-time-constant-update"),
    ("NYSE Group, 2026, 2027 and 2028 holiday and early-closing calendar", "https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/default.aspx"),
]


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
        rev = reversal_tests(rows, "weekend_move_internal")
        revA0 = reversal_tests(rows, "weekend_move")
        hn = hit_and_null(rows)
        results[c] = (rows, m, mi, rev, revA0, hn)
        all_rows += rows
        print(c, "reopen slope (perp-only W):", ci_txt(rev["gap"]), "n", rev["gap"].get("n"),
              "| W from Fri close:", ci_txt(revA0["gap"]), "| to Monday:", ci_txt(rev["monday"]))
        print(c, "corr", num(m.get("corr")), "null", num(hn["null_corr"]), "hit", hn["hits"], "/", hn["signed"],
              "p", num(hn["hit_p"]), "baseline", pct(hn["baseline"], 0))
    mon_t = (dt.datetime.combine(dt.date(2000, 1, 3), OPEN) + dt.timedelta(minutes=args.mon_offset)).strftime("%H:%M")
    fetched = sorted(os.path.basename(p) for p in glob.glob(os.path.join(args.cache, "*.json")))
    seslist = sorted(r["last_session"] for r in all_rows)
    meta = {"intervals": ",".join(intervals), "mon_ref_desc": f"{mon_t} ET on the next session",
            "conclusion_html": CONCLUSION_HTML,
            "period": (dt.date.fromisoformat(seslist[0]).strftime("%b %Y") + " to " + dt.date.fromisoformat(seslist[-1]).strftime("%b %Y")) if seslist else "no data",
            "fetched": (fetched[0].rsplit("_", 1)[-1][:-5] + " .. " + fetched[-1].rsplit("_", 1)[-1][:-5]) if fetched else "never"}
    if args.conclusion:
        meta["conclusion"] = args.conclusion
        meta["conclusion_html"] = None
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "index.html"), "w") as f:
        f.write(render_html(results, meta))
    write_csv(os.path.join(args.out, "weekend_pairs.csv"), all_rows)
    print("wrote", os.path.join(args.out, "index.html"))


if __name__ == "__main__":
    main()
