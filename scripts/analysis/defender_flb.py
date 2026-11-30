"""Defender scripts for the FLB liquid-markets review. Protocol is pre-registered in
docs/research/defender_flb_liquid.md section 0; this file implements it and nothing else
is run on the held-out half. Helpers are vendored from the harness at md5 a130b996 (see below) so results are frozen.

  uv run python scripts/analysis/defender_flb.py t1-select                          # grid on the first 18 event-days ONLY
  uv run python scripts/analysis/defender_flb.py t1-holdout --frac F --fade-max M --fill maker|taker   # the ONE held-out look
  uv run python scripts/analysis/defender_flb.py t1-explore                         # full-sample sweeps (exploratory)
  uv run python scripts/analysis/defender_flb.py capacity --group commodities --frac 0.7 --fade-max 30
  uv run python scripts/analysis/defender_flb.py t2                                 # one-touch descriptive, n=2 months
  uv run python scripts/analysis/defender_flb.py t2-power                           # forward-collector power (simulation)
  uv run python scripts/analysis/defender_flb.py t3                                 # index fair, handles 'between' brackets
  uv run python scripts/analysis/defender_flb.py selftest

Maker fill rule (pre-registered): a resting order counts as filled only if a LATER candle in the same
market (after the entry candle, before close) prints volume > 0 with mean trade price at/through the
resting price (fade: mean >= yes_ask we rest at; fav: mean <= yes_bid we rest at). Unfilled -> dropped.
"""
from __future__ import annotations
import argparse, collections, math, os, random, statistics as st, sys
import datetime as dt, json, types, urllib.request

# Helpers vendored VERBATIM from flb_liquid_backtest.py @ md5 a130b996 (the version read at pre-registration,
# 2026-09-20 17:17Z) so the pre-registered result cannot move if the shared harness is edited mid-review.
def _load(group):
    recs = []
    for series in H.GROUPS[group]:
        path = f"{H.CACHE}/{series}.jsonl"
        if os.path.exists(path):
            with open(path) as f:
                recs += [json.loads(l) for l in f if l.strip()]
    seen, out = set(), []
    for r in recs:
        if r["ticker"] not in seen: seen.add(r["ticker"]); out.append(r)
    return out
_MON = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
def _event_date(event_ticker):
    seg = event_ticker.split("-")[-1]
    try: return dt.date(2000 + int(seg[0:2]), _MON[seg[2:5]], int(seg[5:7]))
    except (KeyError, ValueError): return None
def _entry_quote(rec, frac):
    target = rec["open_ts"] + frac * (rec["close_ts"] - rec["open_ts"]); best = None
    for t, bid, ask, *_ in rec["candles"]:
        if t > target: break
        if bid is not None and ask is not None and 0 < ask <= 100 and 0 <= bid < ask: best = (bid, ask, t)
    return best
def _fee(p_cents, rate):
    p = p_cents / 100.0; return rate * p * (1 - p) * 100.0
def _trade(rec, q, fade_max, fav_min, taker_rate, maker_rate):
    bid, ask, _ = q; mid = (bid + ask) / 2; won_yes = rec["result"] == "yes"
    if mid < fade_max: side, won, tk, mk = "fade", not won_yes, 100 - bid, 100 - ask
    elif mid >= fav_min: side, won, tk, mk = "fav", won_yes, ask, bid
    else: return None
    pnl = lambda entry, rate: ((100 - entry) if won else -entry) - _fee(entry, rate)
    return {"side": side, "mid": mid, "spread": ask - bid, "won": won, "yes": won_yes,
            "taker": pnl(tk, taker_rate), "maker": pnl(mk, maker_rate), "tk_entry": tk, "mk_entry": mk}
def _tstat(xs):
    n = len(xs)
    if n < 2: return (st.mean(xs) if xs else float("nan"), float("nan"), float("nan"))
    m, sd = st.mean(xs), st.pstdev(xs) * math.sqrt(n / (n - 1))
    return m, sd, (m / (sd / math.sqrt(n)) if sd > 0 else float("inf"))
