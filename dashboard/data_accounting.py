"""Accounting tab data — tax reserve, withdrawals, and safe-to-withdraw, built
from LIVE Kalshi sources. Nothing is hardcoded except one audited, non-API
referral credit; every other dollar traces to a live endpoint.

Sources (all read-only):
  GET /portfolio/deposits      → capital in (ACH/debit)
  GET /portfolio/withdrawals   → capital out  ← the term the old reconciliation omitted
  GET /portfolio/balance       → cash + portfolio_value
  GET /portfolio/positions     → open cost basis
  live_trades                  → the weather share of realized P&L
  GET /portfolio/orders        → resting-BUY collateral (cash committed)

The federal tax RATE is NOT applied here: the payload ships the taxable base and
the UI computes reserve + safe-to-withdraw client-side from a user-adjustable
rate, so moving the slider never triggers a refetch. Florida has no state income
tax. Prediction-market federal treatment is unsettled — this is an estimate, not
advice (the UI carries the disclaimer).
"""
from __future__ import annotations

from datetime import datetime, timezone

from dashboard.ttl_cache import ttl_cache
from weather_markets.kalshi_api import KalshiClient

# One-time friend-referral promo credit Kalshi posted outside trading (verified in
# the 2026-06-21 account audit). It is NOT an ACH/debit deposit, and Kalshi exposes
# no promo/credit endpoint, so it is a documented constant — the ONLY non-live
# figure in this module.
REFERRAL_CREDIT = 14.99


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _paginate(client: KalshiClient, endpoint: str, key: str, max_pages: int = 80) -> list[dict]:
    out: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor
        r = client._request("GET", endpoint, params=params)
        rows = r.get(key, [])
        out += rows
        cursor = r.get("cursor")
        if not cursor or not rows:
            break
    return out


def fetch_transfers(client: KalshiClient) -> dict:
    """Live deposits + withdrawals (status 'applied' only), amounts in dollars,
    newest first. Reused by data_live to correct the reconciliation basis so the
    live hero stops understating P&L by the withdrawn amount."""
    def rows(endpoint: str, key: str) -> list[dict]:
        out = []
        for r in _paginate(client, endpoint, key):
            if r.get("status") != "applied":
                continue
            ts = int(r.get("finalized_ts") or r.get("created_ts") or 0)
            out.append({
                "amount": round(_f(r.get("amount_cents")) / 100.0, 2),
                "fee": round(_f(r.get("fee_cents")) / 100.0, 2),
                "type": r.get("type", ""),
                "ts": ts,
                "date": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else "",
                "id": r.get("id", ""),
            })
        out.sort(key=lambda x: x["ts"], reverse=True)
        return out

    deposits = rows("/portfolio/deposits", "deposits")
    withdrawals = rows("/portfolio/withdrawals", "withdrawals")
    return {
        "deposits": deposits,
        "withdrawals": withdrawals,
        "deposits_total": round(sum(d["amount"] for d in deposits), 2),
        "withdrawals_total": round(sum(w["amount"] for w in withdrawals), 2),
    }


@ttl_cache(300)
def _transfers() -> dict:
    client = KalshiClient()
    try:
        return fetch_transfers(client)
    finally:
        client.close()


def _open_order_margin(orders: list[dict]) -> float:
    """Cash committed to resting BUY orders = remaining_count × limit price.
    Sell orders reserve a held position, not cash, so they are excluded. Kalshi's
    `balance` includes this committed cash (the reconciliation ties out with it),
    so it must be subtracted to get truly-free withdrawable cash."""
    margin = 0.0
    for o in orders:
        if (o.get("action") or "").lower() != "buy":
            continue
        rem = _f(o.get("remaining_count_fp")) or _f(o.get("remaining_count"))
        outcome = (o.get("outcome_side") or o.get("side") or "").lower()
        px = _f(o.get("yes_price_dollars")) if outcome == "yes" else _f(o.get("no_price_dollars"))
        if not px:
            px = _f(o.get("yes_price_dollars")) or _f(o.get("no_price_dollars"))
        margin += rem * px
    return round(margin, 2)


