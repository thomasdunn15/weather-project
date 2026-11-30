"""Event-level, net-of-fee backtest of the favourite-longshot (FLB) fade on liquid
Kalshi ladders: daily commodities, monthly crypto one-touch, daily index ranges.

Public API only (no auth, no DB). Two stages so reviewers can re-run cuts offline:

  uv run python scripts/analysis/flb_liquid_backtest.py pull --group commodities   # cache -> data/research/flb_liquid/<SERIES>.jsonl
  uv run python scripts/analysis/flb_liquid_backtest.py run  --group commodities --entry-frac 0.7
  uv run python scripts/analysis/flb_liquid_backtest.py index-fair --sigma-mult 0.8   # KXINX/KXNASDAQ100 vs VIX-lognormal fair
  uv run python scripts/analysis/flb_liquid_backtest.py selftest

Entry quote = LAST candle whose end_period_ts <= open + entry_frac*life with a two-sided
book (no look-ahead; Kalshi candles carry the resting book forward through idle periods).
  FADE     (mid <  fade_max): buy NO.  taker pays 100-yes_bid, maker rests at 100-yes_ask
  FAVORITE (mid >= fav_min):  buy YES. taker pays yes_ask,     maker rests at yes_bid
Fee = rate * p * (1-p) per contract, continuous (Kalshi rounds per ORDER, negligible at size).
Series here are fee_type='quadratic' (taker 7%, maker 0); --maker-rate 0.0175 stresses it.
One event (a settlement day / a coin-month) = one correlated observation; the t-stats are on
per-event sums, and 'by date' pools all series that settle on the same calendar day.
"""
from __future__ import annotations

import argparse, collections, datetime as dt, json, math, os, statistics as st, sys, time, urllib.error, urllib.request

B = "https://api.elections.kalshi.com/trade-api/v2"
CACHE = "data/research/flb_liquid"
GROUPS = {
    "commodities": ["KXSILVERD", "KXCOPPERD", "KXGOLDD", "KXNATGASD", "KXBRENTD", "KXWTI"],
    "onetouch": ["KXBTCMAXMON", "KXBTCMINMON", "KXETHMAXMON", "KXETHMINMON", "KXSOLMAXMON", "KXSOLMINMON",
                 "KXXRPMAXMON", "KXXRPMINMON", "KXDOGEMAXMON", "KXDOGEMINMON", "KXHYPEMAXMON", "KXHYPEMINMON",
                 "KXBNBMAXMON", "KXBNBMINMON", "KXZECMAXMON", "KXZECMINMON"],
    "index": ["KXINX", "KXNASDAQ100"],
}
_MON = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def get(url: str, tries: int = 6) -> dict:
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "flb-research/1"}), timeout=30)
            return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(3 * (i + 1)); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"gave up: {url}")


def ts(s: str) -> int:
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def event_date(event_ticker: str) -> dt.date | None:
    """'KXBTCMAXMON-BTC-26AUG31' -> 2026-08-31; 'KXSILVERD-26SEP1617' -> 2026-09-16."""
    seg = event_ticker.split("-")[-1]
    try:
        return dt.date(2000 + int(seg[0:2]), _MON[seg[2:5]], int(seg[5:7]))
    except (KeyError, ValueError):
        return None


def interval_for(dur_s: int) -> int:
    if dur_s <= 6 * 3600: return 1
    if dur_s <= 45 * 86400: return 60
    return 1440


def settled_markets(series: str, sleep: float, historical: bool = False) -> list[dict]:
    """Settled markets from /markets (trailing ~9 weeks) or /historical/markets (older, purged from /markets)."""
    out, cur = [], None
    base = f"{B}/historical/markets?series_ticker={series}&limit=200" if historical else f"{B}/markets?series_ticker={series}&status=settled&limit=200"
    while True:
        d = get(base + (f"&cursor={cur}" if cur else ""))
        out += d.get("markets", []); cur = d.get("cursor", "")
        if not cur: break
        time.sleep(sleep)
    return [m for m in out if m.get("result") in ("yes", "no")]