def _ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def _yahoo_daily(sym):
    req = urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range=6mo&interval=1d", headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=30)); res = d["chart"]["result"][0]; q = res["indicators"]["quote"][0]
    return {str(dt.datetime.fromtimestamp(t, dt.timezone.utc).date()): (float(o), float(c)) for t, o, c in zip(res["timestamp"], q["open"], q["close"]) if o is not None and c is not None}
H = types.SimpleNamespace(CACHE="data/research/flb_liquid", load=_load, event_date=_event_date, entry_quote=_entry_quote, fee=_fee,
    trade=_trade, tstat=_tstat, ncdf=_ncdf, yahoo_daily=_yahoo_daily,
    GROUPS={"commodities": ["KXSILVERD", "KXCOPPERD", "KXGOLDD", "KXNATGASD", "KXBRENTD", "KXWTI"],
            "onetouch": ["KXBTCMAXMON", "KXBTCMINMON", "KXETHMAXMON", "KXETHMINMON", "KXSOLMAXMON", "KXSOLMINMON",
                         "KXXRPMAXMON", "KXXRPMINMON", "KXDOGEMAXMON", "KXDOGEMINMON", "KXHYPEMAXMON", "KXHYPEMINMON",
                         "KXBNBMAXMON", "KXBNBMINMON", "KXZECMAXMON", "KXZECMINMON"],
            "index": ["KXINX", "KXNASDAQ100"]})

N_SELECT = 18
FRACS, FADES, FILLS = (0.3, 0.5, 0.7), (10, 20, 30), ("maker", "taker")

def cents(x):
    return None if x in (None, "") else float(x) * 100

def maker_filled(rec: dict, t_entry: int, rest_yes: float, side: str) -> bool:
    for t, _b, _a, mean, vol, _oi in rec["candles"]:
        if t <= t_entry: continue
        if t > rec["close_ts"]: break
        m = cents(mean)
        if vol > 0 and m is not None and ((side == "fade" and m >= rest_yes) or (side == "fav" and m <= rest_yes)):
            return True
    return False

def rows_for(recs, frac, fade_max, side="fade", maker_rate=0.0, taker_rate=0.07, max_spread=10, fav_min=50):
    out = []
    for r in recs:
        q = H.entry_quote(r, frac)
        if q is None or q[1] - q[0] > max_spread: continue
        t = H.trade(r, q, fade_max, fav_min, taker_rate, maker_rate)
        if not t or t["side"] != side: continue
        rest = q[1] if side == "fade" else q[0]
        v_post = sum(c[4] for c in r["candles"] if q[2] < c[0] <= r["close_ts"])
        oi_entry = next((c[5] for c in r["candles"] if c[0] == q[2]), 0.0)
        out.append({**t, "series": r["series"], "date": str(H.event_date(r["event_ticker"])), "event": r["event_ticker"],
                    "filled": maker_filled(r, q[2], rest, side), "v_day": r["volume"], "v_post": v_post, "oi_entry": oi_entry})
    return out

def per_day(rows, fill, dates=None, strict=True):
    d = collections.defaultdict(float); n = collections.Counter()
    for x in rows:
        if dates is not None and x["date"] not in dates: continue
        if fill == "maker" and strict and not x["filled"]: continue
        d[x["date"]] += x[fill]; n[x["date"]] += 1
    return d, n

def summarize(d):
    xs = [d[k] for k in sorted(d)]
    m, sd, t = H.tstat(xs)
    return {"days": len(xs), "mean": m, "sd": sd, "t": t, "worst": min(xs) if xs else float("nan"), "best": max(xs) if xs else float("nan")}

def split_dates(recs):
    ds = sorted({str(H.event_date(r["event_ticker"])) for r in recs})
    return ds[:N_SELECT], ds[N_SELECT:]

def fmt(s):
    return f"days={s['days']:3d} mean={s['mean']:7.1f} sd={s['sd']:7.1f} t={s['t']:5.2f} worst={s['worst']:7.1f} best={s['best']:7.1f}"

