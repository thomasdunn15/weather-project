"""Renders the redesigned Live Trading tab as a single HTML document for
Streamlit's components.html() embed.

Loads CSS + React component code from scripts/assets/live_dashboard/ and
injects a Python-built `window.DASH = {...}` payload that mirrors the
data.js mock shape — but with REAL data pulled from Postgres + Kalshi API.

Field shape (must match what live-tab.jsx reads):
  killArmed, asOf, balance,
  today      = { total, realized, unrealized, trades, open },
  cumulative = { total, realizedCum, unrealizedCum, returnPct, winRate, nSettled },
  openOrders = { count, contracts },
  hrrr       = { age, status },
  nextCron   = { label, at, inMin },
  series     = [{d, v}, ...]   # 7-day cumulative P&L points
  cities     = [{name, code, model, status, realized, unrealized, today,
                 orders, budget, contracts, [haltNote],
                 risk: {cumUsed, cumKill, todayUsed, todayKill},
                 edgeThresh, stake}],
  agg        = {cumPnl, cumKill, todayPnl, dailyKill, openContracts, contractCap},
  positions, signals, orders, openOrdersTbl, fills, crons, alerts
"""
from __future__ import annotations

import re
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

# THE SERVER RUNS ON UTC; THE DASHBOARD CLAIMS ET. Until 2026-08-28 asOf was
# datetime.now().strftime("today %H:%M ET"), which stamped a UTC clock with an
# ET label and showed the operator a time four hours ahead of their own. Trade
# rows rendered raw UTC next to it, so nothing on the page agreed with anything
# else. Render every displayed time through here.
ET = ZoneInfo("America/New_York")


def _et(dt: datetime | None = None) -> datetime:
    """Now, or an aware timestamp, in Eastern. Naive input is assumed UTC."""
    if dt is None:
        return datetime.now(ET)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ET)
from pathlib import Path


from weather_markets.db import get_connection

import sys as _sys
_SCRIPTS = str(Path(__file__).resolve().parent.parent / "scripts")
if _SCRIPTS not in _sys.path:
    _sys.path.insert(0, _SCRIPTS)



# Kalshi series prefix → display city, for the "Other Cities" rollup sublabel.
SERIES_CITY = {
    "KXHIGHCHI": "Chicago", "KXHIGHLAX": "LA", "KXHIGHTSEA": "Seattle", "KXHIGHNY": "New York",
    "KXHIGHAUS": "Austin", "KXHIGHDEN": "Denver", "KXHIGHTDAL": "Dallas",
    "KXHIGHTLV": "Las Vegas", "KXHIGHTNOLA": "New Orleans", "KXHIGHTPHX": "Phoenix",
}

# Cities deployed with capital — the dashboard's returnPct + reconciliation base.
STARTING_CAPITAL = 3050.0

import time

from dashboard.ttl_cache import fresh, ttl_cache


_KALSHI_GOOD: dict = {}     # last answer that worked
_KALSHI_PACE = {"lists_at": 0.0, "wait_until": 0.0}


@fresh(6)
def _kalshi_account() -> dict:
    """Cash, resting orders, positions and fills from Kalshi, in one place.

    Cash and positions every 6s; orders and fills every 15s, or at once when
    Kalshi pushes a fill. The bot shares this rate limit, so after a refusal this
    waits 20s. When Kalshi does not answer, the last
    good answer is returned with its age and error, so a hiccup never shows as a
    $0 balance or an empty order list.
    """
    from weather_markets.kalshi_api import KalshiClient
    now = time.time()
    if _KALSHI_GOOD and now < _KALSHI_PACE["wait_until"]:
        return {**_KALSHI_GOOD, "ageS": int(now - _KALSHI_GOOD["at"]), "error": "waiting"}
    lists = not _KALSHI_GOOD or now - _KALSHI_PACE["lists_at"] > 15
    try:
        client = KalshiClient()
        try:
            bal = client.get_balance()
            got = {
                "cash": float(bal.get("balance_dollars", bal.get("balance", 0) / 100)),
                "portfolio": float(bal.get("portfolio_value") or 0) / 100.0,
                "orders": client.get_orders(status="resting", limit=200).get("orders", []) if lists else _KALSHI_GOOD["orders"],
                "positions": client.get_positions().get("market_positions", []),
                "fills": client.get_fills(limit=200).get("fills", []) if lists else _KALSHI_GOOD["fills"],
            }
        finally:
            client.close()
        if lists:
            _KALSHI_PACE["lists_at"] = now
        _KALSHI_GOOD.clear()
        _KALSHI_GOOD.update(got, at=time.time())
        return {**got, "ageS": 0, "error": None}
    except Exception as e:
        _KALSHI_PACE["wait_until"] = now + 20
        print(f"kalshi account: {type(e).__name__}: {str(e)[:120]}")
        if not _KALSHI_GOOD:
            return {"cash": None, "portfolio": None, "orders": [], "positions": [],
                    "fills": [], "ageS": None, "error": type(e).__name__}
        return {**_KALSHI_GOOD, "ageS": int(time.time() - _KALSHI_GOOD["at"]),
                "error": type(e).__name__}


def _is_weather(ticker: str | None) -> bool:
    return (ticker or "").startswith("KXHIGH")


# ----------------------------------------------------------------------
# Data adapters: real DB/API → DASH payload shape expected by the design
# ----------------------------------------------------------------------