def get_accounting_data() -> dict:
    """Build the /api/accounting payload from live Kalshi. Raises on API failure
    (the UI shows a load error, like the backtest tab)."""
    tax_year = datetime.now(timezone.utc).year
    transfers = _transfers()
    dep_total = transfers["deposits_total"]
    wd_total = transfers["withdrawals_total"]

    # the same snapshot and prices as the Live page, so the two always agree
    from dashboard.app import _live_payload
    from dashboard.data_live import _kalshi_account
    live, acct = _live_payload(), _kalshi_account()
    if live["cashBalance"] is None:
        raise RuntimeError("Kalshi is not answering")
    cash, pv = live["cashBalance"], live["portfolioValue"]
    account_value = round(cash + pv, 2)

    # Open cost basis; unrealized = what the positions sell for now minus that.
    positions = acct["positions"]
    open_cost = 0.0
    for p in positions:
        if abs(_f(p.get("position_fp"))) > 1e-9:
            open_cost += _f(p.get("market_exposure_dollars")) + _f(p.get("fees_paid_dollars"))
    open_cost = round(open_cost, 2)
    open_unreal = round(pv - open_cost, 2)

    # Corrected reconciliation identity (same one the live hero must use):
    #   account_value = (deposits + credit) − withdrawals + net_pnl
    basis_in = round(dep_total + REFERRAL_CREDIT, 2)          # capital in (non-trading)
    net_external = round(basis_in - wd_total, 2)              # in − withdrawals
    cumulative_pnl = round(account_value - net_external, 2)   # realized + unrealized
    total_realized = round(cumulative_pnl - open_unreal, 2)

    # Weather is the bot's own ledger; the rest of the account (sports and
    # anything else traded by hand) is the difference. Kalshi's settlement
    # feed keeps only a few weeks, so it can not be summed for either.
    from weather_markets.db import get_connection
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(SUM(realized_pnl_cents), 0) FROM live_trades "
                    "WHERE settlement IS NOT NULL")
        weather_realized = round(float(cur.fetchone()[0]) / 100.0, 2)

    # Every deposit and trade on this account is in the current tax year, so
    # all realized profit is this year's. Open positions and withdrawals are
    # not taxable events.
    realized_net_taxable = total_realized

    margin = _open_order_margin(acct["orders"])

    return {
        "asOf": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "taxYear": tax_year,
        # live balances
        "cash": round(cash, 2),
        "portfolioValue": pv,
        "accountValue": account_value,
        "openCostBasis": open_cost,
        "openUnrealized": open_unreal,
        "openOrderMargin": margin,
        # capital in / out (live) + one audited non-API credit
        "deposits": {"total": dep_total, "rows": transfers["deposits"]},
        "withdrawals": {"total": wd_total, "rows": transfers["withdrawals"]},
        "referralCredit": REFERRAL_CREDIT,
        "netExternalCapital": net_external,
        # corrected P&L (now includes the withdrawal term)
        "cumulativePnl": cumulative_pnl,
        "totalRealized": total_realized,
        # tax view — base only; the UI applies a user-adjustable federal rate
        "tax": {
            "year": tax_year,
            "weatherRealized": weather_realized,
            "otherRealized": round(total_realized - weather_realized, 2),
            "realizedNetTaxable": realized_net_taxable,
            "stateName": "Florida",
            "stateRate": 0.0,
            "stateTax": 0.0,
            "fedRateDefault": 0.24,
            "fedRatePresets": [
                {"label": "Ordinary 24%", "rate": 0.24},
                {"label": "Ordinary 32%", "rate": 0.32},
                {"label": "Ordinary 37%", "rate": 0.37},
                {"label": "§1256 60/40 ≈ 26.8%", "rate": 0.268},
            ],
        },
    }