# ---------------- T1 ----------------
def t1_select():
    recs = H.load("commodities"); sel, hold = split_dates(recs); sel = set(sel)
    print(f"selection set: {len(sel)} dates {min(sel)}..{max(sel)} | held-out: {len(hold)} dates (NOT evaluated here)")
    table = []
    for frac in FRACS:
        rows = {fm: rows_for(recs, frac, fm) for fm in FADES}
        for fm in FADES:
            for fill in FILLS:
                d, n = per_day(rows[fm], fill, sel); s = summarize(d)
                s.update(frac=frac, fade_max=fm, fill=fill, trades=sum(n.values()))
                table.append(s)
                print(f"frac={frac} fade<{fm:2d} {fill:5s} trades={s['trades']:4d} {fmt(s)}")
    elig = [s for s in table if s["days"] >= 12]
    best = max(elig, key=lambda s: (s["t"], s["mean"])) if elig else None
    if best and best["t"] >= 1.0:
        print(f"\nSELECTED: frac={best['frac']} fade_max={best['fade_max']} fill={best['fill']} (t={best['t']:.2f} on selection set)")
    else:
        print("\nNOT SELECTED (no eligible config with t>=1.0); fallback = frac=0.7 fade_max=30 fill=maker")

def t1_holdout(frac, fade_max, fill):
    recs = H.load("commodities"); _sel, hold = split_dates(recs); hold_set = set(hold)
    rows = rows_for(recs, frac, fade_max)
    d, n = per_day(rows, fill, hold_set); s = summarize(d)
    print(f"HELD-OUT ({len(hold)} dates {hold[0]}..{hold[-1]}) | frac={frac} fade<{fade_max} fill={fill} | trades={sum(n.values())}")
    for k in sorted(d): print(f"  {k}  n={n[k]:3d}  net={d[k]:8.1f}c")
    print(fmt(s))
    c1, c2, c3 = s["mean"] > 0, s["t"] >= 2.0, s["worst"] > -3 * s["mean"]
    print(f"criteria: mean>0 {c1} | t>=2 {c2} | worst>-3*mean {c3}  ==> {'PASS' if c1 and c2 and c3 else 'FAIL'}")

def t1_explore():
    recs = H.load("commodities"); sel, hold = split_dates(recs); sel, hold = set(sel), set(hold)
    print("=== EXPLORATORY: full sample, both halves, both fills, maker-rate 0 / 0.0175, strict fill vs harness 100% fill ===")
    for frac in FRACS:
        for fm in FADES:
            for mr in (0.0, 0.0175):
                rows = rows_for(recs, frac, fm, maker_rate=mr)
                for fill in FILLS:
                    if fill == "taker" and mr > 0: continue
                    for strict in ((True, False) if fill == "maker" else (True,)):
                        parts = []
                        for lab, ds in (("ALL", None), ("sel", sel), ("hold", hold)):
                            d, _ = per_day(rows, fill, ds, strict); s = summarize(d)
                            parts.append(f"{lab}: n={s['days']:2d} mean={s['mean']:6.1f} t={s['t']:5.2f}")
                        fr = sum(x["filled"] for x in rows) / max(1, len(rows))
                        print(f"frac={frac} fade<{fm:2d} {fill:5s} mr={mr:<6} {'strict' if strict else '100%fl'} fillrate={fr:4.0%} | " + " | ".join(parts))
    print("\n--- per-series, frac=0.7 fade<30 (maker strict / taker), full sample ---")
    rows = rows_for(recs, 0.7, 30)
    for ser in H.GROUPS["commodities"]:
        sub = [x for x in rows if x["series"] == ser]
        if not sub: print(f"{ser:10s} no trades"); continue
        impl = st.mean(x["mid"] for x in sub); real = 100 * st.mean(x["yes"] for x in sub)
        dm, _ = per_day(sub, "maker"); dt_, _ = per_day(sub, "taker"); sm, stk = summarize(dm), summarize(dt_)
        print(f"{ser:10s} n={len(sub):4d} impl={impl:5.1f} real={real:5.1f} fill={sum(x['filled'] for x in sub)/len(sub):4.0%} | maker {fmt(sm)} | taker mean={stk['mean']:6.1f} t={stk['t']:5.2f}")
    print("\n--- favourite side (buy YES, mid>=50), frac=0.7, maker strict / taker ---")
    fav = rows_for(recs, 0.7, 30, side="fav")
    for fill in FILLS:
        for lab, ds in (("ALL", None), ("sel", sel), ("hold", hold)):
            s = summarize(per_day(fav, fill, ds)[0]); print(f"fav {fill:5s} {lab:4s} {fmt(s)}")
    print("\n--- calibration at entry (frac=0.7, all strikes, implied-mid bucket -> realised YES%) ---")
    allq = []
    for r in recs:
        q = H.entry_quote(r, 0.7)
        if q and q[1] - q[0] <= 10: allq.append(((q[0] + q[1]) / 2, r["result"] == "yes", r["volume"]))
    for lo in range(0, 100, 10):
        b = [x for x in allq if lo <= x[0] < lo + 10]
        if b: print(f"  [{lo:2d},{lo+10:3d}) n={len(b):4d} impl={st.mean(x[0] for x in b):5.1f} real={100*st.mean(x[1] for x in b):5.1f} med_vol={st.median(x[2] for x in b):7.0f}")