def get_live_data(cfg: dict) -> dict:
    """Build the DASH payload from live sources.

    cfg comes from dashboard's _live_trade_config() — provides CITY_CONFIG,
    AGG_DAILY_LOSS, AGG_CUM_KILL.
    """
    city_config = cfg.get("CITY_CONFIG", {})
    agg_daily_kill = cfg.get("AGG_DAILY_LOSS", 150.0)
    agg_cum_kill = cfg.get("AGG_CUM_KILL", 500.0)

    # Live WS marks (cent-accurate top-of-book for held tickers). Empty/degraded
    # snapshot → mark-to-market falls back to the DB prices snapshot transparently.
    try:
        from dashboard.kalshi_ws import live_snapshot
        live = live_snapshot()
    except Exception:
        live = {"connected": False, "marks": {}, "age_ms": None}
    live_marks = live.get("marks", {})

    from weather_markets.kalshi_api import parse_count
    acct = _kalshi_account()
    open_orders_count = 0
    open_orders_contracts = 0
    open_orders_rows = []
    for o in acct["orders"]:
        rem = parse_count(o, "remaining_count_fp")
        side = (o.get("side") or "").lower()
        px = o.get("yes_price_dollars") if side == "yes" else o.get("no_price_dollars")
        open_orders_count += 1
        open_orders_contracts += rem
        open_orders_rows.append({
            "venue": "K",
            "ticker": _short_ticker(o.get("ticker", "")),
            "_orderId": o.get("order_id"),
            "side": side.upper(),
            "qty": rem,
            "limit": int(round(float(px or 0) * 100)),
            "age": _fmt_age(o.get("created_time")),
        })

    # The trading day is the local one. UTC rolls over at 7pm Eastern, which
    # dropped the evening's open trades off the page.
    today = _et().date()
    with get_connection() as conn, conn.cursor() as cur:
        # Cumulative + today P&L (realized only — from live_trades)
        cur.execute("""
            SELECT
                COALESCE(SUM(realized_pnl_cents) FILTER (WHERE settlement IS NOT NULL), 0) AS cum_realized,
                COALESCE(SUM(realized_pnl_cents) FILTER (WHERE target_date = %s AND settlement IS NOT NULL), 0) AS today_realized,
                COUNT(*) FILTER (WHERE target_date = %s AND fill_status IN ('filled','partial','partial_resting')) AS today_trades,
                COUNT(*) FILTER (WHERE settlement IS NOT NULL) AS n_settled,
                COUNT(*) FILTER (WHERE settlement IS NOT NULL AND realized_pnl_cents > 0) AS n_won
            FROM live_trades
        """, (today, today))
        row = cur.fetchone()
        cum_realized_c, today_realized_c, today_trades, n_settled, n_won = row
        cum_realized = cum_realized_c / 100.0
        today_realized = today_realized_c / 100.0

        # (Cumulative-P&L chart series is built separately from Kalshi
        # settlements — see _daily_realized_series(). The old 7-day live_trades
        # window was both truncated and sourced from the capped/mis-signed fills
        # ledger, so it under-reported by ~half and reset to 0 each week.)

        # Per-city realized + today
        cur.execute("""
            SELECT lt.model_source,
                   COUNT(*) FILTER (WHERE target_date = %s) AS today_orders
            FROM live_trades lt
            GROUP BY model_source
        """, (today,))
        orders_by_source = dict(cur.fetchall())

        # Orders the bot did not place are the operator's own; say so.
        cur.execute("SELECT kalshi_order_id FROM live_trades "
                    "WHERE target_date >= %s AND kalshi_order_id IS NOT NULL", (today,))
        bot_ids = {r[0] for r in cur.fetchall()}
        for r in open_orders_rows:
            r["manual"] = r.pop("_orderId") not in bot_ids

        cur.execute("""
            SELECT split_part(ticker, '-', 1),
                   COALESCE(SUM(realized_pnl_cents) FILTER (WHERE settlement IS NOT NULL), 0)::float / 100,
                   COALESCE(SUM(realized_pnl_cents) FILTER (WHERE target_date = %s AND settlement IS NOT NULL), 0)::float / 100,
                   COUNT(*) FILTER (WHERE settlement IS NOT NULL)
            FROM live_trades GROUP BY 1""", (today,))
        by_series = {sr: (r, t, n) for sr, r, t, n in cur.fetchall()}

        # Running total of settled weather results, Kalshi and Polymarket
        # together: the same two tables every other figure on the page is from.
        cur.execute("""
            SELECT target_date, SUM(c)::float / 100 FROM (
                SELECT target_date, realized_pnl_cents c FROM live_trades WHERE settlement IS NOT NULL
                UNION ALL
                SELECT target_date, realized_pnl_cents FROM pm_live_trades
                WHERE settlement IN ('win', 'loss')) x
            WHERE c IS NOT NULL GROUP BY 1 ORDER BY 1""")
        series, run = [], 0.0
        for d_, v in cur.fetchall():
            run += v
            series.append({"t": d_.isoformat(), "v": round(run, 2)})

        # The operator's own fills today: at the venue, not in our trade table.
        manual_fills: dict = {}
        for f in acct["fills"]:
            if f.get("order_id") in bot_ids or not _is_weather(f.get("ticker")):
                continue
            at = datetime.fromisoformat(f["created_time"].replace("Z", "+00:00"))
            if _et(at).date() != _et().date():
                continue
            k = (f["order_id"], f["ticker"], f.get("side", ""))
            sd = f.get("side") or "yes"
            g = manual_fills.setdefault(k, {"n": 0.0, "c": 0.0, "at": at, "limit": 0})
            n, px_c = float(f.get("count_fp") or 0), float(f.get(f"{sd}_price_dollars") or 0) * 100
            g["n"] += n
            g["c"] += n * px_c
            g["limit"] = max(g["limit"], px_c)
            g["at"] = max(g["at"], at)

        # Today's filled orders
        cur.execute("""
            SELECT placed_at, ticker, side, count, limit_price_cents, fill_price_cents, fill_status
            FROM live_trades
            WHERE target_date = %s
            ORDER BY placed_at DESC LIMIT 50
        """, (today,))
        today_orders_rows = []
        for placed, ticker, side, cnt, limit, fill, status in cur.fetchall():
            today_orders_rows.append({
                "venue": "K",
                "time": _et(placed).strftime("%H:%M:%S"),
                "ticker": _short_ticker(ticker),
                "side": (side or "").upper(),
                "qty": cnt,
                "limit": limit,
                "fillPx": fill,
                "status": status,
            })

        for (oid, ticker, side), g in manual_fills.items():
            row = {"venue": "K", "manual": True, "time": _et(g["at"]).strftime("%H:%M:%S"),
                   "ticker": _short_ticker(ticker), "side": side.upper(),
                   "qty": round(g["n"]), "limit": round(g["limit"]),
                   "fillPx": round(g["c"] / g["n"]) if g["n"] else None, "status": "filled"}
            if g["n"]:
                today_orders_rows.append(row)

        # Recent 7-day fills — include partial_resting so today's open partials show
        cur.execute("""
            SELECT target_date, ticker, side, fill_count, fill_price_cents, realized_pnl_cents
            FROM live_trades
            WHERE target_date >= %s
              AND fill_status IN ('filled','partial','partial_resting')
              AND fill_count > 0
            ORDER BY placed_at DESC LIMIT 50
        """, (today - timedelta(days=7),))
        fills_rows = []
        for d_, ticker, side, qty, px, pnl in cur.fetchall():
            fills_rows.append({
                "venue": "K",
                "date": d_.strftime("%m-%d"),
                "ticker": _short_ticker(ticker),
                "side": (side or "").upper(),
                "qty": qty,
                "px": px,
                "pnl": (pnl / 100.0) if pnl is not None else None,
            })

        for r in today_orders_rows:
            if r.get("manual"):
                fills_rows.append({**r, "date": today.strftime("%m-%d"), "px": r["fillPx"], "pnl": None})

        # Polymarket totals for its card.
        venue_pnl = {}
        cur.execute("""
            SELECT COALESCE(SUM(realized_pnl_cents), 0) / 100.0,
                   COALESCE(SUM(realized_pnl_cents) FILTER (WHERE target_date = %s), 0) / 100.0,
                   COUNT(*) FILTER (WHERE target_date = %s),
                   COALESCE(SUM(count * limit_price_cents)
                            FILTER (WHERE target_date = %s), 0) / 100.0
            FROM pm_live_trades""", (today, today, today))
        venue_pnl["PM"] = cur.fetchone()
        cur.execute("""SELECT COUNT(*) FILTER (WHERE settlement IN ('win','loss')),
                              COUNT(*) FILTER (WHERE settlement = 'win')
                       FROM pm_live_trades""")
        pm_settled, pm_won = cur.fetchone()

        # Polymarket: same three panels, one pass over its table.
        venue_rows = _venue_trades(cur, today - timedelta(days=7))
        today_orders_rows += [r for r in venue_rows if r["targetDate"] == today]
        today_orders_rows.sort(key=lambda r: r["time"], reverse=True)
        for r in venue_rows:
            if r["fillQty"] > 0:
                fills_rows.append({**r, "qty": r["fillQty"], "px": r["fillPx"]})
        fills_rows.sort(key=lambda r: r["date"], reverse=True)

    # Open positions (filled + partial_resting trades for today, marked to
    # market). Used by both the per-city cards AND the bottom Positions panel.
    # Must be computed BEFORE cities_payload since cities use the per-city
    # rollup for the unrealized column.
    kalshi_positions = _open_positions(today, live_marks, acct)
    with get_connection() as conn, conn.cursor() as cur:
        pm_acct = _pm_acct()
        pm_positions = (_pm_live_positions(cur, pm_acct) if pm_acct["ageS"] is not None else
                        _pm_open_positions(cur, today, [r for r in venue_rows
                                                        if r["targetDate"] >= today - timedelta(days=1)]))
    positions_rows = kalshi_positions + pm_positions

    # Per-city: aggregate position-level unrealized into per-city totals.
    per_city_unreal = {}
    for p in kalshi_positions:
        per_city_unreal[p["city"]] = per_city_unreal.get(p["city"], 0) + p["unreal"]

    cities_payload = []
    halt_dir = Path(__file__).parent.parent / "halt"
    for city_code, ccfg in city_config.items():
        if not ccfg.get("is_active", True):
            continue        # retired on Kalshi — no card; P&L lives in Other Cities
        ms_tag = ccfg.get("live_model_source_tag", "")
        city_today_orders = 0
        # Sum across all sources containing this city (handles model migrations)
        city_name = ccfg.get("city_name", city_code)
        for src, tdo in orders_by_source.items():
            if city_name in src:
                city_today_orders += int(tdo)
        city_unrealized = round(per_city_unreal.get(city_code, 0.0), 2)

        from weather_markets.stations import get as get_station
        city_realized, city_today, _n = by_series.pop(get_station(city_code).kalshi_series, (0.0, 0.0, 0))
        city_today_orders += sum(1 for r in today_orders_rows if r.get("manual") and r["ticker"].startswith("…" + city_code[1:]))
        disp_realized = round(city_realized, 2)
        disp_unrealized = city_unrealized
        disp_today = round(city_today + city_unrealized, 2)

        # Halt status — three layers: explicit is_active=False in config,
        # halt file present, or aggregate halt
        halt_file = halt_dir / city_code
        agg_halt = halt_dir / "ALL"
        is_config_halted = ccfg.get("is_active", True) is False
        is_halted = is_config_halted or halt_file.exists() or agg_halt.exists()
        halt_note = None
        if is_halted:
            if agg_halt.exists():
                halt_note = f"HALTED — halt/ALL present"
            elif halt_file.exists():
                halt_note = f"HALTED — halt/{city_code} present"
            elif is_config_halted:
                halt_note = f"HALTED — cron disabled in live_trade.py CITY_CONFIG"

        sizing_label = "amount" if ccfg.get("sizing_mode") == "amount" else f"{ccfg.get('unit_contracts', '?')}u"
        stake_str = f"${ccfg['amount_dollars']:.0f}/trade" if ccfg.get("sizing_mode") == "amount" else sizing_label

        cities_payload.append({
            "venue": "K",
            "name": city_name,
            "code": city_code,
            "model": ms_tag.replace(" [LIVE]", "").replace(" (rolling 45d)", " · rolling 45d"),
            "status": "halted" if is_halted else "active",
            "realized": disp_realized,
            "unrealized": disp_unrealized,
            "today": disp_today,
            "orders": city_today_orders,
            "budget": int(ccfg.get("daily_loss_limit_dollars", 0)),
            "contracts": ccfg.get("max_open_contracts", 0),
            "haltNote": halt_note,
            "risk": {
                "cumUsed": round(max(0, -city_realized), 2),
                "cumKill": int(ccfg.get("cumulative_kill_dollars", 500)),
                "todayUsed": round(max(0, -city_today), 2),
                "todayKill": int(ccfg.get("daily_loss_limit_dollars", 150)),
            },
            "edgeThresh": f"{int(ccfg.get('edge_threshold', 0.10) * 100)}%",
            "stake": stake_str,
        })

    # What is left in by_series has no card of its own: cities no longer traded.
    # Built as a remainder so the cards always add up to the headline.
    other_cities = None
    if by_series:
        oc_unreal = round(sum(p["unreal"] for p in kalshi_positions if p["city"] not in
                              {c["code"] for c in cities_payload}), 2)
        oc_today = sum(v[1] for v in by_series.values())
        other_cities = {
            "name": "Past cities", "code": "Kalshi", "model": "no longer traded",
            "sub": ", ".join(sorted(SERIES_CITY.get(x, x.replace("KXHIGH", "")) for x in by_series)),
            "realized": round(sum(v[0] for v in by_series.values()), 2),
            "unrealized": oc_unreal, "today": round(oc_today + oc_unreal, 2),
            "n": int(sum(v[2] for v in by_series.values())),
        }

    pm_unreal = round(sum(p["unreal"] for p in pm_positions), 2)
    cities_payload += _venue_city_cards(venue_pnl, {"PM": pm_unreal})

    # Aggregate
    agg = {
        "cumPnl": round(cum_realized, 2),
        "cumKill": int(agg_cum_kill),
        "todayPnl": round(today_realized, 2),
        "dailyKill": int(agg_daily_kill),
        "openContracts": open_orders_contracts,
        "contractCap": sum(c.get("max_open_contracts", 0) for c in city_config.values()
                           if c.get("is_active", True)),
    }

    # (positions_rows already computed earlier — needed by per-city loop.)

    # Today's signals (from paper_trades — most recent decision)
    signals_rows = _today_signals(city_config, today)

    # Next cron
    from dashboard.jobs import job_health, next_trade
    next_cron = next_trade()
    crons = job_health()

    # Alerts: derive from halts + recent activity
    alerts = []
    for city in cities_payload:
        if city.get("haltNote"):
            alerts.append({"lvl": "warn", "ts": "now", "msg": f"{city['name']} {city['haltNote']}"})
    for j in crons:
        if j["status"] != "ok":
            alerts.append({"lvl": "err" if j["status"] == "error" else "warn", "ts": j["last"],
                           "msg": f"{j['name']}: " + ("last run failed" if j["status"] == "error" else "has not run on time")})
    if acct["error"]:
        alerts.append({"lvl": "warn", "ts": "now", "msg": "Kalshi is not answering"
                       + (f"; balances are {acct['ageS']}s old" if acct["ageS"] is not None else "")})
    if not alerts:
        alerts.append({"lvl": "ok", "ts": _et().strftime("%H:%M"), "msg": "All systems nominal."})

    forecast = _forecast_freshness()

    # Mark-to-market unrealized PnL across all open positions today.
    # _open_positions uses the latest bid-side snapshot for the mark.
    today_unrealized = sum(p["unreal"] for p in positions_rows)
    n_open_contracts = sum(p["qty"] for p in positions_rows)

    # One definition for every total: settled results from the two trade tables,
    # plus open positions at the price they could be sold for right now.
    balance, portfolio_value, own_marks = kalshi_value(acct, live_marks, kalshi_positions)
    total_account_value = None if balance is None else round(balance + portfolio_value, 2)
    pm_real, pm_today = float(venue_pnl["PM"][0]), float(venue_pnl["PM"][1])
    k_unreal = round(sum(p["unreal"] for p in kalshi_positions), 2)
    venues = [
        {"venue": "K", "name": "Kalshi", "realized": round(cum_realized, 2), "unrealized": k_unreal,
         "today": round(today_realized + k_unreal, 2)},
        {"venue": "PM", "name": "Polymarket", "realized": round(pm_real, 2), "unrealized": pm_unreal,
         "today": round(pm_today + pm_unreal, 2)},
    ]
    n_all = int(n_settled) + int(pm_settled)
    today_unreal_disp = round(k_unreal + pm_unreal, 2)
    today_realized_disp = round(today_realized + pm_today, 2)
    cum_realized_disp = round(cum_realized + pm_real, 2)
    today_total_disp = round(today_realized_disp + today_unreal_disp, 2)
    cum_total = round(cum_realized_disp + today_unreal_disp, 2)
    cum_win_rate = ((n_won + pm_won) / n_all) if n_all else 0.0
    try:
        import live_trade as _lt
        with get_connection() as conn:
            kill_armed = _lt.get_drawdown_cents(conn, _lt.DRAWDOWN_SINCE) / 100.0 < agg_cum_kill
    except Exception:
        kill_armed = cum_realized > -agg_cum_kill

    return {
        "id": "live",
        "label": "Live",
        "env": "LIVE",
        "killArmed": kill_armed,
        "asOf": _et().strftime("today %H:%M ET"),
        "live": {
            "connected": bool(live.get("connected")),
            "ageMs": live.get("age_ms"),
            "marks": len(live_marks),
            "source": "websocket" if live.get("connected") else "rest",
        },
        "balance": total_account_value,         # NOW total = cash + portfolio
        "cashBalance": None if balance is None else round(balance, 2),       # cash component (free / settled)
        "portfolioValue": portfolio_value,      # mark-to-market position value
        "today": {
            "total": round(today_total_disp, 2),
            "realized": round(today_realized_disp, 2),
            "unrealized": round(today_unreal_disp, 2),
            "trades": sum(1 for r in today_orders_rows if r.get("fillPx") is not None),
            "open": n_open_contracts,
        },
        "cumulative": {
            "total": round(cum_total, 2),
            "realizedCum": round(cum_realized_disp, 2),
            "unrealizedCum": round(today_unreal_disp, 2),
            "winRate": round(cum_win_rate, 3),
            "nSettled": n_all,
        },
        "openOrders": {"count": open_orders_count, "contracts": open_orders_contracts},
        "venues": venues,
        "venueBalances": _venue_balances(balance, portfolio_value, pm_acct),
        "feeds": feeds(live, acct, pm_acct),
        "kalshiAgeS": acct["ageS"], "kalshiError": acct["error"],
        "forecast": forecast,
        "nextCron": next_cron,
        "series": series,
        "cities": cities_payload,
        "otherCities": other_cities,
        "agg": agg,
        "positions": positions_rows,
        "signals": signals_rows,
        "orders": today_orders_rows,
        "openOrdersTbl": open_orders_rows,
        "fills": fills_rows,
        "crons": crons,
        "alerts": alerts,
    }


