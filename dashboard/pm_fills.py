"""Today's Polymarket fills, straight from the venue, for display only.

The trade table learns about fills when scripts/reconcile_pm_trades.py runs
(twice a day), so for hours after an order fills the table still says 0. This
reads ONE page of the venue's activity feed, only while an order from today is
unreconciled, at most every 5 minutes. It never writes anything: the ledger, and
the kill switch that reads it, stay owned by the reconciler.
"""
from __future__ import annotations

import sys
from pathlib import Path

from dashboard.ttl_cache import ttl_cache

_SCRIPTS = str(Path(__file__).resolve().parent.parent / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)


@ttl_cache(300)          # a failure is cached too, so a rate limit is not hammered
def venue_fills() -> dict | None:
    """order_id -> {shares, avg_c}, or None when the venue did not answer."""
    try:
        from reconcile_pm_trades import collect_executions
        from weather_markets.polymarket import PolymarketClient
        with PolymarketClient() as c:
            acts = c._request("GET", "/v1/portfolio/activities").get("activities", [])
        return {oid: {"shares": e["shares"], "avg_c": e["notional_c"] / e["shares"]}
                for oid, e in collect_executions(acts).items()}
    except Exception as e:
        print(f"pm venue fills: {type(e).__name__}: {str(e)[:120]}")
        return None


def true_fill(order_id, db_filled, db_avg, settlement, target_date, today,
              fills=venue_fills) -> tuple[float, float | None, bool]:
    """(filled, average cents, confirmed) for one order row.

    confirmed=False means nobody has been able to say yet whether it filled, so
    the page must not call it "not filled".
    """
    filled = float(db_filled or 0)
    avg = float(db_avg) if db_avg is not None else None
    if filled > 0 or settlement is not None or target_date < today:
        # An old row the reconciler has not reached is unknown, not unfilled.
        return filled, avg, filled > 0 or settlement is not None
    got = fills()
    if got is None:
        return 0.0, None, False
    e = got.get(order_id)
    return (float(e["shares"]), e["avg_c"], True) if e else (0.0, None, True)
