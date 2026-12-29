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
        tip = f'{r["last_session"]} → {r["next_session"]}: x {pct(a)}, y {pct(b)}' + (" (long weekend)" if r["long_weekend"] else "")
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
    "Draft, to be edited. On trade.xyz's index and gold perps, the weekend price was not undone when "
    "real-market pricing came back on Sunday evening: the slope of the first-hour reopen jump on the weekend "
    "move is close to 0 (XYZ100 -0.08, SP500 -0.08, GOLD 0.06), and full reversal (-1) is far outside every "
    "95% interval. For these markets weekend trading looks like small but genuine price discovery rather than "
    "noise. The single-stock case, NVDA, partly reverses (-0.22, interval -0.46 to -0.05), and that is the kind "
    "of contract the 29 Dec 2026 court ruling is about. The data says nothing about who trades or how they fare.")


def render_html(results: dict, meta: dict) -> str:
    head_panels, old_panels, prow, srow, trows = [], [], [], [], []
    for coin, (rows, m, mi, rev, revA0, hn) in results.items():
        label = MARKETS[coin]["label"]
        head_panels.append(scatter_xy(
            rows, "weekend_move_internal", "reopen_gap", label,
            "Weekend perp move (perp-only window)", "Jump in the first hour after reopen",
            [(0, "0 = sticks"), (-1, "−1 = snaps back")], rev["gap"]))
        old_panels.append(scatter_xy(
            rows, "weekend_move", "total_move", label,
            "Weekend perp move (Fri close → pre-reopen)", "Fri close → Monday reference",
            [(1, "y = x")], {"n": m.get("n", 0), "slope": m.get("slope", float("nan")),
                             "intercept": m.get("intercept", 0)}))
        g = rev["gap"]
        prow.append(
            f"<tr><td>{esc(label)}</td><td>{g.get('n', 0)}</td><td>{ci_txt(g)}</td><td>{num(g.get('corr'))}</td>"
            f"<td>{ci_txt(revA0['gap'])}</td><td>{ci_txt(rev['monday'])}</td>"
            f"<td>{ci_txt(rev['gap_post_regime'])} <small>n={rev['gap_post_regime'].get('n', 0)}</small></td>"
            f"<td>{ci_txt(rev['gap_exact_fri_anchor'])} <small>n={rev['gap_exact_fri_anchor'].get('n', 0)}</small></td></tr>")
        srow.append(
            f"<tr><td>{esc(label)}</td><td>{m.get('n', 0)}</td><td>{num(m.get('corr'))}</td><td>{num(hn['null_corr'])}</td>"
            f"<td>{hn['hits']}/{hn['signed']} = {pct(hn['hits']/hn['signed'] if hn['signed'] else float('nan'), 0)}</td>"
            f"<td>{num(hn['hit_p'])}</td><td>{pct(hn['baseline'], 0)}</td>"
            f"<td>{num(m.get('share_priced_in'))}</td><td>{m.get('near_bound', 'n/a')}</td></tr>")
        for r in rows:
            gap = pct(r["reopen_gap"]) if r.get("reopen_gap") is not None else "n/a"
            trows.append(
                f"<tr><td>{esc(label)}</td><td>{esc(r['last_session'])}</td><td>{esc(r['next_session'])}"
                f"{' *' if r['long_weekend'] else ''}</td><td>{num(r['p_fri_close'], 4)}<br><small>{esc(r['c_fri_close'])}</small></td>"
                f"<td>{num(r['p_int_start'], 4)}<br><small>{esc(r['c_int_start'])}</small></td>"
                f"<td>{num(r['p_pre_reopen'], 4)}<br><small>{esc(r['c_pre_reopen'])}</small></td>"
                f"<td>{num(r['p_reopen_1h'], 4) if r.get('p_reopen_1h') else 'n/a'}<br><small>{esc(r.get('c_reopen_1h', ''))}</small></td>"
                f"<td>{num(r['p_mon_ref'], 4)}<br><small>{esc(r['c_mon_ref'])}</small></td>"
                f"<td>{pct(r['weekend_move_internal'])}</td><td>{gap}</td><td>{pct(r['total_move'])}</td><td>{esc(r['intervals'])}</td></tr>")
    sources = "".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for t, u in SOURCES)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Weekend perps: price discovery or noise? trade.xyz on Hyperliquid</title>
