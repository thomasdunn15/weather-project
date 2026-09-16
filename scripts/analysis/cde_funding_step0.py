"""s5 Step 0: which reference price does CDE's hourly funding use -- spot or index?

`collect` samples, once a minute, every hourly-funding CDE perp-style future (best
bid/ask, index_price, published funding_rate/funding_time) and the matching Coinbase
spot book. Appends one JSON line per minute. Read-only public GETs, no auth, no DB.
The pre-registered fit (spot vs index, k/w/deadzone, nulls) runs on this file later.

    tmux new -d -s cde_step0 'uv run python -u scripts/analysis/cde_funding_step0.py collect'
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

B = "https://api.coinbase.com/api/v3/brokerage/market"
OUT = Path(__file__).resolve().parents[2] / "data" / "research" / "cde_step0" / "samples.jsonl"


def top_of_book(http: httpx.Client, product_id: str) -> list:
    """[bid, ask]; None for a missing side. The list endpoints leave bid/ask empty."""
    try:
        book = http.get(f"{B}/product_book", params={"product_id": product_id, "limit": 1}).raise_for_status().json()["pricebook"]
        return [book["bids"][0]["price"] if book["bids"] else None,
                book["asks"][0]["price"] if book["asks"] else None]
    except (httpx.HTTPError, KeyError):
        return [None, None]


def snapshot(http: httpx.Client) -> dict:
    prods = http.get(f"{B}/products", params={
        "product_type": "FUTURE", "contract_expiry_type": "EXPIRING"}).raise_for_status().json()["products"]
    fut, spot = {}, {}
    for p in prods:
        fpd = p.get("future_product_details") or {}
        if fpd.get("funding_interval") != "3600s":
            continue
        pid, root = p["product_id"], fpd.get("contract_root_unit")
        # Each future is read back-to-back with its index and spot, so the premium doesn't
        # absorb the seconds a sequential sweep of every product takes. Per-product ts kept.
        try:
            d = http.get(f"{B}/products/{pid}").raise_for_status().json().get("future_product_details") or {}
        except httpx.HTTPError:
            d = {}
        fb = top_of_book(http, pid)
        if not root.startswith("CDE"):  # CDE* = index products, no spot pair
            spot[root] = top_of_book(http, f"{root}-USD")
        fut[pid] = [root, *fb, d.get("index_price"), d.get("funding_rate"), d.get("funding_time"),
                    datetime.now(timezone.utc).isoformat()]
    return {"ts": datetime.now(timezone.utc).isoformat(), "fut": fut, "spot": spot}


def collect() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=20.0, headers={"User-Agent": "weather-project/1.0"}) as http:
        while True:
            try:
                s = snapshot(http)
                with OUT.open("a") as f:
                    f.write(json.dumps(s) + "\n")
                print(f"{s['ts']} fut={len(s['fut'])} spot={sum(1 for v in s['spot'].values() if v[0])}", flush=True)
            except Exception as e:  # a lost minute shows up as a gap; the staleness cap handles it
                print(f"{datetime.now(timezone.utc).isoformat()} ERROR {e!r}", flush=True)
            time.sleep(60 - time.time() % 60)


if __name__ == "__main__":
    if sys.argv[1:] == ["collect"]:
        collect()
    else:
        sys.exit(__doc__)