def pull(group: str, sleep: float, only: list[str] | None = None, historical: bool = False, since: str | None = None) -> None:
    since_ts = int(dt.datetime.fromisoformat(since).replace(tzinfo=dt.timezone.utc).timestamp()) if since else 0
    os.makedirs(CACHE, exist_ok=True)
    today = dt.datetime.now(dt.timezone.utc).date()
    for series in (only or GROUPS[group]):
        path = f"{CACHE}/{series}.jsonl"
        have = set()
        if os.path.exists(path):
            with open(path) as f:
                have = {json.loads(l)["ticker"] for l in f if l.strip()}
        ms = settled_markets(series, sleep, historical)
        if group == "onetouch":  # only fully-elapsed months: settled NOs exist only after expiry
            ms = [m for m in ms if (event_date(m["event_ticker"]) or today) < today]
        todo = [m for m in ms if m["ticker"] not in have and ts(m["close_time"]) >= since_ts]
        print(f"[pull]{' hist' if historical else ''} {series}: settled={len(ms)} cached={len(have)} todo={len(todo)}", flush=True)
        with open(path, "a") as f:
            for i, m in enumerate(todo, 1):
                o, c = ts(m["open_time"]), ts(m["close_time"])
                if c <= o: continue
                cpath = f"{B}/historical/markets/{m['ticker']}/candlesticks" if historical else f"{B}/series/{series}/markets/{m['ticker']}/candlesticks"
                cs = get(f"{cpath}?start_ts={o}&end_ts={c}&period_interval={interval_for(c - o)}").get("candlesticks", [])
                def cents(x, k):  # live candles use *_dollars keys, historical candles plain keys
                    d = x.get(k) or {}
                    v = d.get("close_dollars", d.get("close"))
                    return None if v in (None, "") else round(float(v) * 100)
                def mean_px(x):
                    d = x.get("price") or {}
                    return d.get("mean_dollars", d.get("mean"))
                rec = {
                    "ticker": m["ticker"], "event_ticker": m["event_ticker"], "series": series,
                    "open_ts": o, "close_ts": c, "exp_ts": ts(m["expiration_time"]) if m.get("expiration_time") else None,
                    "result": m["result"], "volume": float(m.get("volume_fp") or 0), "strike_type": m.get("strike_type"),
                    "floor": m.get("floor_strike"), "cap": m.get("cap_strike"), "fee_type": m.get("fee_type"),
                    "candles": [[x["end_period_ts"], cents(x, "yes_bid"), cents(x, "yes_ask"),
                                 mean_px(x), float(x.get("volume_fp") or x.get("volume") or 0),
                                 float(x.get("open_interest_fp") or x.get("open_interest") or 0)] for x in cs],
                }
                f.write(json.dumps(rec) + "\n"); f.flush()
                if i % 100 == 0: print(f"[pull] {series}: {i}/{len(todo)}", flush=True)
                time.sleep(sleep)
    print("[pull] done", flush=True)


def load(group: str) -> list[dict]:
    recs = []
    for series in GROUPS[group]:
        path = f"{CACHE}/{series}.jsonl"
        if os.path.exists(path):
            with open(path) as f:
                recs += [json.loads(l) for l in f if l.strip()]
    seen, out = set(), []                      # dedupe: parallel pulls may append a ticker twice
    for r in recs:
        if r["ticker"] not in seen:
            seen.add(r["ticker"]); out.append(r)
    return out


def entry_quote(rec: dict, frac: float, days: float | None = None) -> tuple[int, int, int] | None:
    """(yes_bid, yes_ask, candle_ts) from the last two-sided candle at/before open+frac*life,
    or at/before open+days*86400 when `days` is given (fixed calendar entry; markets already
    closed by then are skipped — at that instant they were not fadeable)."""
    target = rec["open_ts"] + (days * 86400 if days is not None else frac * (rec["close_ts"] - rec["open_ts"]))
    if days is not None and target >= rec["close_ts"]:
        return None
    best = None
    for t, bid, ask, *_ in rec["candles"]:
        if t > target: break
        if bid is not None and ask is not None and 0 < ask <= 100 and 0 <= bid < ask:
            best = (bid, ask, t)
    return best


