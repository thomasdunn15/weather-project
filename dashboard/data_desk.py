"""Desk — the five things the operator acts on, composed from payloads that
already exist. No new queries except today's Polymarket orders, which the
Polymarket tab's payload does not carry an order id for.

    1. today's Robinhood picks, with the book price actually payable
    2. taken positions and their mark
    3. did the Polymarket order place, and did it fill
    4. Kalshi Miami today
    5. one line of health

compose() is pure — three payload dicts and one list of rows in, one dict out —
so a renamed field upstream fails tests/test_desk_compose.py rather than a
phone screen. The route in app.py does the wiring.
"""
from __future__ import annotations

from datetime import datetime, timezone

from dashboard.jobs import decision_utc

PM_DECISION_UTC = decision_utc("live_trade_polymarket.py --live", "14:51")
K_DECISION_UTC = decision_utc("live_trade.py --city KMIA --live", "15:30")


def pm_today_orders(conn, today) -> list[dict]:
    """Today's Polymarket live orders straight from the table: the tab payload
    omits pm_order_id, and 'placed' vs 'never sent' is the whole question."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT placed_at, ticker, intent, count, limit_price_cents, pm_order_id,
                   fill_count, fill_avg_price_cents, settlement, realized_pnl_cents
            FROM pm_live_trades WHERE target_date=%s ORDER BY placed_at""", (today,))
        rows = cur.fetchall()
    from dashboard.pm_fills import true_fill
    out = []
    for r in rows:
        filled, avg, sure = true_fill(r[5], r[6], r[7], r[8], today, today)
        out.append({"placedAt": r[0].isoformat(), "ticker": r[1],
                    "side": "YES" if "LONG" in (r[2] or "") else "NO",
                    "count": float(r[3]), "limit": r[4], "orderId": r[5],
                    "filled": filled, "fillAvg": avg, "confirmed": sure,
                    "settlement": r[8], "realizedCents": r[9]})
    return out


def _before(hhmm: str, now: datetime) -> bool:
    h, m = (int(x) for x in hhmm.split(":"))
    return (now.hour, now.minute) < (h, m)


def _pm_block(pm: dict, orders: list[dict], now: datetime) -> dict:
    probe = pm.get("probe") or {}
    rails = probe.get("rails") or {}
    cum = (probe.get("cumulative_realized_cents") or 0) / 100.0
    if probe.get("halted"):
        state = "halted"
    elif orders:
        filled = sum(o["filled"] for o in orders)
        wanted = sum(o["count"] for o in orders)
        state = ("filled" if filled >= wanted - 1e-9 else "partial" if filled > 0
                 else "placed" if all(o.get("confirmed", True) for o in orders) else "confirming")
    else:
        state = "pending" if _before(PM_DECISION_UTC, now) else "none"
    return {"state": state, "orders": orders, "decisionUtc": PM_DECISION_UTC,
            "haltText": probe.get("halt_text"),
            "cumulativeUsd": round(cum, 2),
            "killUsd": rails.get("cumulative_kill_usd"),
            "edgeThreshold": rails.get("edge_threshold"),
            "contractsPerSignal": rails.get("contracts_per_signal")}


def _summary(live: dict, pmb: dict, kalshi: dict, entries: list[dict]) -> dict:
    """One line per place money sits today. Open P&L adds up to the total shown."""
    ven = {v["venue"]: v for v in live.get("venues") or []}
    marks = [e["markUsd"] for e in entries if e.get("markUsd") is not None]
    rh = {"open": round(sum(marks), 2) if marks else 0.0,
          "cost": round(sum(e.get("costUsd") or 0 for e in entries), 2), "n": len(entries)}
    k, p = ven.get("K") or {}, ven.get("PM") or {}
    return {"today": round((k.get("today") or 0) + (p.get("today") or 0) + rh["open"], 2),
            "kalshi": k.get("today"), "polymarket": p.get("today"), "robinhood": rh,
            "balances": (live.get("venueBalances") or {}).get("venues") or [],
            "balanceTotal": (live.get("venueBalances") or {}).get("total"),
            "balanceComplete": (live.get("venueBalances") or {}).get("complete")}