# ---------------- capacity ----------------
def capacity(group, frac, fade_max, side="fade"):
    recs = H.load(group); rows = rows_for(recs, frac, fade_max, side=side)
    print(f"=== capacity | {group} frac={frac} {side} fade<{fade_max} | volume/OI only, no outcomes used ===")
    print(f"{'series':13s} {'days':>4s} {'strk/day':>8s} {'medV/strk':>9s} {'ΣVday':>8s} {'ΣVpost':>8s} {'ΣOIent':>8s} | {'maker=.25ΣVpost':>15s} {'taker=.10ΣVday':>14s}  (per-day medians, contracts)")
    for ser in H.GROUPS[group] + ["ALL"]:
        sub = [x for x in rows if ser == "ALL" or x["series"] == ser]
        if not sub: continue
        by = collections.defaultdict(list)
        for x in sub: by[x["date"]].append(x)
        med = lambda f: st.median(f(v) for v in by.values())
        print(f"{ser:13s} {len(by):4d} {med(len):8.1f} {st.median(x['v_day'] for x in sub):9.0f} {med(lambda v: sum(x['v_day'] for x in v)):8.0f} {med(lambda v: sum(x['v_post'] for x in v)):8.0f} {med(lambda v: sum(x['oi_entry'] for x in v)):8.0f} | {0.25*med(lambda v: sum(x['v_post'] for x in v)):15.0f} {0.10*med(lambda v: sum(x['v_day'] for x in v)):14.0f}")

# ---------------- T2 ----------------
def t2():
    recs = H.load("onetouch")
    months = collections.Counter(str(H.event_date(r["event_ticker"]))[:7] for r in recs)
    print(f"one-touch markets={len(recs)} by settlement month: {dict(months)}")
    for frac in (0.1, 0.3, 0.5, 0.7):
        rows = rows_for(recs, frac, 30)
        print(f"\n--- fade<30 at frac={frac}: markets={len(rows)} ---")
        for ser in H.GROUPS["onetouch"] + ["ALL"]:
            sub = [x for x in rows if ser == "ALL" or x["series"] == ser]
            if not sub: continue
            ev = collections.defaultdict(float)
            for x in sub: ev[x["event"]] += x["maker"]
            impl = st.mean(x["mid"] for x in sub); real = 100 * st.mean(x["yes"] for x in sub)
            print(f"{ser:13s} n={len(sub):3d} coin-months={len(ev):2d} impl={impl:5.1f} real={real:5.1f} fill={sum(x['filled'] for x in sub)/len(sub):4.0%} maker c/ct={st.mean(x['maker'] for x in sub):6.1f} taker c/ct={st.mean(x['taker'] for x in sub):6.1f} worst_cm={min(ev.values()):7.0f}")
    print("\n--- premium decay: mean mid of strikes that are <30 at frac=0.1, re-quoted at later fracs ---")
    rows01 = {x["event"] + x["series"]: None for x in rows_for(recs, 0.1, 30)}
    for frac in (0.1, 0.3, 0.5, 0.7, 0.9):
        mids = []
        for r in recs:
            q = H.entry_quote(r, frac)
            q0 = H.entry_quote(r, 0.1)
            if q and q0 and (q0[0] + q0[1]) / 2 < 30 and q[1] - q[0] <= 10: mids.append((q[0] + q[1]) / 2)
        if mids: print(f"  frac={frac}: n={len(mids)} mean mid={st.mean(mids):5.1f}")

