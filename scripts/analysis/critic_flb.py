"""Critic cuts on the FLB-liquid harness (read-only on the cache; reuses the harness' own functions).

  uv run python scripts/analysis/critic_flb.py commodities 0.5 0.7
  uv run python scripts/analysis/critic_flb.py onetouch 0.1 0.5
  uv run python scripts/analysis/critic_flb.py index 0.6 0.8 1.0        # sigma multipliers

Everything here is the harness' trade() applied to the harness' entry_quote(), then sliced the
adversarial way: per-event-day distribution, split-half, stressed fees/fills, <5c share, bid=0,
cross-series same-day correlation, tail bound on the observed loss rate, and for index a fair value
that respects strike_type (between/less/greater) instead of P(close>floor) for every market.
"""
from __future__ import annotations
import collections, datetime as dt, math, statistics as st, sys
sys.path.insert(0, "scripts/analysis")
import flb_liquid_backtest as H


def tstat(xs):
    n = len(xs)
    if n < 2: return (st.mean(xs) if xs else float("nan"), float("nan"), float("nan"))
    m, sd = st.mean(xs), st.stdev(xs)
    return m, sd, (m / (sd / math.sqrt(n)) if sd > 0 else float("inf"))


def upper_loss_rate(k, n, conf=0.95):
    """Clopper-Pearson one-sided upper bound on a loss probability given k losses in n."""
    try:
        from scipy.stats import beta
        return float(beta.ppf(conf, k + 1, n - k))
    except Exception:
        return 1 - (1 - conf) ** (1 / n) if k == 0 else float("nan")


def fade_rows(recs, frac, taker_rate=0.07, maker_rate=0.0, max_spread=10, days=None, slip=0):
    rows = []
    for r in recs:
        q = H.entry_quote(r, frac, days) if days is not None else H.entry_quote(r, frac)
        if q is None or (q[1] - q[0]) > max_spread: continue
        bid, ask, t = q
        t_ = H.trade(r, (bid, ask, t), 30, 50, taker_rate, maker_rate)
        if not t_: continue
        if slip:   # 1c-worse fill on both models: NO costs 1c more (yes_bid 1c lower / yes_ask 1c lower)
            won = t_["won"]
            tk, mk = t_["tk_entry"] + slip, t_["mk_entry"] + slip
            pnl = lambda e, rate: ((100 - e) if won else -e) - H.fee(e, rate)
            t_ = {**t_, "taker": pnl(tk, taker_rate), "maker": pnl(mk, maker_rate)}
        rows.append({**t_, "series": r["series"], "event": r["event_ticker"], "date": str(H.event_date(r["event_ticker"])),
                     "bid": bid, "ask": ask, "vol": r["volume"]})
    return rows


def by_key(rows, key, col):
    d = collections.defaultdict(float)
    for x in rows: d[x[key]] += x[col]
    return d


def describe(label, vals):
    xs = sorted(vals)
    if not xs: print(f"  {label}: none"); return
    m, sd, t = tstat(xs)
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    worst = xs[0]
    erase = (abs(worst) / m) if m > 0 else float("inf")
    print(f"  {label:34s} n={len(xs):3d} mean={m:7.1f} sd={sd:7.1f} t={t:5.2f}  min={worst:7.1f} p10={q(.1):7.1f} med={q(.5):7.1f} max={xs[-1]:7.1f}  "
          f"neg_days={sum(1 for v in xs if v < 0):2d}  worst/mean={erase:5.1f}x")


