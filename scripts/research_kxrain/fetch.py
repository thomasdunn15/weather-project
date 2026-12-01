"""KXRAIN gate data fetch: hourly candles at decision time + Open-Meteo previous-runs QPF.
Usage: uv run python scripts/research_kxrain/fetch.py {forecast|candles}"""
import httpx, json, time, sys, os
from datetime import datetime, timedelta, timezone

D = "data_kxrain"
B = "https://api.elections.kalshi.com/trade-api/v2"
STN = {  # station: (lat, lon, LST utc offset h)
 "ABQ":(35.04,-106.61,-7),"ATL":(33.63,-84.44,-5),"AUS":(30.19,-97.67,-6),"BOS":(42.36,-71.01,-5),
 "ORD":(41.98,-87.90,-6),"CLE":(41.41,-81.85,-5),"CLL":(30.59,-96.36,-6),"CMH":(39.99,-82.88,-5),
 "DFW":(32.90,-97.04,-6),"DCA":(38.85,-77.04,-5),"DEN":(39.86,-104.67,-7),"DTW":(42.23,-83.33,-5),
 "EWR":(40.69,-74.17,-5),"HOU":(29.65,-95.28,-6),"IAH":(29.98,-95.34,-6),"IND":(39.72,-86.29,-5),
 "LAX":(33.94,-118.41,-8),"LEX":(38.04,-84.61,-5),"LAS":(36.08,-115.15,-8),"MIA":(25.79,-80.32,-5),
 "MKE":(42.95,-87.90,-6),"MSP":(44.88,-93.22,-6),"MSY":(29.99,-90.26,-6),"NYC":(40.78,-73.97,-5),
 "OKC":(35.39,-97.60,-6),"PHL":(39.87,-75.24,-5),"PHX":(33.43,-112.01,-7),"PIT":(40.49,-80.23,-5),
 "PVD":(41.72,-71.43,-5),"SAN":(32.73,-117.19,-8),"SAT":(29.53,-98.47,-6),"SDF":(38.17,-85.74,-5),
 "SEA":(47.45,-122.31,-8),"SFO":(37.62,-122.37,-8),"SGF":(37.24,-93.39,-6),"STL":(38.75,-90.37,-6),
 "TPA":(27.96,-82.54,-5),"TTN":(40.28,-74.81,-5),"DJT":(26.68,-80.10,-5),
}
MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless"]
c = httpx.Client(timeout=60)

def mem_ok():  # pause while the box is short on RAM (prod traders share it)
    while int(open("/proc/meminfo").read().split("MemAvailable:")[1].split()[0]) < 800_000:
        print("low mem, pausing", flush=True); time.sleep(30)


def get(url, **p):
    mem_ok()
    for i in range(7):
        try:
            r = c.get(url, params=p)
        except httpx.HTTPError:
            time.sleep(2 ** i); continue
        time.sleep(0.25)  # <=4 req/s
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** i); continue
        if r.status_code == 404: return None
        r.raise_for_status(); return r.json()
    raise RuntimeError(url)

def forecast():
    out = {}
    for s, (la, lo, _) in STN.items():
        j = get("https://previous-runs-api.open-meteo.com/v1/forecast", latitude=la, longitude=lo,
                hourly="precipitation_previous_day2", models=",".join(MODELS),
                start_date="2026-07-14", end_date="2026-12-02", timezone="GMT")
        out[s] = j["hourly"]; print(s, flush=True)
    json.dump(out, open(f"{D}/qpf_day2.json", "w"))

def candles():
    ms = json.load(open(f"{D}/rain_markets.json"))["KXRAIN"]
    path = f"{D}/candles.json"
    done = json.load(open(path)) if os.path.exists(path) else {}
    for i, m in enumerate(ms):
        t = m["ticker"]
        if t in done or m.get("result") not in ("yes", "no"): continue
        ev = datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d").replace(tzinfo=timezone.utc)
        dec = ev - timedelta(days=1) + timedelta(hours=15)
        p = dict(start_ts=int((dec - timedelta(hours=3)).timestamp()), end_ts=int(dec.timestamp()), period_interval=60)
        url = f"{B}/historical/markets/{t}/candlesticks" if m["_src"] == "/historical/markets" \
              else f"{B}/series/KXRAIN/markets/{t}/candlesticks"
        j = get(url, **p)
        done[t] = (j or {}).get("candlesticks", [])
        if i % 200 == 0:
            json.dump(done, open(path, "w")); print(i, len(done), flush=True)
    json.dump(done, open(path, "w")); print("done", len(done))

{"forecast": forecast, "candles": candles}[sys.argv[1]]()
