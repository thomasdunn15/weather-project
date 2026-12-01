"""Fill-conditional adverse selection for two-sided market-making.

The gross maker margin (half-spread minus maker fee) says KXLOWT* pays ~2.4c per
fill. That number is UNCONDITIONAL — it averages every 5-minute snapshot. A
resting quote is not hit at a random moment; it is hit precisely when someone
wants to trade against it. So the honest test is: over the trades that actually
happened, what did the market do to the MAKER afterwards?

For every public Kalshi trade we assume we were the resting maker. The maker is
definitionally the side opposite the taker, which sidesteps the ambiguous
`taker_book_side` field (it only ever reports no/ask and yes/bid):

    taker_side == "no"   -> taker bought NO   -> maker is LONG YES  at yes_price
    taker_side == "yes"  -> taker bought YES  -> maker is SHORT YES at yes_price

We then measure two things per fill:
    mark    how far the mid moved against the maker at +5/+15/+30 min
    settle  what the maker's position was actually worth at resolution

and compare the result to the half-spread the maker collected. If adverse
selection exceeds the spread, market-making the series loses money no matter how
wide the quotes look.

    uv run python scripts/analysis/mm_adverse_selection.py KXLOWTMIA --days 7
    uv run python scripts/analysis/mm_adverse_selection.py KXLOWTMIA KXHIGHMIA --days 14
    uv run python scripts/analysis/mm_adverse_selection.py --selftest
"""
from __future__ import annotations

import argparse
import bisect
import statistics
import sys
from datetime import datetime, timedelta, timezone

import httpx

from weather_markets.db import get_connection

BASE = "https://api.elections.kalshi.com/trade-api/v2"
MAKER_RATE = 0.0175  # parity with expansion/catalog.py and the live fee model
HORIZONS_MIN = (5, 15, 30)
SNAP_TOLERANCE_MIN = 6  # prices are 5-min snapshots; accept the nearest within this


def maker_is_long_yes(taker_side: str) -> bool:
    """The maker takes the opposite side of the taker."""
    return taker_side == "no"


def maker_pnl_cents(long_yes: bool, entry_yes_c: float, exit_yes_c: float) -> float:
    """Mark-to-market P&L per contract, in cents, for the maker's position."""
    return (exit_yes_c - entry_yes_c) if long_yes else (entry_yes_c - exit_yes_c)


def maker_fee_cents(yes_c: float) -> float:
    p = yes_c / 100.0
    return MAKER_RATE * p * (1 - p) * 100


def _selftest() -> int:
    # taker buys NO -> maker long YES; market then rallies -> maker gains
    assert maker_is_long_yes("no") is True
    assert maker_is_long_yes("yes") is False
    assert maker_pnl_cents(True, 40, 55) == 15
    assert maker_pnl_cents(True, 40, 25) == -15
    # maker short YES gains when YES falls
    assert maker_pnl_cents(False, 40, 25) == 15
    assert maker_pnl_cents(False, 40, 55) == -15
    # fee is symmetric and peaks at 50c
    assert maker_fee_cents(50) > maker_fee_cents(5)
    assert abs(maker_fee_cents(50) - 0.4375) < 1e-9
    print("selftest OK")
    return 0