def commodities(fracs):
    recs = H.load("commodities")
    have = collections.Counter(r["series"] for r in recs)
    print(f"cache: {dict(have)}  event-days per series: { {s: len({r['event_ticker'] for r in recs if r['series']==s}) for s in have} }")
    for frac in fracs:
        base = [x for x in fade_rows(recs, frac) if x["side"] == "fade"]
        print(f"\n=== commodities FADE entry_frac={frac} | trades={len(base)} wins={sum(x['won'] for x in base)} losses={sum(not x['won'] for x in base)} ===")
        # (a) per-event-day distribution, per series and pooled by calendar date
        for s in H.GROUPS["commodities"]:
            sub = [x for x in base if x["series"] == s]
            if sub:
                describe(f"{s} taker /event-day", list(by_key(sub, "event", "taker").values()))
                describe(f"{s} maker /event-day", list(by_key(sub, "event", "maker").values()))
        describe("ALL by calendar date taker", list(by_key(base, "date", "taker").values()))
        describe("ALL by calendar date maker", list(by_key(base, "date", "maker").values()))
        # tail bound: is a 4c-gain / 95c-loss fade survivable at the loss rates the data can exclude?
        n, k = len(base), sum(not x["won"] for x in base)
        gain = st.mean(100 - x["tk_entry"] for x in base if x["won"]) if any(x["won"] for x in base) else 0
        loss = st.mean(x["tk_entry"] for x in base if not x["won"]) if k else st.mean(x["tk_entry"] for x in base)
        be = gain / (gain + loss) if gain + loss else float("nan")
        print(f"  tail: losses {k}/{n} = {k/n:.3%}; 95% upper bound on loss rate = {upper_loss_rate(k, n):.3%}; "
              f"mean win +{gain:.1f}c, mean loss -{loss:.1f}c -> break-even loss rate {be:.2%}")
        # (b) split-half by date
        dates = sorted({x["date"] for x in base}); half = len(dates) // 2
        for lab, ds in (("first half", set(dates[:half])), ("second half", set(dates[half:]))):
            sub = [x for x in base if x["date"] in ds]
            for col in ("taker", "maker"):
                m, sd, t = tstat(list(by_key(sub, "date", col).values()))
                print(f"  split {lab:11s} {col}: dates={len(ds):2d} trades={len(sub):4d} win%={100*st.mean(x['won'] for x in sub):5.1f} mean/date={m:7.1f} t={t:5.2f} c/ct={st.mean(x[col] for x in sub):6.2f}")
        # (c) stressed: maker fee 1.75%, and 1c-worse fill
        for lab, kw in (("maker fee 0.0175", dict(maker_rate=0.0175)), ("1c worse fill", dict(slip=1)), ("both", dict(maker_rate=0.0175, slip=1))):
            sub = [x for x in fade_rows(recs, frac, **kw) if x["side"] == "fade"]
            for col in ("taker", "maker"):
                m, sd, t = tstat(list(by_key(sub, "date", col).values()))
                print(f"  stress {lab:17s} {col}: c/ct={st.mean(x[col] for x in sub):6.2f} mean/date={m:7.1f} t={t:5.2f}")
        # (d) share of profit from mid<5c, and from bid==0 quotes
        for lab, pred in (("mid<5c", lambda x: x["mid"] < 5), ("5<=mid<10", lambda x: 5 <= x["mid"] < 10), ("mid>=10", lambda x: x["mid"] >= 10), ("bid==0", lambda x: x["bid"] == 0)):
            sub = [x for x in base if pred(x)]
            if not sub: continue
            tot_t, tot_m = sum(x["taker"] for x in base), sum(x["maker"] for x in base)
            print(f"  slice {lab:10s} n={len(sub):4d} losses={sum(not x['won'] for x in sub):2d} taker sum={sum(x['taker'] for x in sub):8.1f} ({100*sum(x['taker'] for x in sub)/tot_t if tot_t else 0:5.1f}% of total)  "
                  f"maker sum={sum(x['maker'] for x in sub):8.1f} ({100*sum(x['maker'] for x in sub)/tot_m if tot_m else 0:5.1f}%)  mean gain if won={st.mean(100-x['tk_entry'] for x in sub if x['won']) if any(x['won'] for x in sub) else 0:.2f}c")
        # (e) cross-series same-day correlation -> effective n
        per = {s: by_key([x for x in base if x["series"] == s], "date", "taker") for s in H.GROUPS["commodities"]}
        names = [s for s in per if len(per[s]) >= 8]
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = per[names[i]], per[names[j]]; common = sorted(set(a) & set(b))
                if len(common) >= 8:
                    xa, xb = [a[d] for d in common], [b[d] for d in common]
                    if st.pstdev(xa) > 0 and st.pstdev(xb) > 0:
                        c = st.correlation(xa, xb)
                        print(f"  corr {names[i]:10s} x {names[j]:10s} same-day taker P&L: r={c:5.2f} (n={len(common)})")
        vols = [x["vol"] for x in base]
        print(f"  volume: median lifetime vol of faded strikes={st.median(vols):.0f} contracts; zero-volume strikes={sum(1 for v in vols if v == 0)}/{len(vols)}")
    # who trades the longshots? candle mean price vs the book: at/above mid = YES buyer aggressed (lottery demand),
    # below mid = YES seller aggressed (someone already fading). Also when in the market's life the volume prints.
    for s in H.GROUPS["commodities"]:
        agg = collections.Counter(); vol_by_phase = collections.Counter(); n_cand = 0
        for r in recs:
            if r["series"] != s: continue
            life = r["close_ts"] - r["open_ts"]
            for t, bid, ask, mean, v, oi in r["candles"]:
                if v <= 0 or mean is None or bid is None or ask is None or ask > 12: continue   # longshot zone only
                n_cand += 1; p = float(mean) * 100; mid = (bid + ask) / 2
                agg["buyer-aggressed(>=mid)" if p >= mid else "seller-aggressed(<mid)"] += v
                vol_by_phase[f"life {int(10 * (t - r['open_ts']) / life) * 10:2d}-{int(10 * (t - r['open_ts']) / life) * 10 + 10}%"] += v
        tot = sum(agg.values())
        if tot:
            print(f"  flow {s:10s} longshot(ask<=12c) traded candles={n_cand} volume={tot:.0f}: " + ", ".join(f"{k}={100*v/tot:.0f}%" for k, v in agg.items())
                  + " | volume by life-phase: " + ", ".join(f"{k}:{100*v/tot:.0f}%" for k, v in sorted(vol_by_phase.items())))


