"""Thin-tier tennis singles: fetch settled market metadata, series fees, and hourly candles.

DATA COLLECTION ONLY — no outcome analysis happens here (the calibration test is pre-registered
separately). Confirmatory series never examined before: ITF men, ITF women, WTA Challenger.
Keeps every settled market (void/scalar too) so exclusions can be counted.

    tmux new -d -s tennis_thin 'uv run python -u scripts/analysis/tennis_thin_fetch.py'
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tennis_fetch import OUT, fetch_candles  # noqa: E402  (candles cached per ticker, resumable)
from weather_markets.kalshi_api import KalshiClient  # noqa: E402

SERIES = ["KXITFMATCH", "KXITFWMATCH", "KXWTACHALLENGERMATCH"]
MARKETS = OUT / "thin_markets.json"
SERIES_META = OUT / "thin_series.json"


def fetch_markets(c):
    if MARKETS.exists():
        return json.loads(MARKETS.read_text())
    out = []
    for s in SERIES:
        cur = None
        while True:
            d = c._request("GET", "/markets", params={"series_ticker": s, "status": "settled", "limit": 1000,
                                                      **({"cursor": cur} if cur else {})})
            got = d.get("markets", [])
            out += [{"ticker": m["ticker"], "series": s, "event": m.get("event_ticker"), "result": m.get("result"),
                     "yes_name": m.get("yes_sub_title"), "no_name": m.get("no_sub_title"),
                     "occurrence": m.get("occurrence_datetime"), "close": m.get("close_time"),
                     "open": m.get("open_time")} for m in got]
            nxt = d.get("cursor")
            if not nxt or nxt == cur or not got:
                break
            cur = nxt
        print(f"  {s}: {sum(1 for m in out if m['series'] == s):,} settled", flush=True)
    MARKETS.write_text(json.dumps(out))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    c = KalshiClient()
    meta = {}
    for s in SERIES:
        d = c._request("GET", f"/series/{s}")
        d = d.get("series", d)
        meta[s] = {k: d.get(k) for k in ("fee_type", "fee_multiplier", "category")}
    SERIES_META.write_text(json.dumps(meta, indent=2))
    print("series fees:", meta, flush=True)
    ms = fetch_markets(c)
    print(f"markets: {len(ms):,}", flush=True)
    fetch_candles(c, [m for m in ms if m.get("occurrence") or m.get("close")])


if __name__ == "__main__":
    main()
