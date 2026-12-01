"""Pull all Kalshi incentive programs (public, read-only) -> data_lip/programs.json."""
import json, time, httpx
B = "https://api.elections.kalshi.com/trade-api/v2"
out, cur = [], None
with httpx.Client(timeout=30) as c:
    while True:
        p = {"limit": 1000, **({"cursor": cur} if cur else {})}
        r = c.get(f"{B}/incentive_programs", params=p)
        if r.status_code == 429: time.sleep(2); continue
        r.raise_for_status(); d = r.json()
        out += d["incentive_programs"]; cur = d.get("next_cursor")
        time.sleep(0.25)
        if not cur or not d["incentive_programs"]: break
json.dump(out, open("data_lip/programs.json", "w"))
print(len(out))
