"""KXLOWTMIA two-sided market-making WITH exit cost. Pre-registered in
docs/research/md/2026-12-01-mm-lows-exit-cost-prereg.md — read that first; this script
implements it literally (fill models F-TRADE/F-THROUGH/F-BOOK x exits X-CROSS/X-HOLD/X-PASSIVE).

    uv run python scripts/analysis/mm_lows_exit_cost.py fetch-trades   # read-only public GETs, cached
    flock /tmp/claude-1000/heavy_analysis.lock uv run python scripts/analysis/mm_lows_exit_cost.py run
    uv run python scripts/analysis/mm_lows_exit_cost.py selftest

Research only: no authenticated calls, no order paths.
"""
from __future__ import annotations

import bisect
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

SERIES = "KXLOWTMIA"
START, SPLIT, END = date(2026, 8, 25), date(2026, 10, 7), date(2026, 11, 17)  # H2 = [SPLIT, END]
CACHE = Path(__file__).resolve().parents[2] / "data" / "mm_lows_trades_kxlowtmia.json"
BASE = "https://api.elections.kalshi.com/trade-api/v2"
CLIP = 2.0
MIN_SPREAD = 3
MAX_GAP = timedelta(minutes=7)
CROSS_RETRY = timedelta(minutes=30)
PASSIVE_WAIT = timedelta(minutes=60)


def fee_c(rate: float, qty: float, price_c: float) -> float:
    """Kalshi fee in cents PER CONTRACT, rounded up to the cent per order."""
    if qty <= 0:
        return 0.0
    p = price_c / 100.0
    return math.ceil(round(rate * qty * p * (1 - p) * 100, 9)) / qty


maker_fee = lambda q, p: fee_c(0.0175, q, p)
taker_fee = lambda q, p: fee_c(0.07, q, p)


def walk(levels: list[tuple[int, int]], qty: float) -> tuple[float, float]:
    """levels = [(price_c, size)] best-first. Returns (qty_taken, total_cents)."""
    got, cost = 0.0, 0.0
    for p, s in levels:
        take = min(s, qty - got)
        got += take
        cost += take * p
        if got >= qty - 1e-9:
            break
    return got, cost


def resolved_yes(low: float, c: dict) -> bool:
    t = c["bracket_type"]
    if t == "greater_than":
        return low > c["strike_low"]
    if t == "less_than":
        return low < c["strike_high"]
    return c["strike_low"] <= low <= c["strike_high"]


# ---------------------------------------------------------------- trades cache
def fetch_trades() -> int:
    import httpx
    from weather_markets.db import get_connection

    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT ticker FROM contracts WHERE series=%s AND target_date BETWEEN %s AND %s",
                    (SERIES, START, END))
        tickers = [r[0] for r in cur.fetchall()]
    conn.close()
    out = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    with httpx.Client(headers={"Accept": "application/json"}, timeout=30) as cl:
        for i, tk in enumerate(tickers):
            if tk in out:
                continue
            rows, seen = [], set()
            for ep in ("historical/trades", "markets/trades"):
                cursor = None
                for _ in range(50):
                    params = {"ticker": tk, "limit": 1000, **({"cursor": cursor} if cursor else {})}
                    for attempt in range(5):
                        r = cl.get(f"{BASE}/{ep}", params=params)
                        if r.status_code != 429:
                            break
                        time.sleep(2 ** attempt)
                    r.raise_for_status()
                    j = r.json()
                    for t in j.get("trades") or []:
                        if t["trade_id"] not in seen:
                            seen.add(t["trade_id"])
                            rows.append([t["created_time"], t["taker_side"],
                                         float(t["yes_price_dollars"]) * 100, float(t["count_fp"])])
                    cursor = j.get("cursor")
                    time.sleep(0.15)
                    if not cursor:
                        break
            out[tk] = rows
            if i % 50 == 0:
                print(f"{i}/{len(tickers)} {tk} {len(rows)} trades", flush=True)
                CACHE.parent.mkdir(exist_ok=True)
                CACHE.write_text(json.dumps(out))
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(out))
    print(f"cached {len(out)} tickers, {sum(len(v) for v in out.values())} trades -> {CACHE}")
    return 0


# ---------------------------------------------------------------- simulation
class Book:
    """One snapshot: yes bids best-first, yes asks best-first (from no bids)."""
    __slots__ = ("t", "bids", "asks")

    def __init__(self, t, bids, asks):
        self.t, self.bids, self.asks = t, bids, asks


def load_books(cur, ticker: str) -> list[Book]:
    cur.execute("SELECT snapshot_at, side, price_cents, qty FROM orderbook_snapshots "
                "WHERE ticker=%s ORDER BY snapshot_at", (ticker,))
    by = defaultdict(lambda: ([], []))
    for t, side, p, q in cur.fetchall():
        (by[t][0] if side == "yes" else by[t][1]).append((p, q))
    books = []
    for t in sorted(by):
        yb, nb = by[t]
        books.append(Book(t, sorted(yb, reverse=True), sorted(((100 - p, q) for p, q in nb))))
    return books