def t2_power(true_touch=0.02, n_sims=3000, seed=1):
    """Months of forward data until fading all <10c strikes (entry frac 0.3, maker at ask, fee 0) is distinguished
    from fair at 80% power, one-sided alpha 5%. Within a coin-month touches are NESTED (touching the k-th strike
    touches all nearer ones), which is the one-touch structure, so effective n is ~1 per coin-month. The test is a
    Monte-Carlo one: reject if the realised P&L sum exceeds the 95th percentile of the sum under fair pricing
    (a t-test is invalid here: samples with zero touches give sd=0)."""
    recs = H.load("onetouch"); rows = rows_for(recs, 0.3, 10)
    lad = collections.defaultdict(list)
    for x in rows: lad[x["event"]].append(x["mk_entry"])  # NO price we pay = 100 - ask
    ladders = [sorted(v) for v in lad.values()]
    cm_per_month = len(ladders) / 2  # two elapsed months
    print(f"cheap-strike ladders: {len(ladders)} coin-months, mean strikes/ladder={st.mean(len(l) for l in ladders):.1f}, coin-months/month~{cm_per_month:.0f}")
    rnd = random.Random(seed)
    def sim_month(alt):
        u = rnd.random(); pnl = 0.0
        for p_no in ladders[rnd.randrange(len(ladders))]:
            a = (100 - p_no) / 100
            p = true_touch * (a / 0.06) if alt else a   # alt: a 6c strike truly touches 2%; null: price is fair
            pnl += (100 - p_no) if u >= p else -p_no
        return pnl
    for months in (2, 3, 4, 6, 9, 12, 18, 24):
        n = int(months * cm_per_month)
        null = sorted(sum(sim_month(False) for _ in range(n)) for _ in range(n_sims))
        thr = null[int(0.95 * n_sims)]
        power = sum(sum(sim_month(True) for _ in range(n)) > thr for _ in range(n_sims)) / n_sims
        print(f"  months={months:2d} coin-months={n:3d}: null 95th pct={thr:7.0f}c  power={power:.2f}")

# ---------------- T3 ----------------
def fair_bracket(S, sig, r):
    p_gt = lambda K: H.ncdf(math.log(S / K) / sig - 0.5 * sig)   # P(close > K), lognormal, zero drift
    st_ = r.get("strike_type")
    if st_ == "greater": return 100 * p_gt(float(r["floor"]))
    if st_ == "less": return 100 * (1 - p_gt(float(r["cap"])))
    if st_ == "between": return 100 * (p_gt(float(r["floor"])) - p_gt(float(r["cap"])))
    return None

def t3(entry_utc="13:45", max_spread=10, taker_rate=0.07):
    import datetime as dt
    refs = {"KXINX": ("^GSPC", "^VIX"), "KXNASDAQ100": ("^NDX", "^VXN")}
    px = {s: H.yahoo_daily(s) for pair in refs.values() for s in pair}
    hh, mm = map(int, entry_utc.split(":"))
    recs = H.load("index")
    print(f"index markets={len(recs)} strike types={dict(collections.Counter(r['strike_type'] for r in recs))}")
    for series, (spot, vol) in refs.items():
        print(f"\n=== {series} | entry {entry_utc}Z | grid sigma_mult x thr | per-day sums, 1 contract/strike ===")
        print(f"{'sig':>4s} {'thr':>3s} {'days':>4s} {'trades':>6s} {'medVol':>6s} {'taker mean/t':>14s} {'maker(100%) mean/t':>19s} {'maker(strict) mean/t':>21s}")
        for sm in (0.6, 0.8, 1.0):
            for thr in (3, 5, 8):
                dtk, dmk, dms = collections.defaultdict(float), collections.defaultdict(float), collections.defaultdict(float); vols = []; n = 0
                for r in recs:
                    if r["series"] != series: continue
                    day = H.event_date(r["event_ticker"])
                    if day is None or str(day) not in px[spot] or str(day) not in px[vol]: continue
                    S = px[spot][str(day)][0]; V = px[vol][str(day)][0]
                    sig = V / 100 / math.sqrt(252) * sm
                    fair = fair_bracket(S, sig, r)
                    if fair is None: continue
                    tgt = int(dt.datetime.combine(day, dt.time(hh, mm), dt.timezone.utc).timestamp())
                    q = None
                    for t, bid, ask, *_ in r["candles"]:
                        if t > tgt: break
                        if bid is not None and ask is not None and 0 <= bid < ask <= 100: q = (bid, ask, t)
                    if q is None or q[1] - q[0] > max_spread: continue
                    bid, ask, tq = q; yes = r["result"] == "yes"
                    if fair - ask > thr: tk, mk, won, rest, side = ask, bid, yes, bid, "fav"
                    elif bid - fair > thr: tk, mk, won, rest, side = 100 - bid, 100 - ask, not yes, ask, "fade"
                    else: continue
                    pnl = lambda e, rate: ((100 - e) if won else -e) - H.fee(e, rate)
                    dtk[str(day)] += pnl(tk, taker_rate); dmk[str(day)] += pnl(mk, 0.0)
                    if maker_filled(r, tq, rest, side): dms[str(day)] += pnl(mk, 0.0)
                    vols.append(r["volume"]); n += 1
                a, b, c = summarize(dtk), summarize(dmk), summarize(dms)
                print(f"{sm:4.1f} {thr:3d} {a['days']:4d} {n:6d} {st.median(vols) if vols else 0:6.0f} {a['mean']:7.1f}/{a['t']:5.2f} {b['mean']:12.1f}/{b['t']:5.2f} {c['mean']:14.1f}/{c['t']:5.2f} (strict days={c['days']})")