def onetouch(fracs):
    recs = H.load("onetouch")
    # survivorship check: July markets that settled YES before the retention edge are absent by construction
    by_month = collections.defaultdict(collections.Counter)
    for r in recs: by_month[str(H.event_date(r["event_ticker"]))][r["result"]] += 1
    print("cache by month (result counts):", {k: dict(v) for k, v in sorted(by_month.items())})
    early = [r for r in recs if r["result"] == "yes"]
    print(f"YES markets: {len(early)}; earliest YES close: {min(dt.datetime.fromtimestamp(r['close_ts'], dt.timezone.utc) for r in early) if early else None}")
    for frac in fracs:
        for days in (None, 3, 10):
            rows = fade_rows(recs, frac, days=days)
            f = [x for x in rows if x["side"] == "fade"]; v = [x for x in rows if x["side"] == "fav"]
            for lab, sub in (("FADE", f), ("FAV", v)):
                if not sub: continue
                m, sd, t = tstat(list(by_key(sub, "event", "taker").values()))
                mm, sdm, tm = tstat(list(by_key(sub, "event", "maker").values()))
                bym = collections.defaultdict(list)
                for x in sub: bym[x["date"][:7]].append(x["taker"])
                print(f"  frac={frac} days={days} {lab:4s} n={len(sub):3d} events={len({x['event'] for x in sub}):2d} win%={100*st.mean(x['won'] for x in sub):5.1f} "
                      f"taker c/ct={st.mean(x['taker'] for x in sub):6.2f} (t={t:5.2f}) maker c/ct={st.mean(x['maker'] for x in sub):6.2f} (t={tm:5.2f}) | by month c/ct: "
                      + ", ".join(f"{k}:{st.mean(vv):6.1f}(n={len(vv)})" for k, vv in sorted(bym.items())))


