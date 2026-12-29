"""Derive V3 custody on Ethereum, read straight from the chain (stdlib only).

What it does
1. Finds the block where the WithdrawalOutbox proxy was deployed (binary search on eth_getCode).
2. Reads every AssetRegistered log of the WithdrawalOutbox -> on-chain asset -> token -> vault list.
3. balanceOf(token, contract) for every token (registered + README table) on the five Derive contracts
   at the latest block, plus native ETH balance.
4. Daily series: the same balances on the custody contract(s) at the last block of each UTC day
   since 2026-10-06 (historical eth_call on a free archive RPC).
5. USD: Chainlink ETH/USD, BTC/USD, XAU/USD read via eth_call at the same block. Stablecoins = 1.
   wstETH via stEthPerToken() (stETH taken as 1 ETH), weETH via getRate(), sUSDe via convertToAssets().
   BTC wrappers (WBTC, cbBTC, cbBTC_B, LBTC) priced at BTC/USD (peg assumed). DRV and others unpriced.

Every raw RPC request/response is appended to cache/rpc_log.jsonl. Results go to out/derive.json,
out/daily.csv and out/index.html.

    python3 derive_rpc.py              # full run
    python3 derive_rpc.py --no-daily   # latest block only
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import html
import itertools
import json
import os
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UTC = dt.timezone.utc

# Free endpoints. publicnode: latest-state only. The others served historical eth_call when tested
# on 2026-12-29. getLogs block-range limits: tenderly 1500, cloudflare 800.
LATEST_RPCS = ["https://ethereum-rpc.publicnode.com", "https://cloudflare-eth.com",
               "https://gateway.tenderly.co/public/mainnet"]
ARCHIVE_RPCS = ["https://cloudflare-eth.com", "https://gateway.tenderly.co/public/mainnet",
                "https://eth.drpc.org", "https://eth.merkle.io"]
LOG_RPCS = [("https://gateway.tenderly.co/public/mainnet", 1500), ("https://cloudflare-eth.com", 800)]

CONTRACTS = {
    "ACTION_MANAGER": "0xE366CcA474968e33b777E13905829A3b800CFAD3",
    "VAPP": "0xd330145C17fB6EF2a21ACf1275Ce683A305F58BB",
    "WITHDRAWAL_OUTBOX": "0x7c743D79C9C595cE332314503d84cBBb4E85FA63",
    "SPOT_VAULT": "0x2e7dF4fAf35a1599979C7E764444e112d936ec42",
    "WITHDRAW_FACTORY": "0xFec48bBC648bd2284520d862Ec67fc68F709915e",
}
TOPIC_ASSET_REGISTERED = "0xff7417903c2cb5ebcca498edaad5a116d4b2e934bd25ccf5d79fdaff2dd2f22d"

# README table (full addresses only; the README truncates the OFT addresses, those come from logs).
README_TOKENS = {
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": "USDC",
    "0xdac17f958d2ee523a2206206994597c13d831ec7": "USDT",
    "0x4c9edd5852cd905f086c759e8383e09bff1e68b3": "USDe",
    "0x9d39a5de30e57443bff2a8307a4256c8797a3497": "sUSDe",
    "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2": "WETH",
    "0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0": "wstETH",
    "0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee": "weETH",
    "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599": "WBTC",
    "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf": "cbBTC",
    "0x2e3023ca882ee359ebfa69b740be318df1b5cd7c": "cbBTC_B",
    "0x8236a87084f8b84306f72007f36f2618a5634494": "LBTC",
    "0x68749665ff8d2d112fa859aa293f07a622782f38": "XAUT",
    "0xb1d1eae60eea9525032a6dcb4c1ce336a1de71be": "DRV",
}
STABLE_SYMBOLS = {"USDC", "USDT", "USDE"}
GROUP_BY_LABEL = {
    "USDC": "Stablecoins", "USDT": "Stablecoins", "USDe": "Stablecoins", "sUSDe": "Stablecoins",
    "WETH": "ETH family", "wstETH": "ETH family", "weETH": "ETH family",
    "WBTC": "BTC family", "cbBTC": "BTC family", "cbBTC_B": "BTC family", "LBTC": "BTC family",
    "XAUT": "XAUT", "XAUt": "XAUT", "DRV": "DRV",
    "AUSD": "Stablecoins", "hemiBTC": "BTC family",
}
# Strands.DACAP.BitGo.* receipt tokens: no on-chain price or exchange rate (asset(), convertToAssets(),
# pricePerShare(), getRate() all revert), so they get their own group and stay unpriced.
GROUPS = ["Stablecoins", "ETH family", "BTC family", "XAUT", "DRV", "Strands receipts", "Other"]


def group_of(label):
    if label.startswith("Strands."):
        return "Strands receipts"
    return GROUP_BY_LABEL.get(label.split("@")[0], "Other")

# Chainlink aggregator proxies on Ethereum mainnet, resolved from ENS (eth-usd.data.eth etc.) on 2026-12-29
# and checked at run time by description(). (XAU was first typed from memory wrong; ENS caught it.)
FEEDS = {
    "ETH/USD": "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419",
    "BTC/USD": "0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c",
    "XAU/USD": "0x214ed9da11d2fbe465a6fc601a91e62ebec1a0d6",
    "SOL/USD": "0x4ffc43a60e009b551865a93d232e33fce9f01507",
}
V3_START = dt.date(2026, 10, 6)


# ---------------------------------------------------------------------------
# keccak256 (pure Python) to derive selectors and check the README topic hashes
# ---------------------------------------------------------------------------
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
       0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
       0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
       0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _f(s):
    for rc in _RC:
        c = [s[x][0] ^ s[x][1] ^ s[x][2] ^ s[x][3] ^ s[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & _M) for x in range(5)]
        s = [[s[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                r = _ROT[x][y]
                b[y][(2 * x + 3 * y) % 5] = ((s[x][y] << r) | (s[x][y] >> (64 - r))) & _M if r else s[x][y]
        s = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        s[0][0] ^= rc
    return s


def keccak256(data: bytes) -> bytes:
    rate = 136
    p = bytearray(data) + b"\x01"
    p += b"\x00" * ((-len(p)) % rate)
    p[-1] |= 0x80
    s = [[0] * 5 for _ in range(5)]
    for off in range(0, len(p), rate):
        blk = p[off:off + rate]
        for i in range(rate // 8):
            s[i % 5][i // 5] ^= int.from_bytes(blk[8 * i:8 * i + 8], "little")
        s = _f(s)
    out = b"".join(s[i % 5][i // 5].to_bytes(8, "little") for i in range(4))
    return out


def sel(sig: str) -> str:
    return "0x" + keccak256(sig.encode()).hex()[:8]


def topic(sig: str) -> str:
    return "0x" + keccak256(sig.encode()).hex()


# ---------------------------------------------------------------------------
# JSON-RPC with retries, endpoint rotation and a raw log
# ---------------------------------------------------------------------------
class RPC:
    def __init__(self, log_path):
        self.log = open(log_path, "a")
        self.lock = threading.Lock()
        self.ids = itertools.count(1)
        self.rr = itertools.count()
        self.calls = 0
        # Reuse earlier good answers for identical requests (pinned block numbers only).
        self.cache = {}
        if os.path.exists(log_path):
            for line in open(log_path):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                r = d["response"].get("result")
                prm = d["request"]["params"]
                if r in (None, "0x", "") or "latest" in json.dumps(prm):
                    continue
                self.cache[json.dumps([d["request"]["method"], prm], sort_keys=True)] = r

    def call(self, method, params, endpoints, tries=8):
        key = json.dumps([method, params], sort_keys=True)
        if key in self.cache:
            return self.cache[key]
        last = None
        for k in range(tries):
            url = endpoints[(next(self.rr) + k) % len(endpoints)]
            body = {"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}
            req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "derive-custody-study/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    resp = json.loads(r.read().decode())
            except Exception as e:  # network / HTTP error -> back off, next endpoint
                last = f"{url}: {e}"
                time.sleep(min(2 ** k * 0.5, 10))
                continue
            with self.lock:
                self.calls += 1
                self.log.write(json.dumps({"url": url, "request": body, "response": resp}) + "\n")
            if "error" in resp:
                last = f"{url}: {resp['error']}"
                time.sleep(min(2 ** k * 0.5, 10))
                continue
            if method == "eth_call" and resp.get("result") in ("0x", "", None):
                # Seen on 2026-12-29: cloudflare-eth.com answered "0x" for balanceOf at recent blocks,
                # which an earlier version read as a zero balance. Never accept an empty eth_call.
                last = f"{url}: empty eth_call result"
                continue
            if "latest" not in json.dumps(params):
                self.cache[key] = resp["result"]
            return resp["result"]
        raise RuntimeError(f"{method} failed after {tries} tries: {last}")

    def eth_call(self, to, data, block, archive=True):
        tag = block if isinstance(block, str) else hex(block)
        return self.call("eth_call", [{"to": to, "data": data}, tag], ARCHIVE_RPCS if archive else LATEST_RPCS)


def pad_addr(a):
    return a.lower().replace("0x", "").rjust(64, "0")


def u(hexs):
    return int(hexs, 16) if hexs and hexs != "0x" else 0


def signed(x, bits=256):
    return x - (1 << bits) if x >> (bits - 1) else x


def decode_string(res):
    b = bytes.fromhex(res[2:])
    if len(b) == 32:  # bytes32 symbol (old tokens)
        return b.rstrip(b"\x00").decode(errors="replace")
    if len(b) >= 64:
        off = int.from_bytes(b[:32], "big")
        n = int.from_bytes(b[off:off + 32], "big")
        return b[off + 32:off + 32 + n].decode(errors="replace")
    return ""


# ---------------------------------------------------------------------------
def block_ts(rpc, n):
    b = rpc.call("eth_getBlockByNumber", [hex(n), False], ARCHIVE_RPCS)
    return u(b["timestamp"])


def block_at_or_before(rpc, ts, latest, latest_ts):
    g = max(0, latest - (latest_ts - ts) // 12)
    for _ in range(60):
        t = block_ts(rpc, g)
        if t > ts:
            g -= max(1, (t - ts) // 12)
            continue
        if g == latest or block_ts(rpc, g + 1) > ts:
            return g
        g += max(1, (ts - t) // 13)
    raise RuntimeError(f"block search did not converge for ts={ts}")


def creation_block(rpc, addr, latest):
    lo, hi = 0, latest
    if rpc.call("eth_getCode", [addr, hex(hi)], ARCHIVE_RPCS) in ("0x", ""):
        return None
    lo = max(0, latest - 3_000_000)  # ~1.1 years; contracts are 2026
    if rpc.call("eth_getCode", [addr, hex(lo)], ARCHIVE_RPCS) not in ("0x", ""):
        lo = 0
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if rpc.call("eth_getCode", [addr, hex(mid)], ARCHIVE_RPCS) in ("0x", ""):
            lo = mid
        else:
            hi = mid
    return hi


def get_logs(rpc, addr, topics, start, end):
    out = []
    b = start
    ep = 0
    while b <= end:
        url, step = LOG_RPCS[ep]
        e = min(end, b + step - 1)
        try:
            res = rpc.call("eth_getLogs", [{"address": addr, "topics": topics,
                                             "fromBlock": hex(b), "toBlock": hex(e)}], [url], tries=4)
        except RuntimeError as err:
            print("  getLogs fallback:", err, file=sys.stderr)
            ep = (ep + 1) % len(LOG_RPCS)
            continue
        out.extend(res)
        b = e + 1
    return out


def balance(rpc, token, holder, block):
    return u(rpc.eth_call(token, BAL + pad_addr(holder), block))


def feed_price(rpc, feed, block):
    r = rpc.eth_call(feed, LRD, block)
    words = [r[2 + 64 * i: 2 + 64 * (i + 1)] for i in range(5)]
    return signed(int(words[1], 16)), int(words[3], 16)  # answer, updatedAt


def prices_at(rpc, block, feed_dec, tokens):
    """USD price per whole token at `block`, and notes. Returns {token: price or None}."""
    p = {}
    fx = {}
    for name, addr in FEEDS.items():
        ans, upd = feed_price(rpc, addr, block)
        fx[name] = ans / 10 ** feed_dec[name]
        fx[name + "_updatedAt"] = upd
    for t, info in tokens.items():
        lab = info["label"]
        sym = info["symbol"].upper()
        lab = lab.split("@")[0]
        if lab in ("USDC", "USDT", "USDe", "AUSD") or sym in STABLE_SYMBOLS:
            p[t] = 1.0
        elif lab == "sUSDe":
            p[t] = u(rpc.eth_call(t, CTA + hex(10 ** 18)[2:].rjust(64, "0"), block)) / 1e18
        elif lab == "WETH":
            p[t] = fx["ETH/USD"]
        elif lab == "wstETH":
            p[t] = u(rpc.eth_call(t, STETH_PER, block)) / 1e18 * fx["ETH/USD"]
        elif lab == "weETH":
            p[t] = u(rpc.eth_call(t, GETRATE, block)) / 1e18 * fx["ETH/USD"]
        elif lab == "wSOL":
            p[t] = fx["SOL/USD"]
        elif GROUP_BY_LABEL.get(lab) == "BTC family":
            p[t] = fx["BTC/USD"]
        elif lab == "XAUT":
            p[t] = fx["XAU/USD"]
        else:
            p[t] = None
    return p, fx


BAL = sel("balanceOf(address)")
DEC = sel("decimals()")
SYM = sel("symbol()")
LRD = sel("latestRoundData()")
DESC = sel("description()")
STETH_PER = sel("stEthPerToken()")
GETRATE = sel("getRate()")
CTA = sel("convertToAssets(uint256)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-daily", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)
    os.makedirs(os.path.join(HERE, "cache"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    rpc = RPC(os.path.join(HERE, "cache", "rpc_log.jsonl"))
    report = {"run_at": dt.datetime.now(UTC).isoformat(timespec="seconds"), "checks": {}}

    # keccak self-check and README topic hashes
    assert topic("Transfer(address,address,uint256)") == \
        "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef", "keccak broken"
    assert BAL == "0x70a08231" and DEC == "0x313ce567", "selector mismatch"
    report["checks"]["AssetRegistered_topic_matches_README"] = \
        topic("AssetRegistered(address,address,address,uint8)") == TOPIC_ASSET_REGISTERED

    latest = u(rpc.call("eth_blockNumber", [], LATEST_RPCS))
    latest_ts = block_ts(rpc, latest)
    report["latest_block"] = latest
    report["latest_block_time"] = dt.datetime.fromtimestamp(latest_ts, UTC).isoformat()
    print("latest block", latest, report["latest_block_time"])

    # Chainlink feed check
    feed_dec = {}
    report["feeds"] = {}
    for name, addr in FEEDS.items():
        desc = decode_string(rpc.eth_call(addr, DESC, latest))
        feed_dec[name] = u(rpc.eth_call(addr, DEC, latest))
        report["feeds"][name] = {"address": addr, "description": desc, "decimals": feed_dec[name]}
        if desc.replace(" ", "") != name:
            raise SystemExit(f"feed {addr} says {desc!r}, expected {name}")
    print("feeds ok", report["feeds"])

    # 1-2. registry from logs
    created = {k: creation_block(rpc, a, latest) for k, a in CONTRACTS.items()}
    report["creation_blocks"] = created
    print("creation blocks", created)
    start = created["WITHDRAWAL_OUTBOX"]
    logs = get_logs(rpc, CONTRACTS["WITHDRAWAL_OUTBOX"], [TOPIC_ASSET_REGISTERED], start, latest)
    registry = []
    for lg in logs:
        registry.append({
            "asset": "0x" + lg["topics"][1][-40:], "token": "0x" + lg["topics"][2][-40:],
            "vault": "0x" + lg["topics"][3][-40:], "decimals": u(lg["data"][:66]),
            "block": u(lg["blockNumber"]), "tx": lg["transactionHash"]})
    report["asset_registered"] = registry
    print(f"AssetRegistered logs: {len(registry)}")

    # token universe
    tokens = {}
    for t in list(README_TOKENS) + [r["token"].lower() for r in registry]:
        if t in tokens:
            continue
        code = rpc.call("eth_getCode", [t, "latest"], LATEST_RPCS)
        if code in ("0x", ""):
            tokens[t] = {"label": README_TOKENS.get(t, "?"), "symbol": "", "decimals": None, "no_code": True}
            continue
        sym = decode_string(rpc.eth_call(t, SYM, latest))
        dec = u(rpc.eth_call(t, DEC, latest))
        lab = README_TOKENS.get(t, sym)
        if any(i["label"] == lab for i in tokens.values()):
            lab = f"{lab}@{t[:8]}"  # same symbol, different contract
        tokens[t] = {"label": lab, "symbol": sym, "decimals": dec,
                     "group": group_of(lab),
                     "registered": any(r["token"].lower() == t for r in registry),
                     "reg_block": min([r["block"] for r in registry if r["token"].lower() == t] or [0]),
                     "in_readme": t in README_TOKENS}
    for r in registry:
        r["token_symbol"] = tokens[r["token"].lower()]["symbol"]
        r["decimals_match_token"] = r["decimals"] == tokens[r["token"].lower()]["decimals"]
    tokens = {t: i for t, i in tokens.items() if not i.get("no_code")}
    report["tokens"] = tokens

    # 3. latest balances on every contract
    holdings = {}
    jobs = [(t, k) for t in tokens for k in CONTRACTS]
    with cf.ThreadPoolExecutor(args.workers) as ex:
        res = ex.map(lambda j: balance(rpc, j[0], CONTRACTS[j[1]], latest), jobs)
        for (t, k), b in zip(jobs, res):
            if b:
                holdings.setdefault(k, {})[t] = b
    eth_bal = {k: u(rpc.call("eth_getBalance", [a, hex(latest)], ARCHIVE_RPCS)) for k, a in CONTRACTS.items()}
    report["native_eth_wei"] = eth_bal
    px, fx = prices_at(rpc, latest, feed_dec, tokens)
    report["fx_latest"] = fx
    latest_rows = []
    for k, hs in holdings.items():
        for t, raw in hs.items():
            i = tokens[t]
            units = raw / 10 ** i["decimals"]
            latest_rows.append({"holder": k, "token": t, "label": i["label"], "symbol": i["symbol"],
                                "group": i["group"], "raw": str(raw), "units": units,
                                "price_usd": px[t], "usd": units * px[t] if px[t] is not None else None})
    latest_rows.sort(key=lambda r: -(r["usd"] or 0))
    report["latest_balances"] = latest_rows
    for r in latest_rows:
        print(f"{r['holder']:18} {r['label']:10} {r['units']:>22,.4f}  ${r['usd'] or 0:>18,.0f}")

    custody = sorted({r["holder"] for r in latest_rows})
    report["custody_holders"] = custody

    # 4-5. daily series
    daily = []
    if not args.no_daily:
        d = V3_START - dt.timedelta(days=1)  # include the day before launch as a baseline
        today = dt.datetime.fromtimestamp(latest_ts, UTC).date()
        days = []
        while d < today:
            days.append(d)
            d += dt.timedelta(days=1)
        for day in days:
            ts = int(dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0), UTC).timestamp()) - 1
            blk = block_at_or_before(rpc, ts, latest, latest_ts)
            # a token can only be held after the outbox registered it (skips calls to not-yet-deployed tokens)
            jobs = [(t, k) for k in custody for t in tokens if tokens[t]["reg_block"] <= blk]
            with cf.ThreadPoolExecutor(args.workers) as ex:
                bals = list(ex.map(lambda j: balance(rpc, j[0], CONTRACTS[j[1]], blk), jobs))
            p, f = prices_at(rpc, blk, feed_dec, tokens)
            row = {"date": day.isoformat(), "block": blk, "eth_usd": f["ETH/USD"], "btc_usd": f["BTC/USD"],
                   "xau_usd": f["XAU/USD"], "tokens": {}}
            for (t, k), b in zip(jobs, bals):
                if not b:
                    continue
                units = b / 10 ** tokens[t]["decimals"]
                e = row["tokens"].setdefault(tokens[t]["label"], {"units": 0.0, "usd": 0.0, "unpriced": False})
                e["units"] += units
                if p[t] is None:
                    e["unpriced"] = True
                else:
                    e["usd"] += units * p[t]
            g = {x: 0.0 for x in GROUPS}
            for lab, e in row["tokens"].items():
                g[group_of(lab)] += e["usd"]
            row["group_usd"] = g
            row["total_usd"] = sum(g.values())
            daily.append(row)
            print(day, blk, f"total ${row['total_usd']:,.0f}", {k: round(v / 1e6, 2) for k, v in g.items()})
    report["daily"] = daily
    report["rpc_calls"] = rpc.calls

    # group shares at latest
    g = {x: 0.0 for x in GROUPS}
    for r in latest_rows:
        if r["usd"]:
            g[r["group"]] += r["usd"]
    tot = sum(g.values())
    report["latest_group_usd"] = g
    report["latest_group_share"] = {k: (v / tot if tot else None) for k, v in g.items()}
    report["unpriced_latest"] = [r["label"] for r in latest_rows if r["usd"] is None]

    with open(os.path.join(HERE, "out", "derive.json"), "w") as fh:
        json.dump(report, fh, indent=1, default=str)
    with open(os.path.join(HERE, "out", "daily.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "block", "total_usd"] + GROUPS + ["eth_usd", "btc_usd", "xau_usd"])
        for r in daily:
            w.writerow([r["date"], r["block"], round(r["total_usd"], 2)] +
                       [round(r["group_usd"][x], 2) for x in GROUPS] + [r["eth_usd"], r["btc_usd"], r["xau_usd"]])
    with open(os.path.join(HERE, "out", "index.html"), "w") as fh:
        fh.write(render_html(report))
    print("group share latest:", {k: f"{v:.2%}" for k, v in report["latest_group_share"].items() if v is not None})
    print("rpc calls:", rpc.calls)


COLORS = {"Stablecoins": "#2a6f97", "ETH family": "#7b6cd9", "BTC family": "#e09f3e",
          "XAUT": "#c9a227", "DRV": "#3c9d5d", "Strands receipts": "#b05f8a", "Other": "#999999"}


def render_html(rep):
    rows = rep["daily"]
    svg = ""
    if rows:
        W, H, P = 860, 300, 40
        mx = max(r["total_usd"] for r in rows) or 1
        n = len(rows)
        xs = [P + i * (W - 2 * P) / max(1, n - 1) for i in range(n)]
        base = [0.0] * n
        paths = []
        for gname in GROUPS:
            top = [base[i] + rows[i]["group_usd"][gname] for i in range(n)]
            y = lambda v: H - P - v / mx * (H - 2 * P)
            pts = [f"{xs[i]:.1f},{y(top[i]):.1f}" for i in range(n)] + \
                  [f"{xs[i]:.1f},{y(base[i]):.1f}" for i in reversed(range(n))]
            paths.append(f'<polygon points="{" ".join(pts)}" fill="{COLORS[gname]}" opacity="0.85"><title>{gname}</title></polygon>')
            base = top
        labels = f'<text x="{P}" y="{H-12}" font-size="11">{rows[0]["date"]}</text>' \
                 f'<text x="{W-P}" y="{H-12}" font-size="11" text-anchor="end">{rows[-1]["date"]}</text>' \
                 f'<text x="{P}" y="{P-8}" font-size="11">${mx/1e6:,.1f}M</text>'
        svg = f'<svg viewBox="0 0 {W} {H}" width="100%">{"".join(paths)}{labels}</svg>'
    legend = " ".join(f'<span style="color:{c}">■</span> {html.escape(g)}' for g, c in COLORS.items())
    share = "".join(f"<tr><td>{html.escape(k)}</td><td>${rep['latest_group_usd'][k]:,.0f}</td>"
                    f"<td>{(v or 0):.2%}</td></tr>" for k, v in rep["latest_group_share"].items())
    def money(v, d):
        return "unpriced" if v is None else f"${v:,.{d}f}"
    bal = "".join(f"<tr><td>{html.escape(r['holder'])}</td><td>{html.escape(r['label'])}</td><td>{html.escape(r['group'])}</td>"
                  f"<td>{r['units']:,.4f}</td><td>{money(r['price_usd'], 2)}</td><td>{money(r['usd'], 0)}</td></tr>"
                  for r in rep["latest_balances"])
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Derive V3 on-chain custody mix</title>
<style>body{{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#222}}
table{{border-collapse:collapse}}td,th{{border-bottom:1px solid #ddd;padding:4px 10px;text-align:right}}
td:first-child,th:first-child{{text-align:left}}small{{color:#666}}</style></head><body>
<h1>Derive V3: what users keep in its Ethereum contracts</h1>
<p><small>Block {rep['latest_block']} ({html.escape(rep['latest_block_time'])}). All balances are ERC20 balanceOf via eth_call;
USD from Chainlink ETH/USD, BTC/USD, XAU/USD at the same block; USDC/USDT/USDe = $1. Raw RPC log in cache/.</small></p>
<h2>Share by group, latest block</h2><table><tr><th>Group</th><th>USD</th><th>Share</th></tr>{share}</table>
<h2>Daily USD by group (end of UTC day)</h2><p>{legend}</p>{svg}
<h2>Balances by contract, latest block</h2>
<table><tr><th>Contract</th><th>Token</th><th>Group</th><th>Units</th><th>Price</th><th>USD</th></tr>{bal}</table>
<p><small>Unpriced: {html.escape(', '.join(rep['unpriced_latest']) or 'none')}. Off-chain collateral (FalconX) and
balances not yet swept into custody are not counted. Balance is all user funds, not only options margin.</small></p>
</body></html>"""


if __name__ == "__main__":
    main()
