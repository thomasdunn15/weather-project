"""Pre-registered sample (seed 20261201) + 12 order-book snapshots, 5 min apart."""
import sys, json, random, time, datetime as dt
sys.path.insert(0, "scripts/lip")
from common import *
P = [p for p in programs() if p["incentive_type"] == "liquidity" and ts(p["start_date"]) <= NOW + dt.timedelta(hours=12) < ts(p["end_date"])]
rng = random.Random(20261201)
cut = dt.datetime(2026, 11, 27, tzinfo=U)
def ok(p):
    m = get("/markets/" + p["market_ticker"])
    m = m and m["market"]
    if not m or m["status"] != "active" or ts(m["open_time"]) > cut: return None
    p = dict(p); p["market"] = m; return p
wx = [p for p in P if WEATHER.match(p["series_ticker"] or "") and p["series_ticker"] != "KXMODELHIGH"]
rng.shuffle(wx); wx.sort(key=lambda p: p["series_ticker"] != "KXSNOWDAYS")  # snowdays first if eligible
S = []
for p in wx:
    if len(S) == 15: break
    q = ok(p)
    if q: q["stratum"] = "S"; S.append(q)
nw = [p for p in P if p not in wx and p["series_ticker"] != "KXMODELHIGH" or p["series_ticker"] == "KXMODELHIGH"]
nw = [p for p in nw if not (WEATHER.match(p["series_ticker"] or "") and p["series_ticker"] != "KXMODELHIGH")]
rng.shuffle(nw); N, seen = [], set()
for p in nw:
    if len(N) == 15: break
    if p["series_ticker"] in seen: continue
    q = ok(p)
    if q: q["stratum"] = "N"; N.append(q); seen.add(p["series_ticker"])
sample = S + N
for p in sample: p["series"] = get("/series/" + p["series_ticker"])["series"]
json.dump(sample, open("data_lip/sample.json", "w"))
print("S", len(S), "N", len(N), flush=True)
snaps = []
for r in range(12):
    t0 = time.time()
    for p in sample:
        ob = get(f"/markets/{p['market_ticker']}/orderbook")
        snaps.append({"t": dt.datetime.now(U).isoformat(), "ticker": p["market_ticker"], "ob": ob and ob.get("orderbook_fp")})
    json.dump(snaps, open("data_lip/snaps.json", "w"))
    print("round", r, flush=True)
    if r < 11: time.sleep(max(0, 300 - (time.time() - t0)))