def fee(p_cents: float, rate: float) -> float:
    p = p_cents / 100.0
    return rate * p * (1 - p) * 100.0


def trade(rec: dict, q: tuple, fade_max: int, fav_min: int, taker_rate: float, maker_rate: float) -> dict | None:
    bid, ask, _ = q
    mid = (bid + ask) / 2
    won_yes = rec["result"] == "yes"
    if mid < fade_max:      # fade: buy NO
        side, won = "fade", not won_yes
        tk, mk = 100 - bid, 100 - ask
    elif mid >= fav_min:    # favourite: buy YES
        side, won = "fav", won_yes
        tk, mk = ask, bid
    else:
        return None
    pnl = lambda entry, rate: ((100 - entry) if won else -entry) - fee(entry, rate)
    return {"side": side, "mid": mid, "spread": ask - bid, "won": won, "yes": won_yes,
            "taker": pnl(tk, taker_rate), "maker": pnl(mk, maker_rate), "tk_entry": tk, "mk_entry": mk}


def tstat(xs: list[float]) -> tuple[float, float, float]:
    n = len(xs)
    if n < 2: return (st.mean(xs) if xs else float("nan"), float("nan"), float("nan"))
    m, sd = st.mean(xs), st.pstdev(xs) * math.sqrt(n / (n - 1))
    return m, sd, (m / (sd / math.sqrt(n)) if sd > 0 else float("inf"))


def run(group: str, frac: float, fade_max: int, fav_min: int, taker_rate: float, maker_rate: float, max_spread: int, days: float | None = None, min_bid: int = 0) -> None:
    recs = load(group)
    rows = []
    for r in recs:
        q = entry_quote(r, frac, days)
        if q is None or (q[1] - q[0]) > max_spread or q[0] < min_bid: continue
        t = trade(r, q, fade_max, fav_min, taker_rate, maker_rate)
        if t: rows.append({**t, "series": r["series"], "event": r["event_ticker"], "date": str(event_date(r["event_ticker"]))})
    print(f"\n=== {group} | entry_frac={frac} entry_days={days} min_bid={min_bid} fade<{fade_max} fav>={fav_min} taker={taker_rate} maker={maker_rate} max_spread={max_spread} | markets={len(recs)} traded={len(rows)} ===")
    for side in ("fade", "fav"):
        print(f"\n--- {side.upper()} ---")
        print(f"{'series':13s} {'n':>5s} {'events':>6s} {'impl%':>6s} {'real%':>6s} {'win%':>5s} {'taker c/ct':>10s} {'maker c/ct':>10s} | per-event taker mean/sd/t {'':8s} per-event maker mean/sd/t {'':8s} worst_ev_tk")
        pooled_by_date = collections.defaultdict(lambda: [0.0, 0.0])
        for series in GROUPS[group] + ["ALL"]:
            sub = [x for x in rows if x["side"] == side and (series == "ALL" or x["series"] == series)]
            if not sub: continue
            ev = collections.defaultdict(lambda: [0.0, 0.0])
            for x in sub:
                ev[x["event"]][0] += x["taker"]; ev[x["event"]][1] += x["maker"]
                if series != "ALL":
                    pooled_by_date[x["date"]][0] += x["taker"]; pooled_by_date[x["date"]][1] += x["maker"]
            tk = [v[0] for v in ev.values()]; mk = [v[1] for v in ev.values()]
            mt, sdt, tt = tstat(tk); mm, sdm, tm = tstat(mk)
            impl = st.mean(x["mid"] for x in sub); real = 100 * st.mean(x["yes"] for x in sub)
            print(f"{series:13s} {len(sub):5d} {len(ev):6d} {impl:6.1f} {real:6.1f} {100*st.mean(x['won'] for x in sub):5.1f} {st.mean(x['taker'] for x in sub):10.2f} {st.mean(x['maker'] for x in sub):10.2f} | {mt:8.1f} {sdt:7.1f} {tt:5.2f} {'':8s} {mm:8.1f} {sdm:7.1f} {tm:5.2f} {'':8s} {min(tk):8.1f}")
        if pooled_by_date:
            tk = [v[0] for v in pooled_by_date.values()]; mk = [v[1] for v in pooled_by_date.values()]
            mt, sdt, tt = tstat(tk); mm, sdm, tm = tstat(mk)
            cum, peak, dd = 0.0, 0.0, 0.0
            for d in sorted(pooled_by_date):
                cum += pooled_by_date[d][0]; peak = max(peak, cum); dd = min(dd, cum - peak)
            print(f"BY DATE (all series pooled, n={len(tk)} days): taker mean/sd/t = {mt:.1f}/{sdt:.1f}/{tt:.2f}   maker = {mm:.1f}/{sdm:.1f}/{tm:.2f}   taker maxDD={dd:.0f}c  worst day={min(tk):.0f}c  best={max(tk):.0f}c")
    # calibration by implied bucket (all sides, all series)
    print("\n--- calibration at entry (implied mid bucket -> realised YES rate; net = fade NO for <50, buy YES for >=50) ---")
    print(f"{'bucket':>8s} {'n':>5s} {'events':>6s} {'impl%':>6s} {'real%':>6s} {'taker c/ct':>10s} {'maker c/ct':>10s}")
    allq = []
    for r in recs:
        q = entry_quote(r, frac, days)
        if q is None or (q[1] - q[0]) > max_spread or q[0] < min_bid: continue
        t = trade(r, q, 50, 50, taker_rate, maker_rate)
        if t: allq.append({**t, "event": r["event_ticker"]})
    for lo, hi in [(0, 5), (5, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 95), (95, 101)]:
        sub = [x for x in allq if lo <= x["mid"] < hi]
        if sub:
            print(f"{lo:3d}-{hi:3d} {len(sub):5d} {len({x['event'] for x in sub}):6d} {st.mean(x['mid'] for x in sub):6.1f} {100*st.mean(x['yes'] for x in sub):6.1f} {st.mean(x['taker'] for x in sub):10.2f} {st.mean(x['maker'] for x in sub):10.2f}")


