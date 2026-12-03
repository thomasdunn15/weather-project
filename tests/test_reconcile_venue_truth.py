"""reconcile_live_trades books from Kalshi's order + market records.
Fixtures are real orders; expected P&L is what /portfolio/settlements paid."""
import importlib.util
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location(
    "reconcile_live_trades", Path(__file__).parents[1] / "scripts" / "reconcile_live_trades.py")
rlt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rlt)

ORDERS = {
    # row 187: resting YES buy, canceled after 22.39 filled, YES won -> settled $11.48
    "o187": {"outcome_side": "yes", "fill_count_fp": "22.39", "initial_count_fp": "500.00",
             "maker_fill_cost_dollars": "0", "taker_fill_cost_dollars": "10.523300",
             "maker_fees_dollars": "0", "taker_fees_dollars": "0.390500"},
    # row 100: stored fill_count 300, but the order kept resting and filled 500; NO lost -> -$205
    "o100": {"outcome_side": "no", "fill_count_fp": "500.00", "initial_count_fp": "500.00",
             "maker_fill_cost_dollars": "205.000000", "taker_fill_cost_dollars": "0",
             "maker_fees_dollars": "0", "taker_fees_dollars": "0"},
    # row 169: NO price stored in the NO leg (old code booked +$399.90); NO won -> $99.90
    "o169": {"outcome_side": "no", "fill_count_fp": "500.00", "initial_count_fp": "500.00",
             "maker_fill_cost_dollars": "392.800000", "taker_fill_cost_dollars": "7.200000",
             "maker_fees_dollars": "0", "taker_fees_dollars": "0.100800"},
}
RESULTS = {"T187": "yes", "T100": "yes", "T169": "no", "OPEN": ""}


class FakeClient:
    def _request(self, method, path):
        oid = path.rsplit("/", 1)[-1]
        if oid not in ORDERS:
            raise httpx.HTTPStatusError("404", request=httpx.Request("GET", "http://x"),
                                        response=httpx.Response(404))
        return {"order": ORDERS[oid]}

    def get_market(self, ticker):
        return {"market": {"result": RESULTS[ticker]}}


def book(ticker, oid):
    return rlt.reconcile_one(None, FakeClient(), (1, ticker, oid), dry_run=True)


def test_books_venue_fill_cost_and_fees_to_the_cent():
    b = book("T187", "o187")
    assert (b["pnl_cents"], b["fill_count"], b["fill_status"], b["fee_cents"]) == (1148, 22, "partial", 39)
    b = book("T100", "o100")
    assert (b["pnl_cents"], b["fill_count"], b["fill_status"], b["won"]) == (-20500, 500, "filled", False)
    assert book("T169", "o169")["pnl_cents"] == 9990


def test_waits_for_finalized_market_and_skips_orders_kalshi_dropped():
    assert book("OPEN", "o187")["status"] == "not_finalized"
    assert book("T187", "gone")["status"] == "venue_unavailable"


def _pm():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import reconcile_pm_trades
    return reconcile_pm_trades


def _pm_trade(slug, **kw):
    return {"type": "ACTIVITY_TYPE_TRADE", "trade": {"marketSlug": slug, **kw}}


def _pm_res(slug, payout, cost):
    return {"type": "ACTIVITY_TYPE_POSITION_RESOLUTION", "positionResolution": {
        "marketSlug": slug, "afterPosition": {},
        "beforePosition": {"cashValue": {"value": payout}, "cost": {"value": cost}}}}


def test_pm_account_total_counts_early_closes_rebates_and_other_bets():
    pm = _pm()
    rebate = {"commissionNotionalCollected": {"value": "-0.45"}}
    acts = [
        _pm_trade("aug23", isAggressor=True, realizedPnl={"value": "-10.15"},
                  passiveExecution=rebate),                      # counterparty's rebate: ignore
        _pm_trade("aug23", isAggressor=False, passiveExecution=rebate),  # ours: count
        _pm_res("aug23", "150", "90"),
        _pm_res("parlay", "0", "100"),                           # not the bot's
        _pm_trade("still-open", isAggressor=True, realizedPnl={"value": "2"}),
    ]
    res = pm.collect_resolutions(acts)
    assert round(res["aug23"]["realized_c"]) == 5030
    assert round(pm.account_realized_cents(acts, res)) == 5030 - 10000 + 200


def test_pm_cash_side_uses_buying_power_plus_open_cost():
    pm = _pm()
    bal = [{"buyingPower": 1408.667, "currentBalance": 1417.677, "openOrders": 0}]
    pos = {"a": {"cost": {"value": "2.4630"}}, "b": {"cost": {"value": "2.0920"}}}
    assert round(pm.cash_realized_cents(bal, pos, 102000), 1) == 39322.2
    assert pm.cash_realized_cents([{**bal[0], "openOrders": 5}], pos, 102000) is None