def _bracket_label(s: str) -> str:
    """Polymarket bracket suffix -> display. 'gte92lt93f' brackets are INCLUSIVE
    pairs (92 or 93), not half-open — see the PM bracket-semantics finding."""
    m = re.fullmatch(r"gte(\d+)lt(\d+)f", s)
    if m:
        return f"{m.group(1)}–{int(m.group(2))}"
    m = re.fullmatch(r"gte(\d+)f", s)
    if m:
        return f"≥{m.group(1)}"
    m = re.fullmatch(r"lt(\d+)f", s)
    if m:
        return f"<{m.group(1)}"
    return s


def _short_ticker(t: str) -> str:
    """Compress a venue ticker for table display:
        Kalshi      KXHIGHCHI-26JUN08-B89.5              -> …CHI-B89.5
        Polymarket  tc-temp-miahigh-2026-08-24-gte92lt93f -> …MIA-92–93
        ForecastEx  UHMIA_082426_90                       -> …MIA->90
    """
    if not t:
        return ""
    if t.startswith("KXHIGH"):
        parts = t.split("-", 2)
        if len(parts) >= 3:
            return f"…{parts[0][6:]}-{parts[2]}"
    m = re.fullmatch(r"tc-temp-(\w+?)high-\d{4}-\d{2}-\d{2}-(.+)", t)
    if m:
        return f"…{m.group(1)[:3].upper()}-{_bracket_label(m.group(2))}"
    m = re.fullmatch(r"UH(\w{3})_\d+_([\d.]+)", t)
    if m:
        return f"…{m.group(1)}->{m.group(2)}"
    return t