# ---------------- index vs VIX-lognormal fair ----------------
def yahoo_intraday(sym: str, interval: str = "30m", rng: str = "60d") -> dict[int, float]:
    """{bar_start_utc_ts: open} — the traded level at that instant."""
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range={rng}&interval={interval}")
    res = d["chart"]["result"][0]; q = res["indicators"]["quote"][0]
    return {int(t): float(o) for t, o in zip(res["timestamp"], q["open"]) if o is not None}


def ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def lognormal_fair(S: float, sig: float, strike_type: str, floor: float | None, cap: float | None) -> float | None:
    """P(YES) in cents under zero-drift lognormal with total sigma `sig` to the close."""
    z = lambda K: (math.log(S / K) - 0.5 * sig * sig) / sig       # P(close > K) = N(z)
    if strike_type == "greater" and floor is not None:
        return 100 * ncdf(z(floor))
    if strike_type == "less" and cap is not None:
        return 100 * (1 - ncdf(z(cap)))
    if strike_type == "between" and floor is not None and cap is not None:
        return 100 * (ncdf(z(floor)) - ncdf(z(cap)))
    return None


def index_fair(sigma_mult: float, thr: float, taker_rate: float, maker_rate: float, max_spread: int, entry_utc: str) -> None:
    """Quote = the hourly candle ending exactly at entry_utc (first post-open candle by default);
    spot/vol = the 30-min Yahoo bar opening at that instant; sigma = VIX/sqrt(252) * sqrt(hours_left/6.5) * mult."""
    refs = {"KXINX": ("^GSPC", "^VIX"), "KXNASDAQ100": ("^NDX", "^VXN")}
    px = {s: yahoo_intraday(s) for pair in refs.values() for s in pair}
    hh, mm = map(int, entry_utc.split(":"))
    print(f"\n=== index-fair | sigma_mult={sigma_mult} thr={thr}c entry={entry_utc}Z taker={taker_rate} maker={maker_rate} (Yahoo 30m bars, 60d) ===")
    for series, (spot_sym, vol_sym) in refs.items():
        rows, cal = [], []
        for r in load("index"):
            if r["series"] != series: continue
            day = event_date(r["event_ticker"])
            if day is None: continue
            tgt = int(dt.datetime.combine(day, dt.time(hh, mm), dt.timezone.utc).timestamp())
            close_ts = int(dt.datetime.combine(day, dt.time(20, 0), dt.timezone.utc).timestamp())   # 4pm ET (EDT)
            if tgt not in px[spot_sym] or tgt not in px[vol_sym] or tgt >= close_ts: continue
            S, V = px[spot_sym][tgt], px[vol_sym][tgt]
            hours_left = (close_ts - tgt) / 3600
            sig = V / 100 / math.sqrt(252) * math.sqrt(hours_left / 6.5) * sigma_mult
            fair = lognormal_fair(S, sig, r.get("strike_type"), r.get("floor") and float(r["floor"]), r.get("cap") and float(r["cap"]))
            if fair is None: continue
            q = next(((b, a) for t, b, a, *_ in r["candles"] if t == tgt and b is not None and a is not None and 0 <= b < a <= 100), None)
            if q is None or q[1] - q[0] > max_spread: continue
            bid, ask = q; yes = r["result"] == "yes"; mid = (bid + ask) / 2
            cal.append((fair, mid, yes))
            if fair - ask > thr:    won, tk, mk, side = yes, ask, bid, "yes"
            elif bid - fair > thr:  won, tk, mk, side = not yes, 100 - bid, 100 - ask, "no"
            else: continue
            pnl = lambda e, rate: ((100 - e) if won else -e) - fee(e, rate)
            rows.append({"date": str(day), "side": side, "edge": abs(fair - mid), "taker": pnl(tk, taker_rate), "maker": pnl(mk, maker_rate), "won": won})
        if not cal:
            print(f"{series}: no priced strikes (check Yahoo bars / entry time)"); continue
        bf = st.mean((f / 100 - y) ** 2 for f, m, y in cal); bm = st.mean((m / 100 - y) ** 2 for f, m, y in cal)
        print(f"{series}: priced strikes={len(cal)} days={len({r for r in [c for c in cal]}) if False else len(set(str(event_date(r['event_ticker'])) for r in load('index') if r['series']==series))} "
              f"mean fair={st.mean(f for f, m, y in cal):.1f}c mean mid={st.mean(m for f, m, y in cal):.1f}c realised={100*st.mean(y for f, m, y in cal):.1f}%  "
              f"Brier fair={bf:.4f} market={bm:.4f} ({'fair better' if bf < bm else 'MARKET better'})")
        if not rows:
            print(f"    trades at thr={thr}: none"); continue
        ev = collections.defaultdict(lambda: [0.0, 0.0])
        for x in rows: ev[x["date"]][0] += x["taker"]; ev[x["date"]][1] += x["maker"]
        mt, sdt, tt = tstat([v[0] for v in ev.values()]); mm_, sdm, tm = tstat([v[1] for v in ev.values()])
        print(f"    trades={len(rows)} days={len(ev)} yes/no={sum(x['side']=='yes' for x in rows)}/{sum(x['side']=='no' for x in rows)} win%={100*st.mean(x['won'] for x in rows):.1f} "
              f"mean |edge|={st.mean(x['edge'] for x in rows):.1f}c  taker c/ct={st.mean(x['taker'] for x in rows):.2f} maker c/ct={st.mean(x['maker'] for x in rows):.2f} | per-day taker {mt:.1f}/{sdt:.1f}/t={tt:.2f}  maker {mm_:.1f}/{sdm:.1f}/t={tm:.2f}")