def fills_in(trades, t0, t1, b, a, model, nxt: Book):
    """Return (bid_qty, ask_qty) filled during (t0, t1]."""
    if model == "F-BOOK":
        bq = CLIP if nxt.asks and nxt.asks[0][0] <= b else 0.0
        aq = CLIP if nxt.bids and nxt.bids[0][0] >= a else 0.0
        return bq, aq
    strict = model == "F-THROUGH"
    i = bisect.bisect_right(trades, (t0,))
    bq = aq = 0.0
    while i < len(trades) and trades[i][0] <= t1:
        _, side, px, q = trades[i]
        if side == "no" and (px < b if strict else px <= b):
            bq += q
        elif side == "yes" and (px > a if strict else px >= a):
            aq += q
        i += 1
    return min(CLIP, bq), min(CLIP, aq)


def cross_exit(books, k: int, long_yes: bool, qty: float, settle_c: float) -> float:
    """Exit qty at books[k] onward by crossing (walk depth, taker fee). Returns total cents received
    (long) or paid (short) INCLUDING fees as signed P&L contribution of the exit leg."""
    left, pnl, t_end = qty, 0.0, books[k].t + CROSS_RETRY
    while k < len(books) and books[k].t <= t_end and left > 1e-9:
        got, cash = walk(books[k].bids if long_yes else books[k].asks, left)
        if got > 0:
            px = cash / got
            pnl += (cash if long_yes else -cash) - taker_fee(got, px) * got
            left -= got
        k += 1
    if left > 1e-9:  # never found a book: hold to settlement
        pnl += settle_c * left if long_yes else -settle_c * left
    return pnl


def simulate(books, trades, last_t, settle_c, model, exit_mode):
    """Yield (qty, net_pnl_cents_total) per fill event."""
    res = []
    for k in range(len(books) - 1):
        bk, nx = books[k], books[k + 1]
        if bk.t >= last_t or not bk.bids or not bk.asks or nx.t - bk.t > MAX_GAP:
            continue
        B, A = bk.bids[0][0], bk.asks[0][0]
        if A - B < MIN_SPREAD:
            continue
        b, a = B + 1, A - 1
        bq, aq = fills_in(trades, bk.t, nx.t, b, a, model, nx)
        paired = min(bq, aq)
        if paired > 0:
            res.append((2 * paired, paired * (a - b) - paired * (maker_fee(paired, b) + maker_fee(paired, a))))
        for long_yes, q, px in ((True, bq - paired, b), (False, aq - paired, a)):
            if q <= 1e-9:
                continue
            entry = (-px if long_yes else px) * q - maker_fee(q, px) * q
            if exit_mode == "X-HOLD":
                ex = (settle_c if long_yes else -settle_c) * q
            elif exit_mode == "X-CROSS":
                ex = cross_exit(books, k + 1, long_yes, q, settle_c)
            else:  # X-PASSIVE: opposite quote rests at entry-epoch level (a if long, b if short)
                ex, left, j = 0.0, q, k + 1
                while j < len(books) - 1 and books[j].t - nx.t <= PASSIVE_WAIT and left > 1e-9:
                    if books[j].t >= last_t:
                        break
                    fb, fa = fills_in(trades, books[j].t, books[j + 1].t, b, a, model, books[j + 1])
                    f = min(left, fa if long_yes else fb)
                    if f > 0:
                        opx = a if long_yes else b
                        ex += (opx if long_yes else -opx) * f - maker_fee(f, opx) * f
                        left -= f
                    j += 1
                if left > 1e-9:
                    ex += cross_exit(books, min(j, len(books) - 1), long_yes, left, settle_c)
            # pnl = entry cash + exit cash; long: -b*q + sell; short: +a*q - buy
            res.append((q, entry + ex))
    return res


def summarize(rows):
    """rows: [(target_date, qty, pnl)] -> dict for H1, H2, ALL."""
    out = {}
    for name, lo, hi in (("H1", START, SPLIT - timedelta(days=1)), ("H2", SPLIT, END), ("ALL", START, END)):
        day = defaultdict(lambda: [0.0, 0.0])
        for d, q, p in rows:
            if lo <= d <= hi:
                day[d][0] += q
                day[d][1] += p
        Q = sum(v[0] for v in day.values())
        P = sum(v[1] for v in day.values())
        per = [v[1] / v[0] for v in day.values() if v[0] > 0]
        t = (statistics.mean(per) / (statistics.stdev(per) / math.sqrt(len(per)))
             if len(per) > 2 and statistics.stdev(per) > 0 else float("nan"))
        out[name] = dict(contracts=Q, net_c=P / Q if Q else float("nan"), days=len(per), t=t, dollars=P / 100)
    return out