def _fmt_age(ts: str | None) -> str:
    if not ts:
        return "—"
    try:
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        secs = (datetime.now(timezone.utc) - t).total_seconds()
        m = int(secs / 60)
        if m < 60:
            return f"{m}m"
        return f"{m // 60}h {m % 60}m"
    except Exception:
        return "—"


def _venue_trades(cur, since: date) -> list[dict]:
    """Polymarket orders for target_date >= since, newest first, in the shape the
    Kalshi panels already read. Polymarket orders fill at once or die, so they
    are never "working"; a fill nobody has confirmed yet is "confirming"."""
    from dashboard.pm_fills import true_fill
    cur.execute("""
        SELECT placed_at, target_date, ticker,
               CASE WHEN intent LIKE '%%LONG' THEN 'yes' ELSE 'no' END,
               count, limit_price_cents, fill_count, fill_avg_price_cents,
               settlement, realized_pnl_cents, pm_order_id
        FROM pm_live_trades WHERE target_date >= %s""", (since,))
    out = []
    for placed, td, ticker, side, cnt, lim, fc, fpx, settle, pnl, oid in cur.fetchall():
        fc, fpx, sure = true_fill(oid, fc, fpx, settle, td, _et().date())
        cnt = float(cnt)
        out.append({
            "venue": "PM",
            "placedAt": placed,
            "targetDate": td,
            "time": _et(placed).strftime("%H:%M:%S"),
            "date": td.strftime("%m-%d"),
            "_ticker": ticker,               # raw, for joining to signals
            "ticker": _short_ticker(ticker),
            "side": (side or "").upper(),
            "qty": round(cnt, 2),
            "fillQty": round(fc, 2),
            "limit": int(lim),
            "fillPx": round(fpx) if fpx is not None and fc else None,
            "fillAvg": fpx,
            "status": (settle if settle in ("win", "loss") else
                       "filled" if fc >= cnt - 1e-9 else "partial" if fc
                       else "unfilled" if sure else "confirming"),
            "pnl": (float(pnl) / 100.0) if pnl is not None and fc else None,
        })
    out.sort(key=lambda r: r["placedAt"], reverse=True)
    return out