def selftest() -> None:
    assert abs(fee(50, 0.07) - 1.75) < 1e-9 and abs(fee(95, 0.07) - 0.3325) < 1e-9 and fee(50, 0.0) == 0
    rec = {"open_ts": 0, "close_ts": 100, "result": "no", "candles": [[10, 5, 7, None, 0, 0], [40, 6, 8, None, 0, 0], [70, 9, 11, None, 0, 0]]}
    assert entry_quote(rec, 0.5) == (6, 8, 40), "must take last candle at/before target, not nearest"
    assert entry_quote(rec, 0.5, days=40 / 86400) == (6, 8, 40) and entry_quote(rec, 0.5, days=2) is None
    t = trade(rec, (6, 8, 40), 30, 50, 0.07, 0.0)
    assert t["side"] == "fade" and t["won"] and abs(t["taker"] - (6 - fee(94, 0.07))) < 1e-9 and abs(t["maker"] - 8) < 1e-9
    rec["result"] = "yes"; t = trade(rec, (6, 8, 40), 30, 50, 0.07, 0.0)
    assert not t["won"] and abs(t["taker"] - (-94 - fee(94, 0.07))) < 1e-9
    t = trade(rec, (80, 84, 40), 30, 50, 0.07, 0.0175)
    assert t["side"] == "fav" and t["won"] and abs(t["taker"] - (16 - fee(84, 0.07))) < 1e-9 and abs(t["maker"] - (20 - fee(80, 0.0175))) < 1e-9
    assert trade(rec, (35, 40, 40), 30, 50, 0.07, 0) is None
    assert event_date("KXBTCMAXMON-BTC-26AUG31") == dt.date(2026, 8, 31) and event_date("KXSILVERD-26SEP1617") == dt.date(2026, 9, 16)
    assert abs(ncdf(0) - 0.5) < 1e-12
    f_gt, f_lt = lognormal_fair(100, 0.01, "greater", 100, None), lognormal_fair(100, 0.01, "less", None, 100)
    assert abs(f_gt + f_lt - 100) < 1e-9 and f_gt < 50 < f_lt, "zero-drift lognormal: P(>S) just under 50 (Jensen)"
    fb = lognormal_fair(100, 0.01, "between", 99, 101)
    assert abs(fb - (lognormal_fair(100, 0.01, "greater", 99, None) - lognormal_fair(100, 0.01, "greater", 101, None))) < 1e-9 and 60 < fb < 70
    print("selftest ok")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull"); p.add_argument("--group", choices=GROUPS, required=True); p.add_argument("--sleep", type=float, default=0.3); p.add_argument("--only", nargs="*", help="subset of the group's series"); p.add_argument("--historical", action="store_true", help="use /historical/markets (older than the ~9-week live window)"); p.add_argument("--since", default=None, help="skip markets closing before this UTC date (YYYY-MM-DD)")
    p = sub.add_parser("run"); p.add_argument("--group", choices=GROUPS, required=True); p.add_argument("--entry-frac", type=float, default=0.7); p.add_argument("--entry-days", type=float, default=None, help="fixed entry N days after open (overrides --entry-frac)"); p.add_argument("--min-bid", type=int, default=0, help="skip strikes whose yes_bid is below this (1 = require a real bid; the maker fill on a no-bid strike is fiction)")
    p.add_argument("--fade-max", type=int, default=30); p.add_argument("--fav-min", type=int, default=50)
    p.add_argument("--taker-rate", type=float, default=0.07); p.add_argument("--maker-rate", type=float, default=0.0); p.add_argument("--max-spread", type=int, default=10)
    p = sub.add_parser("index-fair"); p.add_argument("--sigma-mult", type=float, default=0.8); p.add_argument("--thr", type=float, default=5.0)
    p.add_argument("--taker-rate", type=float, default=0.07); p.add_argument("--maker-rate", type=float, default=0.0); p.add_argument("--max-spread", type=int, default=10); p.add_argument("--entry-utc", default="14:00")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "pull": pull(a.group, a.sleep, a.only, a.historical, a.since)
    elif a.cmd == "run": run(a.group, a.entry_frac, a.fade_max, a.fav_min, a.taker_rate, a.maker_rate, a.max_spread, a.entry_days, a.min_bid)
    elif a.cmd == "index-fair": index_fair(a.sigma_mult, a.thr, a.taker_rate, a.maker_rate, a.max_spread, a.entry_utc)
    else: selftest()
    return 0


if __name__ == "__main__":
    sys.exit(main())