def selftest():
    rec = {"open_ts": 0, "close_ts": 100, "result": "no", "candles": [[10, 5, 7, None, 0, 0], [40, 6, 8, "0.05", 3, 10], [70, 9, 11, "0.09", 2, 12], [90, 9, 11, "0.06", 0, 12]]}
    assert maker_filled(rec, 40, 8, "fade") and not maker_filled(rec, 40, 10, "fade") and not maker_filled(rec, 70, 11, "fade")
    assert maker_filled(rec, 40, 9, "fav") and not maker_filled(rec, 40, 5, "fav")
    r = rows_for([{**rec, "series": "KXSILVERD", "event_ticker": "KXSILVERD-26SEP1617", "volume": 5}], 0.5, 30)[0]
    assert r["filled"] and r["v_post"] == 2 and r["oi_entry"] == 10 and r["date"] == "2026-09-16"
    S, sig = 100.0, 0.01
    g = fair_bracket(S, sig, {"strike_type": "greater", "floor": 100}); b = fair_bracket(S, sig, {"strike_type": "between", "floor": 99, "cap": 101})
    l = fair_bracket(S, sig, {"strike_type": "less", "cap": 100})
    assert abs(g + l - 100) < 1e-9 and 60 < b < 70, (g, l, b)
    ds = [{"event_ticker": f"KXSILVERD-26AUG{d:02d}17"} for d in range(1, 25)]
    assert len(split_dates(ds)[0]) == 18 and len(split_dates(ds)[1]) == 6
    print("selftest ok")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("t1-select"); sub.add_parser("t1-explore"); sub.add_parser("t2"); sub.add_parser("t3"); sub.add_parser("selftest")
    p = sub.add_parser("t1-holdout"); p.add_argument("--frac", type=float, required=True); p.add_argument("--fade-max", type=int, required=True); p.add_argument("--fill", choices=FILLS, required=True)
    p = sub.add_parser("capacity"); p.add_argument("--group", choices=H.GROUPS, required=True); p.add_argument("--frac", type=float, default=0.7); p.add_argument("--fade-max", type=int, default=30)
    p = sub.add_parser("t2-power"); p.add_argument("--true-touch", type=float, default=0.02)
    a = ap.parse_args()
    {"t1-select": t1_select, "t1-explore": t1_explore, "t2": t2, "t3": t3, "selftest": selftest,
     "t1-holdout": lambda: t1_holdout(a.frac, a.fade_max, a.fill),
     "capacity": lambda: capacity(a.group, a.frac, a.fade_max),
     "t2-power": lambda: t2_power(a.true_touch)}[a.cmd]()

if __name__ == "__main__":
    main()