def _vwap_entry_yes(fills: list[dict], side: str) -> int | None:
    """Actual average ENTRY price in YES-equivalent cents, from Kalshi fills for
    one (ticker, side). Net of any partial closes (buys − sells on the held
    side). Returns None if no net opening volume. This reflects real fills, so it
    updates as you cross for better prices — unlike the bot's stored limit."""
    price_key = "yes_price_dollars" if side == "yes" else "no_price_dollars"
    # Kalshi records a NO position's OPENING fills as action="sell" (buying NO is
    # mechanically shorting YES on the YES-denominated book), and a YES position's
    # opens as action="buy". So the position-OPENING action is side-dependent:
    # buy for YES, sell for NO. Treat opens as + and closes as − so net_c is the
    # held quantity and the VWAP is a proper cost average. Before this, NO opens
    # were counted negative → net_c ≤ 0 → returned None → avg/mark showed 0¢.
    open_action = "buy" if side == "yes" else "sell"
    net_c = 0.0
    net_cost = 0.0
    for f in fills:
        if f.get("side") != side:
            continue
        cnt = float(f.get("count_fp", f.get("count", 0)) or 0)
        price = float(f.get(price_key, 0) or 0)
        sgn = 1.0 if f.get("action") == open_action else -1.0
        net_c += sgn * cnt
        net_cost += sgn * cnt * price
    if net_c <= 0:
        return None
    vwap_side = (net_cost / net_c) * 100.0          # cents on the side held
    return int(round(vwap_side if side == "yes" else 100.0 - vwap_side))


def _open_positions(today: date, live_marks: dict | None, acct: dict) -> list[dict]:
    """Open Kalshi weather positions, bot and manual, from the account snapshot.
    Entry is the true average cost before fees, quantity keeps its decimals, and
    the mark is the price it could be sold for now (live feed, else the last
    stored quote)."""
    live_marks = live_marks or {}
    if acct["error"] and acct["ageS"] is None:
        return _open_positions_from_db(today, live_marks=live_marks)
    try:
        fills_by: dict = {}
        for f in acct["fills"]:
            fills_by.setdefault(f.get("ticker"), []).append(f)
        held = []
        for p in acct["positions"]:
            q = float(p.get("position_fp", p.get("position", 0)) or 0)
            if abs(q) > 1e-9 and _is_weather(p["ticker"]):
                held.append((p["ticker"], q, float(p.get("market_exposure_dollars") or 0),
                             float(p.get("fees_paid_dollars") or 0)))
        if not held:
            return []
        tickers = [h[0] for h in held]
        meta: dict = {}
        db_marks: dict = {}
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("""SELECT ticker, station_id, bracket_type, strike_low, strike_high
                           FROM contracts WHERE ticker = ANY(%s)""", (tickers,))
            for tk, st, bt, sl, sh in cur.fetchall():
                meta[tk] = (st, bt, sl, sh)
            cur.execute("""SELECT DISTINCT ON (ticker) ticker, yes_bid, yes_ask
                           FROM prices WHERE ticker = ANY(%s)
                           ORDER BY ticker, snapshot_at DESC""", (tickers,))
            for tk, yb, ya in cur.fetchall():
                if yb is not None and ya is not None:
                    db_marks[tk] = (int(yb), int(ya))

        rows = []
        for ticker, qty_signed, cost_dollars, fees in held:
            side = "yes" if qty_signed > 0 else "no"
            qty = abs(qty_signed)
            if cost_dollars:
                per_contract = cost_dollars * 100.0 / qty      # cents on the side held
                avg_yes = per_contract if side == "yes" else 100.0 - per_contract
            else:
                avg_yes = _vwap_entry_yes(fills_by.get(ticker, []), side)
            live_used = ticker in live_marks
            if live_used:
                mark = live_marks[ticker][:2]
            else:
                mark = db_marks.get(ticker)
            unreal_cents = 0
            unreal_pct = 0
            display_mark_yes_eq = avg_yes or 0
            if avg_yes is not None and mark is not None:
                yes_bid, yes_ask = mark
                if side == "yes":
                    per_contract = yes_bid - avg_yes
                    cost_basis = avg_yes
                    display_mark_yes_eq = yes_bid
                else:
                    per_contract = avg_yes - yes_ask
                    cost_basis = 100 - avg_yes
                    display_mark_yes_eq = yes_ask
                unreal_cents = per_contract * qty - fees * 100     # settled results are after fees too
                paid = cost_basis * qty + fees * 100
                unreal_pct = unreal_cents / paid * 100 if paid else 0
            st, bt, sl, sh = meta.get(ticker, (ticker.split("-")[0], "", None, None))
            if bt == "greater_than" and sl is not None:
                bracket_lbl = f"≥{int(sl)+1}°F"
            elif bt == "less_than" and sh is not None:
                bracket_lbl = f"≤{int(sh)-1}°F"
            elif sl is not None and sh is not None:
                bracket_lbl = f"{int(sl)}–{int(sh)}°F" if int(sl) != int(sh) else f"{int(sl)}°F"
            else:
                bracket_lbl = ticker.split("-")[-1]
            rows.append({
                "venue": "K",
                "ticker": _short_ticker(ticker),
                "city": st,
                "bracket": bracket_lbl,
                "side": side.upper(),
                "qty": round(qty, 2),
                "avg": round(avg_yes, 1) if avg_yes is not None else 0,
                "mark": round(display_mark_yes_eq, 1) if mark is not None else None,
                "unreal": round(unreal_cents / 100.0, 2),
                "unrealPct": round(unreal_pct, 1),
                "live": live_used,
                "value": None if mark is None else round(qty * (mark[0] if side == "yes" else 100 - mark[1]) / 100.0, 2),
                "fees": round(fees, 2),
            })
        rows.sort(key=lambda r: r["ticker"])
        return rows
    except Exception:
        # Kalshi unreachable → fall back to the bot's DB view of open positions.
        return _open_positions_from_db(today, live_marks=live_marks)