def index(mults):
    recs = H.load("index")
    refs = {"KXINX": ("^GSPC", "^VIX"), "KXNASDAQ100": ("^NDX", "^VXN")}
    px = {s: H.yahoo_daily(s) for pair in refs.values() for s in pair}
    kinds = collections.Counter((r["series"], r["strike_type"]) for r in recs)
    print("strike types:", dict(kinds), "| markets with volume==0:", sum(1 for r in recs if r["volume"] == 0), "/", len(recs))
    for mult in mults:
      for entry_hh in (13, 14):   # 13:45Z as the harness (-> 13:00Z candle, pre-open) vs first post-open candle 14:00Z
        for series, (spot, vol) in refs.items():
            out = {"harness(P>floor)": [], "correct(strike_type)": []}
            q_ts = collections.Counter()
            for r in recs:
                if r["series"] != series: continue
                day = H.event_date(r["event_ticker"])
                if day is None or str(day) not in px[spot] or str(day) not in px[vol]: continue
                S, close = px[spot][str(day)]; V, _ = px[vol][str(day)]
                sig = V / 100 / math.sqrt(252) * mult
                P = lambda K: H.ncdf(math.log(S / K) / sig - 0.5 * sig)   # P(close > K)
                fl, cp = r.get("floor"), r.get("cap")
                fair_h = 100 * P(float(fl)) if fl is not None else None
                if r["strike_type"] == "between": fair_c = 100 * (P(float(fl)) - P(float(cp)))
                elif r["strike_type"] == "greater": fair_c = 100 * P(float(fl))
                elif r["strike_type"] == "less": fair_c = 100 * (1 - P(float(cp)))
                else: fair_c = None
                tgt = int(dt.datetime.combine(day, dt.time(entry_hh, 45), dt.timezone.utc).timestamp())
                q = None
                for t, bid, ask, *_ in r["candles"]:
                    if t > tgt: break
                    if bid is not None and ask is not None and 0 <= bid < ask <= 100: q = (bid, ask, t)
                if q is None or q[1] - q[0] > 10: continue
                bid, ask, t = q; yes = r["result"] == "yes"
                q_ts[dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H:%M")] += 1
                for lab, fair in (("harness(P>floor)", fair_h), ("correct(strike_type)", fair_c)):
                    if fair is None: continue
                    if fair - ask > 5: e, won, side = ask, yes, "yes"
                    elif bid - fair > 5: e, won, side = 100 - bid, not yes, "no"
                    else: continue
                    out[lab].append({"date": str(day), "taker": ((100 - e) if won else -e) - H.fee(e, 0.07), "won": won, "side": side, "vol": r["volume"], "stype": r["strike_type"]})
            if not any(out.values()): continue
            print(f"\n=== index-fair {series} sigma_mult={mult} entry<={entry_hh}:45Z | quote candle end-times used (top3): {q_ts.most_common(3)} ===")
            for lab, rows in out.items():
                if not rows: print(f"  {lab}: no trades"); continue
                m, sd, t = tstat(list(by_key(rows, "date", "taker").values()))
                print(f"  {lab:22s} trades={len(rows):3d} days={len({x['date'] for x in rows}):2d} yes/no={sum(x['side']=='yes' for x in rows)}/{sum(x['side']=='no' for x in rows)} "
                      f"win%={100*st.mean(x['won'] for x in rows):5.1f} taker c/ct={st.mean(x['taker'] for x in rows):6.2f} per-day mean={m:6.1f} t={t:5.2f} "
                      f"| by strike_type: {dict(collections.Counter(x['stype'] for x in rows))} | traded strikes with vol==0: {sum(1 for x in rows if x['vol']==0)}")


if __name__ == "__main__":
    g, args = sys.argv[1], [float(a) for a in sys.argv[2:]]
    {"commodities": commodities, "onetouch": onetouch, "index": index}[g](args)
