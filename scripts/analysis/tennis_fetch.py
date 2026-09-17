"""Fetch + cache everything the tennis gate needs. Read-only, resumable. NO ORDERS.

  uv run python scripts/analysis/tennis_fetch.py

Writes to ~/tennis-gate/data/:
  atp_matches.csv     ATP main + challenger + futures results (rating graph)
  kalshi_markets.json Kalshi settled tennis market metadata
  candles/<tkr>.json  hourly OHLC + open interest, per market

Re-running skips what's already cached.
"""
from __future__ import annotations

import csv
import io
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from weather_markets.kalshi_api import KalshiClient

REPO = "https://raw.githubusercontent.com/Kadantte/tennis_atp/master"
OUT = Path.home() / "tennis-gate" / "data"
CANDLES = OUT / "candles"
SERIES = ["KXATPMATCH", "KXATPCHALLENGERMATCH"]
DONE = {"settled", "finalized", "closed", "determined"}
YEARS = range(2015, 2027)
# Glicko needs the full ecosystem graph, not just the tier we trade.
KINDS = ["atp_matches_{y}.csv", "atp_matches_qual_chall_{y}.csv", "atp_matches_futures_{y}.csv"]


def fetch(url: str) -> str:
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(r, timeout=90).read().decode("utf-8", "replace")


def ts(s):
    try:
        return datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def fetch_results():
    """ATP match results -> the Glicko rating graph."""
    dest = OUT / "atp_matches.csv"
    if dest.exists():
        print(f"results: cached ({dest.stat().st_size/1e6:.1f}MB)")
        return
    rows, cols = [], None
    for y in YEARS:
        for kind in KINDS:
            name = kind.format(y=y)
            try:
                txt = fetch(f"{REPO}/{name}")
            except Exception as e:
                print(f"  {name}: {getattr(e, 'code', e)}")
                continue
            rdr = csv.DictReader(io.StringIO(txt))
            got = list(rdr)
            if got:
                cols = cols or list(got[0].keys())
                for r in got:
                    r["_src"] = name
                rows += got
            print(f"  {name}: {len(got):,}")
    cols = (cols or []) + ["_src"]
    with dest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"results: {len(rows):,} matches -> {dest}")


def fetch_markets(c: KalshiClient):
    dest = OUT / "kalshi_markets.json"
    if dest.exists():
        ms = json.loads(dest.read_text())
        print(f"markets: cached ({len(ms):,})")
        return ms
    out = []
    for s in SERIES:
        cur, pages = None, 0
        while pages < 20:
            ep = f"/markets?limit=1000&series_ticker={s}" + (f"&cursor={cur}" if cur else "")
            d = c._request("GET", ep)
            got = d.get("markets", [])
            for m in got:
                if (m.get("status") or "").lower() in DONE and m.get("result") in ("yes", "no"):
                    out.append({
                        "ticker": m["ticker"], "series": s, "event": m.get("event_ticker"),
                        "result": m["result"], "yes_name": m.get("yes_sub_title"),
                        "no_name": m.get("no_sub_title"),
                        "occurrence": m.get("occurrence_datetime"),
                        "close": m.get("close_time"), "open": m.get("open_time"),
                    })
            nc = d.get("cursor")
            pages += 1
            if not nc or nc == cur or not got:
                break
            cur = nc
        print(f"  {s}: {sum(1 for m in out if m['series']==s):,} settled")
    dest.write_text(json.dumps(out))
    return out


def fetch_candles(c: KalshiClient, markets):
    CANDLES.mkdir(parents=True, exist_ok=True)
    todo = [m for m in markets if not (CANDLES / f"{m['ticker']}.json").exists()]
    print(f"candles: {len(markets)-len(todo):,} cached, {len(todo):,} to fetch")
    err = 0
    for i, m in enumerate(todo, 1):
        start = ts(m["occurrence"]) or ts(m["close"])
        if not start:
            continue
        s = int(start.timestamp()) - 3 * 86400      # 3 days before nominal start
        e = int(start.timestamp()) + 18 * 3600      # past it, to catch the OI inflection
        ep = (f"/series/{m['series']}/markets/{m['ticker']}/candlesticks"
              f"?start_ts={s}&end_ts={e}&period_interval=60")
        try:
            d = c._request("GET", ep)
            (CANDLES / f"{m['ticker']}.json").write_text(
                json.dumps(d.get("candlesticks") or []))
        except Exception as ex:
            err += 1
            if err < 8:
                print(f"  {m['ticker']}: {getattr(ex, 'response', None) or ex}")
            if err > 200:
                print("too many errors, stopping — rerun to resume")
                break
            time.sleep(0.5)
        if i % 250 == 0:
            print(f"  {i:,}/{len(todo):,} ({err} errors)")
    print(f"candles done ({err} errors)")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fetch_results()
    c = KalshiClient()
    markets = fetch_markets(c)
    fetch_candles(c, markets)
    return 0


if __name__ == "__main__":
    sys.exit(main())