def _open_positions_from_db(today: date, live_marks: dict | None = None) -> list[dict]:
    """Fallback: open positions = filled or partial_resting trades for today that
    haven't settled yet (bot only). Marks to market using the live WS feed when
    available, else the latest DB price snapshot.
    Aggregates multiple orders on the same (ticker, side) into one position
    (weighted-average entry price).
    Returns list of {ticker, city, bracket, side, qty, avg, mark, unreal, unrealPct, live}.

    live_marks: optional {ticker: (yes_bid_cents, yes_ask_cents, ts)} from the
    Kalshi WebSocket service. When present for a ticker it OVERRIDES the DB
    snapshot — the DB `prices` table is a 5-min cron that freezes after a market
    closes, so the WS mark is both fresher and cent-accurate.
    """
    rows = []
    live_marks = live_marks or {}
    try:
        with get_connection() as conn, conn.cursor() as cur:
            # Aggregate by (ticker, side): SUM fill_count, weighted avg fill_price
            cur.execute("""
                SELECT lt.ticker, lt.side,
                       SUM(lt.fill_count)::int AS total_qty,
                       (SUM(lt.fill_count::numeric * lt.fill_price_cents) / NULLIF(SUM(lt.fill_count), 0))::int AS avg_fill_cents,
                       c.station_id, c.bracket_type, c.strike_low, c.strike_high
                FROM live_trades lt
                JOIN contracts c ON c.ticker = lt.ticker
                WHERE lt.target_date = %s
                  AND lt.fill_status IN ('filled','partial','partial_resting')
                  AND lt.fill_count IS NOT NULL AND lt.fill_count > 0
                  AND lt.settlement IS NULL
                GROUP BY lt.ticker, lt.side, c.station_id, c.bracket_type, c.strike_low, c.strike_high
                ORDER BY lt.ticker""", (today,))
            trade_rows = cur.fetchall()

            # Latest market snapshot per ticker for mark-to-market.
            # We store BID and ASK separately because closing a position requires
            # CROSSING the spread:
            #   YES position: close by SELLING YES → hit YES bid (lower price)
            #   NO position:  close by SELLING NO  → hit NO bid = (100 − YES ask)
            # Using yes-mid overstates value on wide-spread illiquid books.
            tickers = list({r[0] for r in trade_rows})
            marks: dict = {}   # ticker -> (yes_bid, yes_ask) in cents
            if tickers:
                cur.execute("""
                    SELECT DISTINCT ON (ticker) ticker, yes_bid, yes_ask
                    FROM prices WHERE ticker = ANY(%s)
                    ORDER BY ticker, snapshot_at DESC""", (tickers,))
                for tk, yb, ya in cur.fetchall():
                    if yb is not None and ya is not None:
                        marks[tk] = (int(yb), int(ya))

        # Overlay LIVE WS marks (cent-accurate, never frozen) over the DB snapshot.
        live_used = set()
        for tk, (yb, ya, _ts) in live_marks.items():
            marks[tk] = (yb, ya)
            live_used.add(tk)

        for ticker, side, qty, fill_px_yes_eq, station_id, bt, sl, sh in trade_rows:
            qty = int(qty)
            avg_yes = int(fill_px_yes_eq) if fill_px_yes_eq is not None else None
            mark = marks.get(ticker)
            # PnL per contract (in cents, YES-eq) — conservative "close it now"
            # mark using the side-appropriate bid.
            unreal_cents = 0
            unreal_pct = 0
            display_mark_yes_eq = 0
            if avg_yes is not None and mark is not None:
                yes_bid, yes_ask = mark
                if side == "yes":
                    # Close by SELLING YES at yes_bid
                    per_contract = yes_bid - avg_yes
                    cost_basis = avg_yes
                    display_mark_yes_eq = yes_bid
                else:
                    # Close by SELLING NO. NO bid = 100 − YES ask.
                    # avg_yes is YES-eq cost (= 100 − NO entry). So NO entry cost
                    # was (100 − avg_yes). Sell NO at NO bid = (100 − YES ask).
                    # Profit per contract = (100 − yes_ask) − (100 − avg_yes)
                    #                     = avg_yes − yes_ask
                    per_contract = avg_yes - yes_ask
                    cost_basis = 100 - avg_yes
                    # Display mark in YES-eq for consistency
                    display_mark_yes_eq = yes_ask
                unreal_cents = per_contract * qty
                unreal_pct = (per_contract / cost_basis * 100) if cost_basis else 0
            else:
                # Fallback display when no live mark
                display_mark_yes_eq = avg_yes if avg_yes is not None else 0
            # Bracket label (short)
            if bt == "greater_than":
                bracket_lbl = f"≥{int(sl)+1}°F"
            elif bt == "less_than":
                bracket_lbl = f"≤{int(sh)-1}°F"
            else:
                bracket_lbl = f"{int(sl)}–{int(sh)}°F" if int(sl) != int(sh) else f"{int(sl)}°F"
            rows.append({
                "ticker": _short_ticker(ticker),
                "city": station_id,
                "bracket": bracket_lbl,
                "side": side.upper(),
                "qty": qty,
                "avg": avg_yes if avg_yes is not None else 0,
                "mark": int(display_mark_yes_eq),
                "unreal": round(unreal_cents / 100.0, 2),
                "unrealPct": round(unreal_pct, 1),
                "live": ticker in live_used,
            })
    except Exception:
        pass
    return rows


