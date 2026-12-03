"""Polymarket cash, open positions and live quotes, straight from the venue.

Read-only and for display. Cost and quantity come from the venue's own position
record (cost includes its fee); the mark is what the position could be sold for
now. Backs off when the venue rate limits, and stays quiet around the daily
order so the page never competes with the trader for requests.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from dashboard.ttl_cache import fresh
from dashboard.jobs import decision_utc

_GOOD: dict = {}
_STATE = {"client": None, "wait_until": 0.0, "wait": 15.0, "bal_at": 0.0, "bal": None}


def _v(x) -> float | None:
    v = (x or {}).get("value")
    return None if v is None else float(v)


def position(slug: str, p: dict, md: dict) -> dict | None:
    """One open position: cents per share for the side held, dollars for totals."""
    net = float(p.get("netPositionDecimal") or 0)
    if abs(net) < 1e-9 or p.get("expired"):
        return None
    qty, yes = abs(net), net > 0
    bid, ask = _v(md.get("bestBid")), _v(md.get("bestAsk"))
    sell = bid if yes else (None if ask is None else 1.0 - ask)
    cost = _v(p.get("cost")) or 0.0
    return {"slug": slug, "side": "YES" if yes else "NO", "qty": qty, "cost": cost,
            "avg": 100.0 * (_v(p.get("baseCost")) or cost) / qty,
            "fees": _v(p.get("fees")) or 0.0,
            "bid": None if bid is None else 100 * bid, "ask": None if ask is None else 100 * ask,
            "mark": None if sell is None else 100 * sell,
            "value": None if sell is None else qty * sell,
            "unreal": None if sell is None else qty * sell - cost}


def _near_order(now: datetime) -> bool:
    h, m = map(int, decision_utc("live_trade_polymarket.py --live", "14:51").split(":"))
    return -60 <= (now - now.replace(hour=h, minute=m, second=0, microsecond=0)).total_seconds() <= 180


def _stale(why: str) -> dict:
    if not _GOOD:
        return {"cash": None, "positions": [], "ageS": None, "error": why}
    return {**_GOOD, "ageS": int(time.time() - _GOOD["at"]), "error": why}


@fresh(5)
def pm_account() -> dict:
    """{cash, positions, at, ageS, error}. cash is what could be withdrawn now."""
    s = _STATE
    if _near_order(datetime.now(timezone.utc)):
        return _stale("paused while the bot orders")
    if time.time() < s["wait_until"]:
        return _stale("not answering")
    try:
        if s["client"] is None:
            from weather_markets.polymarket import PolymarketClient
            s["client"] = PolymarketClient()
            s["client"]._client.timeout = 8.0
        c = s["client"]
        if s["bal"] is None or time.time() - s["bal_at"] > 20:
            s["bal"], s["bal_at"] = (c.get_balance().get("balances") or [{}])[0], time.time()
        got = []
        for slug, p in (c.get_positions().get("positions") or {}).items():
            if abs(float(p.get("netPositionDecimal") or 0)) < 1e-9 or p.get("expired"):
                continue
            got.append(position(slug, p, c.get_bbo(slug).get("marketData") or {}))
        # buyingPower is cash after what a short has set aside, so cash plus what
        # the positions would sell for is the account. currentBalance counts the
        # set-aside (up to $1 a share) as money, which it is not.
        bal = s["bal"]
        cash = float(bal["buyingPower"]) + float(bal.get("openOrders") or 0)
        _GOOD.clear()
        _GOOD.update(cash=cash, positions=[g for g in got if g], at=time.time())
        s["wait"] = 15.0
        return {**_GOOD, "ageS": 0, "error": None}
    except Exception as e:
        s["wait_until"], s["wait"], s["bal"] = time.time() + s["wait"], min(s["wait"] * 2, 120.0), s["bal"]
        print(f"pm account: {type(e).__name__}: {str(e)[:120]}")
        return _stale("not answering")
