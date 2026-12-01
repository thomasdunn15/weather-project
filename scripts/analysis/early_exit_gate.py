"""Early-exit GATE for Miami daily highs (pre-reg: docs/research/md/2026-12-01-early-exit-prereg.md).
Read-only: no orders, no DB writes.

    flock /tmp/claude-1000/heavy_analysis.lock uv run python scripts/analysis/early_exit_gate.py
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import timedelta

import numpy as np

from weather_markets.db import get_connection
from weather_markets.emos import fit_emos, gaussian_to_bracket_probs
from weather_markets.evaluation import contract_resolved_yes, kalshi_equivalent_bracket
from weather_markets.expansion.catalog import fee_cents

ST, TZ, SERIES = "KMIA", "America/New_York", "KXHIGHMIA"
WINDOW, MIN_TRAIN, T_CRIT, MIN_DIFF = 45, 30, 2.39, 1.5
THRESHOLDS = [0.05, 0.075, 0.10]
RULES = (["HOLD"] + [f"TP{x}" for x in (5, 10, 15, 20, 30)] + [f"SL{y}" for y in (10, 20, 30, 40)]
         + [f"TIME{h}" for h in (17, 19, 21, 23)] + [f"EDGE{k}" for k in (0, 5, 10)])


def fee(p):
    return fee_cents(int(round(p)), "kalshi", maker=False)


def q(conn, sql, args=()):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def load(conn):
    highs = defaultdict(lambda: defaultdict(list))
    for m, d, hi in q(conn, """
        SELECT model, (init_time AT TIME ZONE 'UTC')::date d, MAX(tmax_f)
        FROM forecasts WHERE station_id=%s AND model=ANY(%s)
          AND init_time >= '2025-07-01' AND EXTRACT(hour FROM init_time AT TIME ZONE 'UTC')=0
          AND (valid_time AT TIME ZONE %s)::date = (init_time AT TIME ZONE 'UTC')::date
          AND tmax_f IS NOT NULL
        GROUP BY model, d, member_id""", (ST, ["gefs", "ifs"], TZ)):
        highs[m][d].append(float(hi))
    obs = {d: float(h) for d, h in q(conn,
        "SELECT date, high_temp_f FROM observations WHERE station_id=%s AND high_temp_f IS NOT NULL", (ST,))}
    contracts = defaultdict(list)
    for td, tk, bt, lo, hi, plat in q(conn, """
        SELECT target_date, ticker, bracket_type, strike_low, strike_high, platform
        FROM contracts WHERE station_id=%s AND series=%s AND target_date >= '2026-06-10'""", (ST, SERIES)):
        contracts[td].append({"ticker": tk, "bracket_type": bt, "strike_low": lo,
                              "strike_high": hi, "platform": plat})
    # entry book: last snapshot in [15:00,15:30]Z of target date; best bid per side
    entry = {}
    for tk, ts, yb, nb in q(conn, """
        WITH last AS (
          SELECT o.ticker, MAX(o.snapshot_at) ts FROM orderbook_snapshots o JOIN contracts c ON c.ticker=o.ticker
          WHERE c.series=%s AND c.target_date >= '2026-06-10'
            AND o.snapshot_at BETWEEN ((c.target_date + time '15:00') AT TIME ZONE 'UTC')
                                  AND ((c.target_date + time '15:30') AT TIME ZONE 'UTC')
          GROUP BY o.ticker)
        SELECT l.ticker, l.ts, MAX(price_cents) FILTER (WHERE side='yes'), MAX(price_cents) FILTER (WHERE side='no')
        FROM last l JOIN orderbook_snapshots o ON o.ticker=l.ticker AND o.snapshot_at=l.ts
        GROUP BY l.ticker, l.ts""", (SERIES,)):
        if yb is not None and nb is not None:
            entry[tk] = (ts, int(yb), 100 - int(nb))  # (ts, yes_bid, yes_ask)
    return highs, obs, contracts, entry


def paths(conn, trades):
    """ticker -> sorted [(ts, yes_bid, no_bid, yes_bid10, no_bid10)] after entry, ~14h window."""
    tks = [t["ticker"] for t in trades]
    t0s = [t["ts"] for t in trades]
    out = defaultdict(dict)
    for tk, ts, side, best, vw10 in q(conn, """
        WITH b AS (
          SELECT o.ticker, o.snapshot_at, o.side, o.price_cents, o.qty,
                 SUM(o.qty) OVER (PARTITION BY o.ticker, o.snapshot_at, o.side ORDER BY o.price_cents DESC) cum
          FROM orderbook_snapshots o JOIN unnest(%s::text[], %s::timestamptz[]) t(tk, ts0)
            ON o.ticker=t.tk AND o.snapshot_at > t.ts0 AND o.snapshot_at < t.ts0 + interval '14 hours')
        SELECT ticker, snapshot_at, side, MAX(price_cents),
               CASE WHEN SUM(qty) >= 10 THEN SUM(price_cents*LEAST(qty, GREATEST(0, 10-(cum-qty))))::float/10 END
        FROM b GROUP BY 1,2,3""", (tks, t0s)):
        r = out[tk].setdefault(ts, [None, None, None, None])
        i = 0 if side == "yes" else 1
        r[i], r[i + 2] = best, vw10
    return {tk: sorted((ts, *v) for ts, v in d.items()) for tk, d in out.items()}


def simulate(t, path, rule, depth10=False):
    """Net cents for 1 contract under `rule`; exits cross at the position-side bid with taker fee."""
    e, yes = t["entry"], t["yes"]
    hold = (100 if t["won"] else 0) - e - fee(e)
    if rule == "HOLD":
        return hold
    fair = 100 * (t["p"] if yes else 1 - t["p"])
    for ts, yb, nb, yb10, nb10 in path:
        bid = (yb10 if depth10 else yb) if yes else (nb10 if depth10 else nb)
        top = yb if yes else nb
        if bid is None or top is None:
            continue
        if rule.startswith("TP"):
            hit = top >= e + int(rule[2:])
        elif rule.startswith("SL"):
            hit = top <= e - int(rule[2:])
        elif rule.startswith("TIME"):
            h = int(rule[4:])
            hit = ts >= ts.replace(hour=h, minute=0, second=0, microsecond=0) or ts.hour < 12
        else:  # EDGE: position-side mid >= entry fair - k
            if yb is None or nb is None:
                continue
            ymid = (yb + 100 - nb) / 2
            hit = (ymid if yes else 100 - ymid) >= fair - int(rule[4:])
        if hit:
            return bid - e - fee(e) - fee(bid)
    return hold


def tstat(x):
    x = np.asarray(x, float)
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))


def sharpe(daily):
    if len(daily) < 3:
        return float("nan")
    ds = sorted(daily)
    pn = [daily[d] for d in ds]
    yrs = max((ds[-1] - ds[0]).days, 1) / 365.25
    sd = statistics.stdev(pn)
    return statistics.mean(pn) / sd * math.sqrt(len(pn) / yrs) if sd else float("nan")


def stats(trades, nets, base):
    """n, mean net c/tr, t(net, day-clustered), diff vs hold c/tr, t(diff, day-clustered), Sharpe."""
    dn, dd = defaultdict(float), defaultdict(float)
    for t, n, b in zip(trades, nets, base):
        dn[t["d"]] += n
        dd[t["d"]] += n - b
    n = len(trades)
    if not n:
        return dict(n=0, net=float("nan"), tnet=float("nan"), diff=float("nan"), tdiff=float("nan"), sh=float("nan"))
    return dict(n=n, net=sum(nets) / n, tnet=tstat(list(dn.values())),
                diff=(sum(nets) - sum(base)) / n, tdiff=tstat(list(dd.values())), sh=sharpe(dn))


def main():
    conn = get_connection()
    try:
        highs, obs, contracts, entry = load(conn)
        common = sorted(d for d in obs if len(highs["gefs"].get(d, [])) >= 2 and len(highs["ifs"].get(d, [])) >= 2)
        cset = set(common)
        x = {d: (statistics.mean(highs["gefs"][d] + highs["ifs"][d]),
                 statistics.stdev(highs["gefs"][d] + highs["ifs"][d])) for d in common}
        evald, trades = [], []
        for d in common:
            if d < __import__("datetime").date(2026, 6, 10) or not any(c["ticker"] in entry for c in contracts.get(d, [])):
                continue
            tr = [t for t in (d - timedelta(days=k) for k in range(1, WINDOW + 1)) if t in cset]
            if len(tr) < MIN_TRAIN:
                continue
            try:
                p = fit_emos([x[t][0] for t in tr], [x[t][1] for t in tr], [obs[t] for t in tr])
            except RuntimeError:
                continue
            mu, var = p["a"] + p["b"] * x[d][0], p["c"] + p["d"] * x[d][1] ** 2
            if var <= 0:
                continue
            evald.append(d)
            probs = gaussian_to_bracket_probs(mu, math.sqrt(var), contracts[d])
            for c in contracts[d]:
                if c["ticker"] not in entry:
                    continue
                ts, b, a = entry[c["ticker"]]
                if a <= b:
                    continue
                edge = probs[c["ticker"]] - (b + a) / 200
                if abs(edge) < min(THRESHOLDS):
                    continue
                e = a if edge > 0 else 100 - b
                if not 0 < e < 100:
                    continue
                ry = bool(contract_resolved_yes(int(round(obs[d])), kalshi_equivalent_bracket(
                    c["platform"], c["bracket_type"], c["strike_low"], c["strike_high"])))
                trades.append(dict(d=d, ticker=c["ticker"], ts=ts, p=probs[c["ticker"]], edge=abs(edge),
                                   yes=edge > 0, entry=e, won=ry if edge > 0 else not ry))
        P = paths(conn, trades)
    finally:
        conn.close()

    half = evald[len(evald) // 2]
    print(f"eval days {len(evald)}: {evald[0]}..{evald[-1]}; OOS from {half}; trades@0.05={len(trades)}; "
          f"with path {sum(1 for t in trades if P.get(t['ticker']))}; "
          f"median snaps/path {statistics.median(len(P.get(t['ticker'], [])) for t in trades)}")
    for t in trades:
        t["path"] = P.get(t["ticker"], [])
    nets = {r: [simulate(t, t["path"], r) for t in trades] for r in RULES}
    nets10 = {r: [simulate(t, t["path"], r, depth10=True) for t in trades] for r in RULES}
    exited = {r: sum(1 for a, b in zip(nets[r], nets["HOLD"]) if a != b) for r in RULES}

    verdicts = {}
    for th in THRESHOLDS:
        idx = [i for i, t in enumerate(trades) if t["edge"] >= th]
        res = {}
        for r in RULES:
            for nm, src in (("1x", nets), ("10x", nets10)):
                for part, keep in (("IS", lambda t: t["d"] < half), ("OOS", lambda t: t["d"] >= half)):
                    ii = [i for i in idx if keep(trades[i])]
                    res[(r, nm, part)] = stats([trades[i] for i in ii], [src[r][i] for i in ii],
                                               [nets["HOLD"][i] for i in ii])
        best = max(RULES, key=lambda r: res[(r, "1x", "IS")]["net"])
        print(f"\n=== threshold {th}: IS-selected rule = {best}")
        print(f"{'rule':<8}{'IS n':>6}{'IS c/tr':>8}{'IS dH':>7}{'OOS n':>6}{'OOS c/tr':>9}{'t net':>7}"
              f"{'dHold':>7}{'t dH':>7}{'Shp':>7}{'10x c/tr':>9}{'10x dH':>7}{'%exit':>6}")
        for r in RULES:
            a, o, o10 = res[(r, "1x", "IS")], res[(r, "1x", "OOS")], res[(r, "10x", "OOS")]
            pe = 100 * sum(1 for i in idx if nets[r][i] != nets["HOLD"][i]) / max(len(idx), 1)
            print(f"{r:<8}{a['n']:>6}{a['net']:>8.2f}{a['diff']:>7.2f}{o['n']:>6}{o['net']:>9.2f}{o['tnet']:>7.2f}"
                  f"{o['diff']:>7.2f}{o['tdiff']:>7.2f}{o['sh']:>7.2f}{o10['net']:>9.2f}{o10['diff']:>7.2f}{pe:>6.1f}")
        o = res[(best, "1x", "OOS")]
        pt = best != "HOLD" and o["diff"] >= MIN_DIFF and (th >= 0.10 or o["net"] > 0)
        ts = o["tdiff"] >= T_CRIT and (th >= 0.10 or o["tnet"] >= T_CRIT)
        verdicts[th] = "PASS" if pt and ts else ("INCONCLUSIVE" if pt else "FAIL")
        print(f"verdict@{th}: {verdicts[th]} (OOS dHold {o['diff']:.2f} t {o['tdiff']:.2f}; net {o['net']:.2f} t {o['tnet']:.2f})")

    # diagnostic: is holding better than exiting at hour h? split by position up/down vs entry
    print("\n=== diagnostic (thr 0.05 trades): mean settle_value - (bid - exit_fee) at first snapshot >= hour h")
    print(f"{'hourZ':>6}{'n':>5}{'all':>7}{'t':>6}{'n up':>6}{'up':>7}{'t':>6}{'n dn':>6}{'dn':>7}{'t':>6}")
    for h in (16, 17, 18, 19, 20, 21, 22, 23, 1, 3):
        al, up, dn = [], [], []
        for t in trades:
            for ts, yb, nb, *_ in t["path"]:
                hh = ts.hour if ts.hour >= 12 else ts.hour + 24
                if hh >= (h if h >= 12 else h + 24):
                    bid = yb if t["yes"] else nb
                    if bid is not None:
                        v = (100 if t["won"] else 0) - (bid - fee(bid))
                        al.append(v)
                        (up if bid > t["entry"] else dn if bid < t["entry"] else []).append(v)
                    break
        f = lambda v: (len(v), np.mean(v) if v else float("nan"), tstat(v))
        print(f"{h:>6}" + "".join(f"{n:>6}{m:>7.2f}{tt:>6.2f}" for n, m, tt in map(f, (al, up, dn))))
    print("\nVERDICTS:", verdicts)
    print("OVERALL:", "PASS" if "PASS" in verdicts.values() else
          "INCONCLUSIVE" if "INCONCLUSIVE" in verdicts.values() else "FAIL")


if __name__ == "__main__":
    main()
