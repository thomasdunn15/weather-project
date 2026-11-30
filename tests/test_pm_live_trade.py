"""Pure-function tests for the Polymarket live probe (no network, no DB)."""
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "live_trade_polymarket",
    Path(__file__).resolve().parents[1] / "scripts" / "live_trade_polymarket.py",
)
mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = mod
_spec.loader.exec_module(mod)


def test_choose_signals_threshold_bounds_and_cap():
    qp = [
        {"ticker": "a", "bid": 20, "ask": 22, "p_model": 0.60},   # edge +0.39 -> BUY_LONG @22
        {"ticker": "b", "bid": 70, "ask": 74, "p_model": 0.10},   # edge -0.62 -> BUY_SHORT @30
        {"ticker": "c", "bid": 50, "ask": 52, "p_model": 0.60},   # edge +0.09 -> below threshold
        {"ticker": "d", "bid": 1, "ask": 3, "p_model": 0.90},     # entry 3 < ENTRY_MIN -> dropped
        {"ticker": "e", "bid": 40, "ask": 44, "p_model": 0.95},   # edge +0.53 -> BUY_LONG @44
    ]
    out = mod.choose_signals(qp)
    assert [s["ticker"] for s in out] == ["b", "e"]  # top-2 by |edge|, capped
    assert out[0]["intent"] == "ORDER_INTENT_BUY_SHORT" and out[0]["entry"] == 30
    assert out[1]["intent"] == "ORDER_INTENT_BUY_LONG" and out[1]["entry"] == 44


def test_parse_fills_handles_missing_and_averages():
    resp = {"id": "x", "executions": [
        {"quantity": 10, "price": {"value": "0.30", "currency": "USD"}},
        {"quantity": 15, "price": {"value": "0.32", "currency": "USD"}},
        {"quantity": 5},  # malformed -> ignored
    ]}
    fills, avg = mod.parse_fills(resp)
    assert fills == 25
    assert abs(avg - (10 * 30 + 15 * 32) / 25) < 1e-9
    assert mod.parse_fills({"id": "y"}) == (0.0, None)


def test_pm_taker_fee():
    assert abs(mod.pm_taker_fee_cents(50, 100) - 150.0) < 1e-9  # $1.50 per 100 @ 50c


def test_order_bound_adds_slippage_allowance_capped():
    assert mod.order_bound_cents(30) == 32
    assert mod.order_bound_cents(95) == 97   # ENTRY_MAX + 2
    assert mod.order_bound_cents(96) == 97   # never at/above par


class _FakeBBO:
    """Minimal get_bbo stand-in: {slug: (bid_dollars, ask_dollars)}, None = no quote."""
    def __init__(self, book): self.book = book
    def get_bbo(self, slug):
        if slug not in self.book:
            raise RuntimeError("429 Too Many Requests")
        bid, ask = self.book[slug]
        v = lambda x: {"value": f"{x:.4f}"} if x is not None else None
        return {"marketData": {"bestBid": v(bid), "bestAsk": v(ask)}}


def test_reprice_live_drops_signals_the_live_book_has_erased():
    # Both chose on a stale quote; by order time the market has come to our model.
    stale = [
        {"ticker": "keep", "intent": "ORDER_INTENT_BUY_LONG", "entry": 47,
         "edge": 0.142, "p_model": 0.597, "mid": 0.455},
        {"ticker": "gone", "intent": "ORDER_INTENT_BUY_SHORT", "entry": 53,
         "edge": -0.154, "p_model": 0.326, "mid": 0.480},
    ]
    client = _FakeBBO({
        "keep": (0.40, 0.44),   # mid 0.42 vs model 0.597 -> edge +0.177, still clears
        "gone": (0.30, 0.34),   # mid 0.32 vs model 0.326 -> edge +0.006, gone
    })
    out = mod.reprice_live(client, stale)
    assert [s["ticker"] for s in out] == ["keep"]
    # and it is repriced off the FRESH ask, not the stale 47c
    assert out[0]["entry"] == 44 and out[0]["intent"] == "ORDER_INTENT_BUY_LONG"