def _pm_open_positions(cur, today: date, rows: list[dict]) -> list[dict]:
    """Filled, unsettled Polymarket orders, marked at the last stored quote for
    the side held. Prices are for that side, so a NO bought at 26c shows 26c."""
    held = [r for r in rows if r["fillQty"] > 0 and r["status"] not in ("win", "loss")]
    if not held:
        return []
    cur.execute("""SELECT DISTINCT ON (ticker) ticker, yes_bid, yes_ask FROM prices
                   WHERE ticker = ANY(%s) ORDER BY ticker, snapshot_at DESC""",
                ([r["_ticker"] for r in held],))
    quotes = {t: (b, a) for t, b, a in cur.fetchall()}
    cur.execute("SELECT ticker, station_id FROM contracts WHERE ticker = ANY(%s)",
                ([r["_ticker"] for r in held],))
    station = dict(cur.fetchall())
    out = []
    for r in held:
        bid, ask = quotes.get(r["_ticker"], (None, None))
        mark = bid if r["side"] == "YES" else (None if ask is None else 100 - ask)
        avg = r["fillAvg"]
        unreal = 0.0 if mark is None else (float(mark) - avg) * r["fillQty"] / 100.0
        out.append({"venue": "PM", "ticker": r["ticker"], "city": station.get(r["_ticker"]),
                    "bracket": _bracket_label(r["_ticker"].split("-")[-1]) + "°F",
                    "side": r["side"], "qty": r["fillQty"], "avg": round(avg, 1),
                    "mark": None if mark is None else int(mark), "unreal": round(unreal, 2),
                    "unrealPct": round(100.0 * (float(mark) - avg) / avg, 1) if mark is not None and avg else 0.0,
                    "live": False})
    return out


def _pm_acct() -> dict:
    from dashboard.pm_account import pm_account
    return pm_account()


def _pm_live_positions(cur, pm: dict) -> list[dict]:
    """The venue's own open weather positions, marked at what they sell for now."""
    held = [p for p in pm["positions"] if "-temp-" in p["slug"]]
    if not held:
        return []
    cur.execute("SELECT ticker, station_id FROM contracts WHERE ticker = ANY(%s)",
                ([p["slug"] for p in held],))
    station = dict(cur.fetchall())
    return [{"venue": "PM", "ticker": _short_ticker(p["slug"]), "city": station.get(p["slug"]),
             "bracket": _bracket_label(p["slug"].split("-")[-1]) + "°F",
             "side": p["side"], "qty": round(p["qty"], 2), "avg": round(p["avg"], 1),
             "mark": None if p["mark"] is None else round(p["mark"], 1),
             "unreal": round(p["unreal"] or 0.0, 2),
             "unrealPct": round(100 * p["unreal"] / p["cost"], 1) if p["unreal"] is not None and p["cost"] else 0.0,
             "live": pm["error"] is None, "value": p["value"], "fees": round(p["fees"], 2)} for p in held]


def kalshi_value(acct: dict, live_marks: dict, weather: list[dict]) -> tuple:
    """(cash, value of open positions, ours?). Positions are valued at what they
    sell for now, the same price every profit figure uses. Kalshi's own number
    (last trade) is used only if some position has no quote."""
    if acct["cash"] is None:
        return None, None, False
    total = 0.0
    priced = {p["ticker"]: p.get("value") for p in weather}
    for p in acct["positions"]:
        q = float(p.get("position_fp", p.get("position", 0)) or 0)
        if abs(q) < 1e-9:
            continue
        tk = p["ticker"]
        if _is_weather(tk):
            v = priced.get(_short_ticker(tk))
        elif tk in live_marks:
            yb, ya = live_marks[tk][:2]
            v = abs(q) * (yb if q > 0 else 100 - ya) / 100.0
        else:
            v = None
        if v is None:
            return acct["cash"], acct["portfolio"], False
        total += v
    return acct["cash"], round(total, 2), True


def feeds(ws: dict, acct: dict, pm: dict) -> list[dict]:
    """How old each venue's numbers are, in seconds. None = never loaded."""
    k_age = acct["ageS"] if acct["error"] else 0
    return [{"name": "Kalshi", "ageS": k_age if ws.get("connected") else None if k_age is None else max(k_age, 1),
             "live": bool(ws.get("connected")) and not acct["error"],
             "note": None if ws.get("connected") else "prices up to 5 min old"},
            {"name": "Polymarket", "ageS": pm["ageS"], "live": pm["error"] is None, "note": pm["error"]}]


def _venue_balances(kalshi_cash: float | None, kalshi_portfolio: float | None, pm: dict) -> dict:
    """Money on each venue. One that does not answer shows as an error row and
    the total is marked incomplete; it never counts as $0."""
    ok = kalshi_cash is not None
    rows = [{"venue": "K", "name": "Kalshi", "cash": round(kalshi_cash, 2) if ok else None,
             "positions": round(kalshi_portfolio, 2) if ok else None,
             "total": round(kalshi_cash + kalshi_portfolio, 2) if ok else None,
             "note": None, "error": None if ok else "not answering"}]
    row = {"venue": "PM", "name": "Polymarket", "cash": None, "positions": None, "total": None,
           "note": None, "error": None if pm["cash"] is not None else "not answering"}
    if pm["cash"] is not None:
        # no bid at all means it can not be sold: count what was paid, not $0
        pos = sum(p["value"] if p["value"] is not None else p["cost"] for p in pm["positions"])
        row.update(cash=round(pm["cash"], 2), positions=round(pos, 2), total=round(pm["cash"] + pos, 2))
        if pm["error"] and pm["ageS"] > 60:
            row["note"] = f"{pm['ageS'] // 60} min old"
    rows.append(row)
    known = [r["total"] for r in rows if r["total"] is not None]
    return {"venues": rows, "total": round(sum(known), 2), "complete": len(known) == len(rows)}