<style>
.viz-root{{color-scheme:light;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--grid:#e6e6e6;--series-1:#257de0;--ref:#9c9c9c}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])) .viz-root{{color-scheme:dark;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--series-1:#338ced;--ref:#777}}}}
body{{margin:0}} .viz-root{{background:var(--surface-1);color:var(--text-primary);font:15px/1.5 system-ui,sans-serif;padding:24px;max-width:1100px;margin:auto}}
.muted,small,figcaption{{color:var(--text-secondary)}} .panels{{display:flex;flex-wrap:wrap;gap:16px}}
.panel{{margin:0;flex:1 1 240px}} svg{{width:100%;height:auto}} a{{color:var(--series-1)}}
.grid{{stroke:var(--grid);stroke-width:1}} .ref{{stroke:var(--ref);stroke-dasharray:4 4;stroke-width:1.5}}
.fit{{stroke:var(--text-secondary);stroke-width:2}} .dot{{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}}
.dot.long{{fill:none;stroke:var(--series-1);stroke-width:2}} .tick{{font-size:10px;fill:var(--text-secondary)}} .axis{{font-size:11px;fill:var(--text-secondary)}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border-bottom:1px solid var(--grid);padding:4px 6px;text-align:left;vertical-align:top}}
.concl{{border-left:3px solid var(--series-1);padding:4px 12px}}
</style></head><body><main class="viz-root">
<h1>Weekend stock perps: price discovery or noise?</h1>
<p>trade.xyz perps on Hyperliquid keep trading while US markets are closed. If weekend prices were noise,
they would snap back when real-market pricing returns on Sunday evening. If they carry information, they stick.</p>
<h2>Conclusion</h2><p class="concl">{esc(meta.get('conclusion', DEFAULT_CONCLUSION))}</p>
<h2>Main test: is the weekend move undone at the reopen?</h2>
<p>Each dot is one weekend. x = perp move during the perp-only window (end of external pricing on Friday to the last trade
before it resumes). y = perp move in the first hour after external pricing resumes (indices and gold: 18:00 to 19:00 ET Sunday;
NVDA: 20:05 to 21:00 ET). Noise predicts dots along the −1 line; information predicts a flat cloud on 0. Grey line: OLS fit.</p>
<div class="panels">{''.join(head_panels)}</div>
<table><tr><th>Market</th><th>n</th><th>slope of reopen jump on W [95% bootstrap]</th><th>corr</th>
<th>same, W from Friday 16:00 close</th><th>slope of move to Monday 11:00 ET on W</th><th>reopen slope, weekends from 30 Apr 2026</th><th>reopen slope, exact Friday anchor only</th></tr>
{''.join(prow)}</table>
<p class="muted">Reading: −1 = weekend move fully reversed (noise); 0 = it sticks (information); above 0 = it continues.</p>
<h2>Why the first chart was misleading</h2>
<p>The Friday-to-Monday move contains the weekend move, so the two are correlated even if the weekend knows nothing extra.
The "null" column is the correlation you get if the weekend move simply sticks and the rest is unrelated (after-reopen moves
shuffled across weekends, 2000 draws). The hit rate is shown with an exact binomial p against 50% and the "always guess the
more common sign" baseline.</p>
<table><tr><th>Market</th><th>n</th><th>corr(W,T)</th><th>null corr</th><th>sign hit</th><th>binomial p</th><th>always-same-sign baseline</th>
<th>weekend share of variance</th><th>weekends near price cap</th></tr>
{''.join(srow)}</table>
<div class="panels">{''.join(old_panels)}</div>
<h2>Method</h2>
<ul>
<li>All prices: close (last trade) of Hyperliquid candles from <code>POST {esc(API_URL)}</code>, <code>candleSnapshot</code>,
intervals {esc(meta['intervals'])} (finest available first), fetched {esc(meta['fetched'])}. Raw responses are in <code>cache/</code>.
This is Hyperliquid L1 data served by its public info endpoint; the free alternative of running a node was out of scope.</li>
<li>Anchors (US Eastern, DST via IANA tz): Friday close 16:00 (13:00 on early-close days); end of external pricing 17:00
(indices, gold) or 20:00 (NVDA); pre-reopen = last trade before external pricing resumes the evening before the next NYSE session;
reopen + 1 h; Monday reference 11:00 ET. Each price is the close of the latest candle ending at or before the anchor.</li>
<li>Weekend move W = pre-reopen / end of external pricing − 1 (perp-only). The Friday-close version (W from 16:00) is shown
for comparison; for indices it includes 16:00 to 17:00 futures trading, and for NVDA four hours of after-hours trading.</li>
<li>Calendar: NYSE holidays and early closes from NYSE Group's published calendars.</li>
<li>Weekend pricing rules (trade.xyz docs): with the underlying closed, the oracle follows an EWMA of the perp's own book
(time constant 30 min since 30 Apr 2026, 1 h from 21 Nov 2025, 8 h before), and the mark is held within ±1/max leverage of
the last external price (XYZ100 3.5%, SP500 2%, GOLD 4%, NVDA 10%).</li>
<li>Checks: OHLC sanity and gap check on every candle; no hours missing; every price below lists the UTC end time of its candle,
so any row can be compared with the trade.xyz chart.</li>
</ul>
<h2>Caveats</h2><ul>
<li>These are synthetic perps that track stocks, an index and gold. They are not tokenized securities: no ownership, no transfer agent.</li>
<li>Small samples (one point per weekend, at most about 60); XYZ100 and SP500 are nearly the same bet, so treat them as one result.</li>
<li>The reopen jump uses the perp's own price an hour after the reopen, not the CME futures print, to keep the data on chain.
If the perp lagged the oracle, the slope would be biased toward 0.</li>
<li>Before June 2026 only 2-hour candles exist; in winter this can move the Friday anchor an hour early (see the "exact Friday anchor" column).</li>
<li>The oracle rule changed on 30 Apr 2026, so earlier weekends may behave differently (see that column).</li>
<li>Four markets and several statistics: read single p-values with care.</li>
</ul>
<h2>Sources</h2><ul>{sources}</ul>
<h2>Every weekend (table view)</h2>
<table><tr><th>Market</th><th>Last session</th><th>Next session (* long)</th><th>Fri close</th><th>End ext. pricing</th><th>Pre-reopen</th><th>Reopen + 1 h</th><th>Monday ref</th><th>W (perp-only)</th><th>Reopen jump</th><th>Fri → Mon</th><th>interval</th></tr>
{''.join(trows)}</table>
</main></body></html>"""


SOURCES = [
    ("Hyperliquid API docs: info endpoint (candleSnapshot, HIP-3 naming)", "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint"),
    ("trade.xyz docs (oracle, sessions, discovery bounds)", "https://docs.trade.xyz/llms-full.txt"),
    ("trade.xyz discovery bounds", "https://docs.trade.xyz/xyz-perps-specification/overview/discovery-bounds"),
    ("trade.xyz oracle time constant changelog", "https://docs.trade.xyz/changelog/oracle-time-constant-update"),
    ("NYSE 2026-2028 holiday and early-close calendar", "https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/default.aspx"),
    ("Court halts CFTC approval of single-stock perps, 29 Dec 2026 (crypto.news)", "https://crypto.news/single-stock-perpetuals-cftc-approval-halted"),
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