def tickers_for(conn, series: str, days: int) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT ticker FROM contracts
            WHERE platform='kalshi' AND ticker LIKE %s
              AND target_date BETWEEN current_date - %s AND current_date
            ORDER BY ticker
            """,
            (f"{series}-%", days),
        )
        return [r[0] for r in cur.fetchall()]


def mid_series(conn, ticker: str) -> tuple[list[datetime], list[float]]:
    """Snapshot times and YES mid (cents), ascending."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT snapshot_at, (yes_bid + yes_ask)/2.0, (yes_ask - yes_bid)
            FROM prices
            WHERE ticker = %s AND yes_bid IS NOT NULL AND yes_ask IS NOT NULL
              AND yes_bid > 0 AND yes_ask < 100
            ORDER BY snapshot_at
            """,
            (ticker,),
        )
        rows = cur.fetchall()
    return [r[0] for r in rows], [float(r[1]) for r in rows], [float(r[2]) for r in rows]


def lookup(times: list[datetime], vals: list[float], when: datetime) -> float | None:
    if not times:
        return None
    i = bisect.bisect_left(times, when)
    best, bestd = None, None
    for j in (i - 1, i):
        if 0 <= j < len(times):
            d = abs((times[j] - when).total_seconds())
            if bestd is None or d < bestd:
                best, bestd = vals[j], d
    if bestd is None or bestd > SNAP_TOLERANCE_MIN * 60:
        return None
    return best


def fetch_trades(client: httpx.Client, ticker: str) -> list[dict]:
    out, cursor = [], None
    for _ in range(10):
        params = {"ticker": ticker, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        r = client.get(f"{BASE}/markets/trades", params=params, timeout=30)
        if r.status_code != 200:
            break
        j = r.json()
        out.extend(j.get("trades") or [])
        cursor = j.get("cursor")
        if not cursor:
            break
    return out


def settlement_yes(client: httpx.Client, ticker: str) -> bool | None:
    r = client.get(f"{BASE}/markets/{ticker}", timeout=30)
    if r.status_code != 200:
        return None
    res = (r.json().get("market") or {}).get("result")
    return True if res == "yes" else (False if res == "no" else None)


def analyse(conn, client: httpx.Client, series: str, days: int) -> None:
    tks = tickers_for(conn, series, days)
    marks: dict[int, list[float]] = {h: [] for h in HORIZONS_MIN}
    settles: list[float] = []
    half_spreads: list[float] = []
    fees: list[float] = []
    weights: list[float] = []
    n_trades = 0

    for tk in tks:
        trades = fetch_trades(client, tk)
        if not trades:
            continue
        times, mids, spreads = mid_series(conn, tk)
        if not times:
            continue
        settled = settlement_yes(client, tk)

        for t in trades:
            try:
                yes_c = float(t["yes_price_dollars"]) * 100
                qty = float(t.get("count_fp") or 0)
                when = datetime.fromisoformat(t["created_time"].replace("Z", "+00:00"))
            except (KeyError, TypeError, ValueError):
                continue
            if qty <= 0:
                continue
            long_yes = maker_is_long_yes(t.get("taker_side", ""))
            n_trades += 1

            spr = lookup(times, spreads, when)
            if spr is not None:
                half_spreads.append(spr / 2.0)
            fees.append(maker_fee_cents(yes_c))
            weights.append(qty)

            for h in HORIZONS_MIN:
                m = lookup(times, mids, when + timedelta(minutes=h))
                if m is not None:
                    marks[h].append(maker_pnl_cents(long_yes, yes_c, m))
            if settled is not None:
                settles.append(maker_pnl_cents(long_yes, yes_c, 100.0 if settled else 0.0))

    if not n_trades:
        print(f"\n=== {series}: no trades found in the last {days}d ===")
        return

    def stat(xs: list[float]) -> str:
        if not xs:
            return "  n/a"
        return f"mean {statistics.mean(xs):+6.2f}c  median {statistics.median(xs):+6.2f}c  n={len(xs)}"

    hs = statistics.mean(half_spreads) if half_spreads else float("nan")
    fe = statistics.mean(fees) if fees else float("nan")
    print(f"\n=== {series} — {len(tks)} markets, {n_trades} trades, {int(sum(weights)):,} contracts ===")
    print(f"  half-spread collected : {hs:5.2f}c")
    print(f"  maker fee paid        : {fe:5.2f}c")
    print(f"  GROSS margin          : {hs - fe:+5.2f}c per contract")
    for h in HORIZONS_MIN:
        print(f"  maker mark P&L +{h:>2}m   : {stat(marks[h])}")
    print(f"  maker P&L at settle   : {stat(settles)}")

    # NOTE: mark P&L already CONTAINS the spread capture — the maker fills at the
    # edge of the book and marks against the mid — so it is (half-spread + adverse
    # drift). Subtracting the half-spread again would double-count it. Net is
    # simply mark minus fee.
    m15 = statistics.mean(marks[15]) if marks[15] else None
    if m15 is not None:
        print(f"\n  adverse drift @15m    : {m15 - hs:+5.2f}c   (mark minus the spread collected; negative = flow was informed)")
        net_flat = m15 - fe
        print(f"  NET flatten @15m      : {net_flat:+5.2f}c per contract  ->  {'VIABLE' if net_flat > 0 else 'LOSS-MAKING'}")
    if settles:
        net_hold = statistics.mean(settles) - fe
        print(f"  NET hold to settle    : {net_hold:+5.2f}c per contract  ->  {'VIABLE' if net_hold > 0 else 'LOSS-MAKING'}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("series", nargs="*", help="series prefixes, e.g. KXLOWTMIA KXHIGHMIA")
    ap.add_argument("--days", type=int, default=7, help="lookback window in days")
    ap.add_argument("--selftest", action="store_true", help="run the sign-convention checks and exit")
    args = ap.parse_args()

    if args.selftest:
        return _selftest()
    if not args.series:
        ap.error("give at least one series, or --selftest")

    conn = get_connection()
    try:
        with httpx.Client(headers={"Accept": "application/json"}) as client:
            for s in args.series:
                analyse(conn, client, s, args.days)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