def run() -> int:
    from weather_markets.db import get_connection

    trades_all = json.loads(CACHE.read_text())
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT ticker, target_date, bracket_type, strike_low, strike_high, last_trading_time "
                "FROM contracts WHERE series=%s AND target_date BETWEEN %s AND %s ORDER BY target_date",
                (SERIES, START, END))
    contracts = [dict(zip(("ticker", "target_date", "bracket_type", "strike_low", "strike_high", "last_t"), r))
                 for r in cur.fetchall()]
    cur.execute("SELECT date, low_temp_f FROM observations WHERE station_id='KMIA' AND low_temp_f IS NOT NULL")
    lows = dict(cur.fetchall())

    combos = [(m, x) for m in ("F-TRADE", "F-THROUGH", "F-BOOK") for x in ("X-CROSS", "X-HOLD", "X-PASSIVE")]
    rows = {c: [] for c in combos}
    n_epochs = n_ticks = n_skip = 0
    for c in contracts:
        low = lows.get(c["target_date"])
        if low is None:
            n_skip += 1
            continue
        settle_c = 100.0 if resolved_yes(low, c) else 0.0
        books = load_books(cur, c["ticker"])
        if len(books) < 2:
            continue
        n_ticks += 1
        n_epochs += len(books)
        tr = sorted((datetime.fromisoformat(t.replace("Z", "+00:00")), s, p, q)
                    for t, s, p, q in trades_all.get(c["ticker"], []))
        for combo in combos:
            for q, p in simulate(books, tr, c["last_t"], settle_c, *combo):
                rows[combo].append((c["target_date"], q, p))
    conn.close()
    print(f"contracts simulated {n_ticks} (skipped {n_skip} with no obs), snapshots {n_epochs}")
    print(f"{'fill':10} {'exit':10} | {'H1 c/ct':>8} {'n':>6} {'t':>5} | {'H2 c/ct':>8} {'n':>6} {'days':>4} {'t':>5} {'H2 $':>8} | {'ALL c/ct':>8}")
    res = {}
    for combo in combos:
        s = summarize(rows[combo])
        res[combo] = s
        h1, h2, al = s["H1"], s["H2"], s["ALL"]
        print(f"{combo[0]:10} {combo[1]:10} | {h1['net_c']:+8.2f} {h1['contracts']:6.0f} {h1['t']:+5.2f} | "
              f"{h2['net_c']:+8.2f} {h2['contracts']:6.0f} {h2['days']:4d} {h2['t']:+5.2f} {h2['dollars']:+8.2f} | {al['net_c']:+8.2f}")
    p = res[("F-TRADE", "X-CROSS")]
    thr = res[("F-THROUGH", "X-CROSS")]["H2"]["net_c"]
    core = p["H2"]["net_c"] >= 1.0 and p["H2"]["t"] >= 2.0 and p["H1"]["net_c"] > 0
    if p["H2"]["days"] < 20:
        verdict = "INCONCLUSIVE (H2 < 20 fill-days)"
    elif core and not thr > 0:
        verdict = "INCONCLUSIVE (passes only on queue-position assumption)"
    else:
        verdict = "PASS" if core else "FAIL"
    print(f"\nPRE-REGISTERED VERDICT (F-TRADE x X-CROSS): {verdict}")
    return 0


def selftest() -> int:
    assert maker_fee(2, 50) == 0.5            # 0.875c -> 1c per order
    assert taker_fee(2, 50) == 2.0            # 3.5c  -> 4c per order
    assert taker_fee(1, 99) == 1.0            # ceil of 0.0693c
    assert walk([(40, 1), (39, 5)], 2) == (2, 79)
    c = dict(bracket_type="between", strike_low=75, strike_high=76)
    assert resolved_yes(75, c) and resolved_yes(76, c) and not resolved_yes(77, c)
    # long YES at 40 (maker), exit crossing a 45 bid for 2: +5c each minus fees
    t0 = datetime(2026, 9, 1)
    bk = [Book(t0, [(45, 10)], [(48, 10)])]
    pnl = (-40 * 2 - maker_fee(2, 40) * 2) + cross_exit(bk, 0, True, 2, 0.0)
    assert abs(pnl - (10 - 1 - 4)) < 1e-9, pnl   # maker 0.84c->1c, taker 3.47c->4c
    # short YES at 60, exit buying at ask 62 -> -2c each minus fees
    pnl = (60 * 2 - maker_fee(2, 60) * 2) + cross_exit([Book(t0, [(58, 9)], [(62, 9)])], 0, False, 2, 0.0)
    assert abs(pnl - (-4 - 1 - 4)) < 1e-9, pnl
    print("selftest OK")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "selftest"
    sys.exit({"fetch-trades": fetch_trades, "run": run, "selftest": selftest}[cmd]())