def test_reprice_live_skips_one_sided_quotes_and_fetch_failures():
    stale = [
        {"ticker": "onesided", "intent": "ORDER_INTENT_BUY_LONG", "entry": 20,
         "edge": 0.40, "p_model": 0.90, "mid": 0.50},
        {"ticker": "throws", "intent": "ORDER_INTENT_BUY_LONG", "entry": 20,
         "edge": 0.40, "p_model": 0.90, "mid": 0.50},
    ]
    out = mod.reprice_live(_FakeBBO({"onesided": (0.20, None)}), stale)
    assert out == []   # no fabricated price, and a 429 never becomes an order


class _FakeBook(_FakeBBO):
    """Adds get_obook ladders: {slug: {"bids":[(px,qty)], "offers":[(px,qty)]}}."""
    def __init__(self, book, ladders): super().__init__(book); self.ladders = ladders
    def get_orderbook(self, slug):
        if slug not in self.ladders:
            raise RuntimeError("429 Too Many Requests")
        L = self.ladders[slug]
        wrap = lambda lv: [{"px": {"value": f"{px:.4f}"}, "qty": f"{q:.4f}"} for px, q in lv]
        return {"marketData": {"bids": wrap(L.get("bids", [])),
                               "offers": wrap(L.get("offers", []))}}


# The real 2026-11-30 KMIA gte83lt84f ladder: 2c reached 0.21 contracts, the
# threshold floor reached 20.21, and the 0.37 shelf is correctly refused.
_SHORT = {"ticker": "s", "intent": "ORDER_INTENT_BUY_SHORT", "entry": 49,
          "edge": -0.184, "p_model": 0.326, "mid": 0.51}
_LADDER = {"bids": [(0.51, 0.21), (0.48, 4.0), (0.47, 8.0), (0.46, 8.0),
                    (0.37, 25.0), (0.31, 17.0)]}


def test_walk_book_sweeps_to_the_threshold_and_refuses_the_shelf_below():
    out = mod.walk_book_size(_FakeBook({}, {"s": _LADDER}), _SHORT, budget_cents=10**6)
    assert out is not None
    limit_cents, qty = out
    assert qty == 20.21                 # stops before the 0.37 shelf (+0.044 edge)
    assert limit_cents == 54            # NO-side convention: 100 - 46
    # every contract taken clears the threshold net of fee at its own level
    worst = 0.46 - _SHORT["p_model"] - mod.pm_taker_fee_cents(46, 1) / 100.0
    assert worst >= mod.EDGE_THRESHOLD


def test_walk_book_respects_contract_cap_and_daily_budget():
    deep = {"bids": [(0.50, 10_000.0)]}
    _, qty = mod.walk_book_size(_FakeBook({}, {"s": deep}), _SHORT, budget_cents=10**6)
    assert qty == float(mod.CONTRACTS_PER_SIGNAL)        # capped, not 10,000
    _, qty = mod.walk_book_size(_FakeBook({}, {"s": deep}), _SHORT, budget_cents=500)
    assert qty == 10.0                                   # 500c budget / 50c limit


def test_walk_book_long_side_lifts_offers_cheapest_first():
    sig = {"ticker": "l", "intent": "ORDER_INTENT_BUY_LONG", "entry": 41,
           "edge": 0.207, "p_model": 0.597, "mid": 0.39}
    ladder = {"offers": [(0.41, 3.0), (0.44, 7.0), (0.52, 100.0)]}
    limit_cents, qty = mod.walk_book_size(_FakeBook({}, {"l": ladder}), sig, 10**6)
    assert qty == 10.0 and limit_cents == 44    # 0.52 would leave +0.077, refused


def test_walk_book_refuses_rather_than_guesses():
    # ladder fetch 429s
    assert mod.walk_book_size(_FakeBook({}, {}), _SHORT, 10**6) is None
    # touch itself already below threshold
    flat = {"bids": [(0.40, 50.0)]}
    assert mod.walk_book_size(_FakeBook({}, {"s": flat}), _SHORT, 10**6) is None
    # budget leaves less than one contract
    assert mod.walk_book_size(_FakeBook({}, {"s": _LADDER}), _SHORT, budget_cents=10) is None
