"""AIFS-ENS / NBM isolation gate for Miami daily highs (pre-reg:
docs/research/md/2026-12-01-aifs-nbm-isolation-prereg.md). Read-only.

    flock /tmp/claude-1000/heavy_analysis.lock uv run python scripts/analysis/aifs_nbm_isolation.py
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import timedelta

import numpy as np
from scipy.optimize import minimize

from weather_markets.db import get_connection
from weather_markets.emos import crps_gaussian, fit_emos, gaussian_to_bracket_probs
from weather_markets.evaluation import contract_resolved_yes, kalshi_equivalent_bracket
from weather_markets.expansion.catalog import fee_cents

ST, TZ, SERIES = "KMIA", "America/New_York", "KXHIGHMIA"
WINDOW, MIN_TRAIN, THRESH, T_CRIT = 45, 30, 0.10, 2.64
MODELS = ["gefs", "ifs", "aifs_ens", "nbm"]
CONFIGS = {  # name -> (models, weighting)
    "B0 combined": (["gefs", "ifs"], "flat"),
    "B1 gi_mw": (["gefs", "ifs"], "model"),
    "C1 cae_mw": (["gefs", "ifs", "aifs_ens"], "model"),
    "C2 cae_flat": (["gefs", "ifs", "aifs_ens"], "flat"),
    "C3 cnbm_flat": (["gefs", "ifs", "nbm"], "flat"),
    "C4 cnbm_mw": (["gefs", "ifs", "nbm"], "model"),
    "C5 aifs_ens": (["aifs_ens"], "flat"),
    "C6 nbm": (["nbm"], "flat"),
}


def q(conn, sql, args=()):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def load(conn):
    highs = defaultdict(lambda: defaultdict(list))  # model -> date -> [member highs]
    for m, d, hi in q(conn, """
        SELECT model, (init_time AT TIME ZONE 'UTC')::date d, MAX(tmax_f)
        FROM forecasts WHERE station_id=%s AND model=ANY(%s)
          AND init_time >= '2025-07-01' AND EXTRACT(hour FROM init_time AT TIME ZONE 'UTC')=0
          AND (valid_time AT TIME ZONE %s)::date = (init_time AT TIME ZONE 'UTC')::date
          AND tmax_f IS NOT NULL
        GROUP BY model, d, member_id""", (ST, MODELS, TZ)):
        highs[m][d].append(float(hi))
    obs = {d: float(h) for d, h in q(conn,
        "SELECT date, high_temp_f FROM observations WHERE station_id=%s AND high_temp_f IS NOT NULL", (ST,))}
    contracts = defaultdict(list)
    for td, tk, bt, lo, hi, plat in q(conn, """
        SELECT target_date, ticker, bracket_type, strike_low, strike_high, platform
        FROM contracts WHERE station_id=%s AND series=%s""", (ST, SERIES)):
        contracts[td].append({"ticker": tk, "bracket_type": bt, "strike_low": lo,
                              "strike_high": hi, "platform": plat})
    prices = {}
    for tk, td, b, a in q(conn, """
        SELECT DISTINCT ON (p.ticker) p.ticker, c.target_date, p.yes_bid, p.yes_ask
        FROM prices p JOIN contracts c ON c.ticker=p.ticker
        WHERE c.series=%s AND c.target_date >= '2025-07-01'
          AND p.snapshot_at <= (c.target_date + time '15:30') AT TIME ZONE 'UTC'
          AND p.snapshot_at >= (c.target_date + time '13:30') AT TIME ZONE 'UTC'
        ORDER BY p.ticker, p.snapshot_at DESC""", (SERIES,)):
        if b is not None and a is not None:
            prices[tk] = (int(b), int(a))
    return highs, obs, contracts, prices


def inputs(highs, models, weighting, d):
    lists = [highs[m][d] for m in models]
    vals = [statistics.mean(v) for v in lists] if weighting == "model" else [x for v in lists for x in v]
    return statistics.mean(vals), statistics.stdev(vals)


def logit(p):
    p = np.clip(p, 1e-3, 1 - 1e-3)
    return np.log(p / (1 - p))


def beta_fit(pm, pk, y):
    X = np.column_stack([np.ones(len(y)), logit(np.array(pm)), logit(np.array(pk))])
    y = np.array(y)
    nll = lambda w: np.sum(np.logaddexp(0, X @ w) - y * (X @ w))
    return minimize(nll, np.zeros(3), method="BFGS").x


def sharpe(daily):
    pn = [v for _, v in sorted(daily.items())]
    if len(pn) < 3 or statistics.stdev(pn) == 0:
        return float("nan")
    ds = sorted(daily)
    yrs = (ds[-1] - ds[0]).days / 365.25
    return statistics.mean(pn) / statistics.stdev(pn) * math.sqrt(len(pn) / yrs)


def tstat(x):
    x = np.asarray(x, float)
    return x.mean() / (x.std(ddof=1) / math.sqrt(len(x))) if x.std(ddof=1) > 0 else float("nan")


def main():
    conn = get_connection()
    try:
        highs, obs, contracts, prices = load(conn)
    finally:
        conn.close()
    common = sorted(d for d in obs if all(len(highs[m].get(d, [])) >= 1 for m in MODELS)
                    and len(highs["gefs"][d]) >= 2 and len(highs["ifs"][d]) >= 2)
    print(f"common dates {len(common)}: {common[0]} .. {common[-1]}; member counts "
          + str({m: statistics.median(len(highs[m][d]) for d in common) for m in MODELS}))
    cset = set(common)

    # walk-forward EMOS predictions per config
    preds, fails = {}, {}
    for name, (models, w) in CONFIGS.items():
        x = {d: inputs(highs, models, w, d) for d in common}
        out = {}
        for d in common:
            tr = [t for t in (d - timedelta(days=k) for k in range(1, WINDOW + 1)) if t in cset]
            if len(tr) < MIN_TRAIN:
                continue
            try:  # same as the P1 harness: an unfittable day is skipped (and so drops from eval for all configs)
                p = fit_emos([x[t][0] for t in tr], [x[t][1] for t in tr], [obs[t] for t in tr])
            except RuntimeError:
                fails[name] = fails.get(name, 0) + 1
                continue
            mu, var = p["a"] + p["b"] * x[d][0], p["c"] + p["d"] * x[d][1] ** 2
            if var > 0:
                out[d] = (mu, math.sqrt(var))
        preds[name] = out
    evald = sorted(d for d in common if all(d in preds[n] for n in CONFIGS)
                   and any(c["ticker"] in prices for c in contracts.get(d, [])))
    half = evald[len(evald) // 2]
    print(f"EMOS fit failures (day skipped): {fails}")
    print(f"evaluation days {len(evald)}: {evald[0]} .. {evald[-1]} (2nd half from {half})")

    res = {}
    for name in CONFIGS:
        trades, daily, crps, bm, bk, pm, pk, ys = [], defaultdict(int), [], [], [], [], [], []
        for d in evald:
            mu, sd = preds[name][d]
            crps.append(crps_gaussian(mu, sd, obs[d]))
            probs = gaussian_to_bracket_probs(mu, sd, contracts[d])
            for c in contracts[d]:
                if c["ticker"] not in prices:
                    continue
                b, a = prices[c["ticker"]]
                mid = (b + a) / 200
                yes = bool(contract_resolved_yes(int(round(obs[d])), kalshi_equivalent_bracket(
                    c["platform"], c["bracket_type"], c["strike_low"], c["strike_high"])))
                p = probs[c["ticker"]]
                bm.append((p - yes) ** 2); bk.append((mid - yes) ** 2)
                pm.append(p); pk.append(mid); ys.append(int(yes))
                edge = p - mid
                if abs(edge) < THRESH:
                    continue
                entry = a if edge > 0 else 100 - b
                if not 0 < entry < 100:
                    continue
                won = yes if edge > 0 else not yes
                net = (100 - entry if won else -entry) - fee_cents(entry, "kalshi", maker=False)
                trades.append((d, net)); daily[d] += net
        beta = beta_fit(pm, pk, ys)
        res[name] = dict(trades=trades, daily=daily, crps=float(np.mean(crps)),
                         brier_m=float(np.mean(bm)), brier_k=float(np.mean(bk)), beta=beta)

    def cpt(tr):
        return sum(n for _, n in tr) / len(tr) if tr else float("nan")

    def vs(name, base):
        r, b = res[name], res[base]
        diff = [r["daily"].get(d, 0) - b["daily"].get(d, 0) for d in evald]
        halves = [cpt([t for t in r["trades"] if (t[0] < half) == h]) -
                  cpt([t for t in b["trades"] if (t[0] < half) == h]) for h in (True, False)]
        return cpt(r["trades"]) - cpt(b["trades"]), tstat(diff), halves

    print(f"\n{'config':<14}{'n':>5}{'days':>5}{'c/tr':>7}{'win%':>6}{'tot$':>8}{'Sharpe':>7}"
          f"{'CRPS':>7}{'BrM':>7}{'BrK':>7}{'b_mod':>7}{'b_mkt':>7}"
          f"{'dB0':>7}{'tB0':>6}{'h1':>6}{'h2':>6}{'dB1':>7}{'tB1':>6}")
    verdicts = {}
    for name in CONFIGS:
        r = res[name]
        tr = r["trades"]
        win = 100 * sum(1 for _, n in tr if n > 0) / len(tr) if tr else 0
        sh = sharpe(r["daily"])
        d0, t0, (h1, h2) = vs(name, "B0 combined")
        d1, t1, _ = vs(name, "B1 gi_mw")
        print(f"{name:<14}{len(tr):>5}{len(r['daily']):>5}{cpt(tr):>7.2f}{win:>6.1f}"
              f"{sum(n for _, n in tr)/100:>8.2f}{sh:>7.2f}{r['crps']:>7.3f}{r['brier_m']:>7.4f}"
              f"{r['brier_k']:>7.4f}{r['beta'][1]:>7.2f}{r['beta'][2]:>7.2f}"
              f"{d0:>7.2f}{t0:>6.2f}{h1:>6.2f}{h2:>6.2f}{d1:>7.2f}{t1:>6.2f}")
        if name.startswith("C"):
            mw = CONFIGS[name][1] == "model"
            pts = (d0 >= 2 and sh >= 2.5 and r["crps"] < res["B0 combined"]["crps"]
                   and h1 > 0 and h2 > 0 and (not mw or d1 >= 2))
            ts = t0 >= T_CRIT and (not mw or t1 >= T_CRIT)
            verdicts[name] = "PASS" if pts and ts else ("POINT-ONLY" if pts else "fail")
    print("\nper-candidate:", verdicts)
    v = ("PASS" if "PASS" in verdicts.values() else
         "INCONCLUSIVE" if "POINT-ONLY" in verdicts.values() else "FAIL")
    print("VERDICT:", v)


if __name__ == "__main__":
    main()
