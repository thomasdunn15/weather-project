"""Trades in each market's fill window + 1-min candles through window end + 24h."""
import sys, json, datetime as dt
sys.path.insert(0, "scripts/lip")
from common import *
W0, W1 = dt.datetime(2026, 11, 23, tzinfo=U), dt.datetime(2026, 11, 30, tzinfo=U)
out = {}
for p in json.load(open("data_lip/sample.json")):
    t, s = p["market_ticker"], p["series_ticker"]
    a = max(ts(p["market"]["open_time"]), W0)
    trades, cur = [], None
    while True:
        d = get("/markets/trades", ticker=t, min_ts=int(a.timestamp()), max_ts=int(W1.timestamp()), limit=1000, **({"cursor": cur} if cur else {}))
        trades += d["trades"]; cur = d.get("cursor")
        if not cur or not d["trades"]: break
    # candles from 2 days before window start (for forward-fill seed) to W1+25h, 1-day chunks
    candles, c0 = [], max(a - dt.timedelta(days=2), ts(p["market"]["open_time"]))
    while c0 < W1 + dt.timedelta(hours=25):
        c1 = c0 + dt.timedelta(days=1)
        d = get(f"/series/{s}/markets/{t}/candlesticks", start_ts=int(c0.timestamp()), end_ts=int(c1.timestamp()), period_interval=1)
        candles += (d or {}).get("candlesticks", []); c0 = c1
    out[t] = {"window_start": a.isoformat(), "window_end": W1.isoformat(), "trades": trades, "candles": candles}
    print(t, len(trades), len(candles), flush=True)
json.dump(out, open("data_lip/history.json", "w"))