def _kalshi_block(live: dict) -> dict:
    mia = next((c for c in live.get("cities") or []
                if c.get("code") == "KMIA" and (c.get("venue") or "K") == "K"), None) or {}
    risk = mia.get("risk") or {}
    oo = live.get("openOrders") or {}
    return {"status": mia.get("status"), "haltNote": mia.get("haltNote"),
            "realized": mia.get("realized"), "unrealized": mia.get("unrealized"),
            "today": mia.get("today"), "ordersToday": mia.get("orders"),
            "openOrders": oo.get("count"), "openContracts": oo.get("contracts"),
            "positions": [p for p in live.get("positions") or [] if p.get("venue") == "K"],
            "balance": live.get("balance"), "decisionUtc": K_DECISION_UTC,
            "cumUsed": risk.get("cumUsed"), "cumKill": risk.get("cumKill"),
            "todayUsed": risk.get("todayUsed"), "todayKill": risk.get("todayKill")}


RH_OLD_S = 600


def _rh_feed(tr: dict, now: datetime) -> dict:
    """How long since any Robinhood price changed, for the quietest city shown.

    The page's own render time is no use: it can be new and carry old prices.
    """
    ats = [c["quoteAt"] for c in tr.get("cities") or [] if c.get("quoteAt")]
    if not ats:
        return {"name": "Robinhood", "ageS": None, "live": False, "note": "no quotes"}
    age = int(max((now - datetime.fromisoformat(a)).total_seconds() for a in ats))
    age = max(age, 0)
    old = age >= RH_OLD_S
    return {"name": "Robinhood", "ageS": age, "live": not old,
            "note": "check the Robinhood app" if old else None}


def _health(live: dict, fx: dict, pm: dict, kalshi: dict, pmb: dict) -> dict:
    """Worst thing wins."""
    items: list[dict] = []
    feed = live.get("live") or {}
    if not feed.get("connected"):
        items.append({"level": "bad", "text": "live Kalshi price feed is down; using saved prices"})
    else:
        items.append({"level": "ok", "text": "feed live"})
    if not live.get("killArmed", True):
        items.append({"level": "bad", "text": "Kalshi loss limit hit: trading stopped"})
    if kalshi.get("status") and kalshi["status"] != "active":
        items.append({"level": "warn", "text": f"Miami {kalshi['status']}"})
    if pmb["state"] == "halted":
        items.append({"level": "bad", "text": "Polymarket halted"})
    col = (fx.get("collector") or {})
    if col.get("staleMinutes") is None or col["staleMinutes"] > 30:
        items.append({"level": "warn", "text": "Robinhood trade data is old"})
    for a in live.get("alerts") or []:
        if a.get("lvl") == "ok":
            continue
        items.append({"level": "bad" if a.get("lvl") in ("critical", "err") else "warn",
                      "text": (a.get("msg") or "").split("\n")[0][:80]})
    rank = {"ok": 0, "warn": 1, "bad": 2}
    level = max((i["level"] for i in items), key=rank.get, default="ok")
    if level == "ok":
        items = [{"level": "ok", "text": "all data up to date"},
                 {"level": "ok", "text": "nothing halted"},
                 {"level": "ok", "text": "loss limits on"}]
    return {"level": level, "items": items}


def compose(live: dict, fx: dict, pm: dict, pm_orders: list[dict],
            now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    tr = fx.get("trading") or {}
    cities = [{k: c.get(k) for k in ("code", "name", "decisionUtc", "state", "preview",
                                     "rhUrl", "note", "capacity", "picks", "warning",
                                     "mu", "sigma")}
              # only what the forecast-vs-market chart draws
              | {"ladder": [{k: r.get(k) for k in ("strike", "pModel", "bid", "ask", "currentPx", "pick")}
                            for r in c.get("ladder") or []]}
              for c in tr.get("cities") or []]
    kalshi = _kalshi_block(live)
    pmb = _pm_block(pm, pm_orders, now)
    entries = tr.get("entries") or []
    return {
        "feeds": (live.get("feeds") or []) + [_rh_feed(tr, now)],
        "summary": _summary(live, pmb, kalshi, entries),
        "asOf": now.isoformat(timespec="seconds"),
        "health": _health(live, fx, pm, kalshi, pmb),
        "picks": {"available": tr.get("available", False), "date": tr.get("date"),
                  "error": tr.get("error"), "cities": cities},
        "entries": entries,
        "polymarket": pmb,
        "kalshi": kalshi,
    }