def _venue_city_cards(venue_pnl: dict, venue_unreal: dict | None = None) -> list[dict]:
    """City card for Polymarket, in the same shape as the Kalshi
    cards. Every dial is read from the trader's own module, so a card can't drift
    from the rails that module actually enforces.
    """
    from dashboard.data_polymarket import _LIVE as pm, CITY_NAMES as PM_CITY

    venue_unreal = venue_unreal or {}
    real, td, n, spend = venue_pnl.get("PM", (0.0, 0.0, 0, 0.0))
    halted = pm.HALT_FILE.exists()
    cards = [{
        "venue": "PM",
        "name": PM_CITY.get(pm.STATION, pm.STATION),
        "code": pm.STATION,
        "model": pm.MODEL_SOURCE.replace("PM live probe ", ""),
        "status": "halted" if halted else "active",
        "realized": round(real, 2),
        "unrealized": (pm_unreal := round(venue_unreal.get("PM", 0.0), 2)),
        "today": round(td + pm_unreal, 2),
        "orders": int(n),
        "budget": int(pm.DAILY_SPEND_CAP_CENTS / 100),
        "contracts": int(pm.CONTRACTS_PER_SIGNAL * pm.MAX_SIGNALS_PER_DAY),
        "haltNote": f"HALTED — halt/{pm.HALT_FILE.name} present" if halted else None,
        "risk": {
            "cumUsed": round(max(0.0, -real), 2),
            "cumKill": int(abs(pm.CUMULATIVE_KILL_CENTS) / 100),
            # PM's daily rail is a SPEND cap, not a loss limit — dial it as spend
            # so the bar means what the script enforces.
            "todayUsed": round(spend, 2),
            "todayKill": int(pm.DAILY_SPEND_CAP_CENTS / 100),
            "todayLabel": "Today spend",
        },
        "edgeThresh": f"{int(pm.EDGE_THRESHOLD * 100)}%",
        "stake": f"{pm.CONTRACTS_PER_SIGNAL:g}u",
    }]

    return cards


def _today_signals(city_config: dict, today: date) -> list[dict]:
    """Today's signals on both automated venues, each joined to its own trade
    table so the panel actually shows signal -> order -> fill -> P&L.

    Signals come from paper_trades, skipping cities we no longer trade.
    """
    rows = []
    try:
        with get_connection() as conn, conn.cursor() as cur:
            # ticker -> (status, P&L) from every venue's trade table, so a signal
            # row can show what actually happened to it.
            outcome = {}
            cur.execute("""
                SELECT ticker, fill_status, fill_count, count, realized_pnl_cents
                FROM live_trades WHERE target_date = %s""", (today,))
            for tk, fs, fc, cnt, pnl in cur.fetchall():
                outcome[tk] = (fs or "pending", (pnl / 100.0) if pnl is not None else None)
            for r in _venue_trades(cur, today):
                if r["targetDate"] == today:
                    outcome[r["_ticker"]] = (r["status"], r["pnl"])

            def emit(venue, ticker, mp, mkt, edge, side, threshold, bracket=None):
                fill, pnl = outcome.get(ticker, ("—", None))
                rows.append({
                    "venue": venue,
                    "ticker": _short_ticker(ticker),
                    "bracket": bracket if bracket is not None else (
                        _bracket_label(ticker.split("-")[-1]) if "-" in ticker else ticker),
                    "modelP": float(mp), "mktP": float(mkt), "edge": float(edge),
                    "side": side,
                    "placed": "placed" if ticker in outcome else (
                        "eligible" if abs(float(edge)) >= threshold else "skipped"),
                    "fill": fill,
                    "pnl": pnl,
                })

            paper_sql = """
                SELECT ticker, edge, market_mid_prob, model_prob_yes, position
                FROM paper_trades
                WHERE target_date = %s AND model_source = %s
                ORDER BY ABS(edge) DESC LIMIT 10"""

            for city_code, ccfg in city_config.items():
                if not ccfg.get("is_active", True):
                    continue   # halted city — skip its paper signals
                cur.execute(paper_sql, (today, ccfg.get("paper_model_source", "")))
                for ticker, edge, mkt, mp, pos in cur.fetchall():
                    emit("K", ticker, mp, mkt, edge,
                         "YES" if pos == "BUY_YES" else "NO",
                         ccfg.get("edge_threshold", 0.10))

            # Polymarket: the probe's own station + threshold, imported rather
            # than restated so the panel can't drift from what it enforces.
            from dashboard.data_polymarket import _LIVE as pm_live, _PAPER as pm_paper
            cur.execute(paper_sql, (today, pm_paper.STATIONS.get(pm_live.STATION, "")))
            for ticker, edge, mkt, mp, pos in cur.fetchall():
                emit("PM", ticker, mp, mkt, edge,
                     "YES" if pos == "BUY_YES" else "NO", pm_live.EDGE_THRESHOLD)

            rows.sort(key=lambda r: -abs(r["edge"]))
    except Exception:
        pass
    return rows


def forecast_state(latest: dict, now: datetime) -> dict:
    """Are today's 00Z GEFS and ECMWF runs in for Miami? Both are needed by the
    14:45 UTC model run; before 14:00 yesterday's are still normal."""
    need = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour < 14:
        need -= timedelta(days=1)
    late = [m for m in ("gefs", "ifs") if latest.get(m) is None or latest[m] < need]
    label = {"gefs": "GEFS", "ifs": "ECMWF"}
    if late:
        return {"status": "warn", "text": "late", "detail": "missing " + " and ".join(label[m] for m in late)}
    oldest = min(latest[m] for m in ("gefs", "ifs"))
    return {"status": "ok", "text": "up to date", "detail": f"run {oldest.strftime('%m-%d %Hz')}"}


@ttl_cache(60)
def _forecast_freshness() -> dict:
    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("""SELECT model, MAX(init_time) FROM forecasts
                           WHERE model IN ('gefs', 'ifs') AND station_id = 'KMIA'
                             AND init_time > now() - interval '4 days' GROUP BY 1""")
            return forecast_state(dict(cur.fetchall()), datetime.now(timezone.utc))
    except Exception:
        return {"status": "warn", "text": "unknown", "detail": "could not check"}


def _live_trade_config() -> dict:
    """CITY_CONFIG + aggregate risk limits from live_trade.py, kept in sync with
    the cron. scripts/ is on sys.path via the import-time bootstrap above."""
    import live_trade as _lt
    return {
        "CITY_CONFIG": _lt.CITY_CONFIG,
        "AGG_DAILY_LOSS": _lt.AGGREGATE_DAILY_LOSS_LIMIT_DOLLARS,
        "AGG_CUM_KILL": _lt.AGGREGATE_CUMULATIVE_KILL_DOLLARS,
    }
