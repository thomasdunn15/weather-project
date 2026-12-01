"""Shared helpers: paced public GETs (<=4 req/s, 429 backoff), program loading."""
import json, time, datetime as dt, re, httpx
B = "https://api.elections.kalshi.com/trade-api/v2"
U = dt.timezone.utc
NOW = dt.datetime(2026, 12, 1, tzinfo=U)
WEATHER = re.compile(r"^KX(RAIN|SNOW|PRECIP|LOW|HIGH|MODELHIGH|TEMP|HURR|TORNADO)", re.I)
_c = httpx.Client(timeout=30); _last = [0.0]

def get(path, **params):
    for i in range(8):
        dt_ = time.time() - _last[0]
        if dt_ < 0.25: time.sleep(0.25 - dt_)
        _last[0] = time.time()
        r = _c.get(B + path, params=params)
        if r.status_code == 429: time.sleep(2 ** i); continue
        if r.status_code == 404: return None
        r.raise_for_status(); return r.json()
    raise RuntimeError("429 storm " + path)

def ts(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def programs(): return json.load(open("data_lip/programs.json"))

def daily_pool(p):
    days = max((ts(p["end_date"]) - ts(p["start_date"])).total_seconds() / 86400, 1 / 24)
    return p["period_reward"] / 1e4 / days  # centi-cents -> $
