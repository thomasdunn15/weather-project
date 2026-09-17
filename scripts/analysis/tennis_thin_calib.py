"""#1 thin-tier tennis singles calibration — docs/research/tipster_and_thin_tier_preregistration.md.

    uv run python scripts/analysis/tennis_thin_calib.py feasibility   # prices only; writes thin_usable.json
    uv run python scripts/analysis/tennis_thin_calib.py power 200     # prices only; simulated outcomes
    uv run python scripts/analysis/tennis_thin_calib.py run           # READS OUTCOMES: fit, rule, gate, capacity
    uv run python scripts/analysis/tennis_thin_calib.py selftest

Neither `feasibility` nor `power` reads a real outcome value (feasibility only checks that a result
is yes/no so void markets can be counted).
"""
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

UTC = timezone.utc
D = Path.home() / "tennis-gate" / "data"
T_START = datetime(2026, 9, 17, 1, 51, 51, tzinfo=UTC)
CONFIRM = ["KXITFMATCH", "KXITFWMATCH", "KXWTACHALLENGERMATCH"]
MAX_SPREAD, MAX_DIST, MAX_STALE_H = 0.10, 0.45, 6
MIN_EVENTS, MIN_TRADES, BOOT, C = 300, 100, 2000, 100
BETAS = [1.0, 1.1, 1.2, 1.3, 1.4]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def detect_start(candles):
    """Index of the first OI-acceleration candle (tennis-gate thresholds), or None = failure (dropped)."""
    rows = sorted(candles, key=lambda c: c.get("end_period_ts") or 0)
    oi = [_f(c.get("open_interest_fp") or c.get("open_interest")) or 0.0 for c in rows]
    if len(rows) < 4:
        return rows, None
    deltas = [max(oi[i] - oi[i - 1], 0.0) for i in range(1, len(rows))]
    quiet = sorted(deltas)[: max(3, len(deltas) // 2)]
    base = sum(quiet) / len(quiet) if quiet else 0.0
    thresh = max(10.0 * base, 500.0)
    return rows, next((i for i, d in enumerate(deltas, start=1) if d > thresh), None)


def prematch_quote(candles):
    """-> dict(mid, ask, spread, stale_h) from the candle just before the detected start, or a failure reason."""
    rows, infl = detect_start(candles)
    if infl is None:
        return "no_start"
    q = rows[infl - 1]
    bid, ask = _f((q.get("yes_bid") or {}).get("close_dollars")), _f((q.get("yes_ask") or {}).get("close_dollars"))
    if bid is None or ask is None or bid <= 0 or ask >= 1 or ask <= bid:
        return "one_sided"
    mid, spread = (bid + ask) / 2, ask - bid
    if spread > MAX_SPREAD:
        return "wide"
    if abs(mid - 0.5) > MAX_DIST:
        return "placeholder"
    stale_h = (rows[infl]["end_period_ts"] - q["end_period_ts"]) / 3600
    if stale_h > MAX_STALE_H:
        return "stale"
    return {"mid": mid, "ask": ask, "spread": spread, "stale_h": stale_h}


def selection_events():
    """Events the user bet on before T_start (singles and combo legs) — excluded from #1."""
    from weather_markets.kalshi_api import KalshiClient
    c, events, cur = KalshiClient(), set(), None
    while True:
        d = c._request("GET", "/portfolio/orders", params={"limit": 200, "min_ts": 1788220800,  # 2026-09-01
                                                           "max_ts": int(T_START.timestamp()), **({"cursor": cur} if cur else {})})
        for o in d.get("orders", []):
            if o["ticker"].startswith("KXHIGH"):
                continue
            m = c.get_market(o["ticker"])["market"]
            events.add(m.get("event_ticker"))
            events.update(leg.get("event_ticker") for leg in (m.get("mve_selected_legs") or []))
        cur = d.get("cursor")
        if not cur or not d.get("orders"):
            break
    return events


def feasibility():
    ms = json.loads((D / "thin_markets.json").read_text())
    fetched = datetime.fromtimestamp((D / "thin_markets.json").stat().st_mtime, UTC)
    excluded = selection_events()
    usable, report = [], {}
    for s in CONFIRM:
        cnt = defaultdict(int)
        spreads, stale, events = [], [], set()
        for m in (x for x in ms if x["series"] == s):
            cnt["settled"] += 1
            if m.get("result") not in ("yes", "no"):
                cnt["void_or_scalar"] += 1
                continue
            close = datetime.fromisoformat(m["close"].replace("Z", "+00:00")) if m.get("close") else None
            if close is None or close > fetched - timedelta(hours=24):
                cnt["closed_lt_24h"] += 1
                continue
            if m.get("event") in excluded:
                cnt["selection_excluded"] += 1
                continue
            f = D / "candles" / f"{m['ticker']}.json"
            q = prematch_quote(json.loads(f.read_text())) if f.exists() else "no_candles"
            cnt["eligible"] += 1
            if isinstance(q, str):
                cnt[q] += 1
                continue
            cnt["usable_legs"] += 1
            spreads.append(q["spread"])
            stale.append(q["stale_h"])
            events.add(m["event"])
            usable.append({**q, "ticker": m["ticker"], "series": s, "event": m["event"], "close": m["close"],
                           "result": m["result"]})
        detected = cnt["eligible"] - cnt["no_start"] - cnt["no_candles"]
        report[s] = {**cnt, "usable_events": len(events), "feasible": len(events) >= MIN_EVENTS,
                     "start_detection_rate": round(detected / max(1, cnt["eligible"]), 3),
                     "spread_q10_50_90": [round(float(x), 3) for x in np.quantile(spreads, [.1, .5, .9])] if spreads else None,
                     "stale_hours_q50_90": [round(float(x), 1) for x in np.quantile(stale, [.5, .9])] if stale else None}
        print(s, json.dumps(report[s]), flush=True)
    keep = {s for s, r in report.items() if r["feasible"]}
    (D / "thin_usable.json").write_text(json.dumps([u for u in usable if u["series"] in keep]))
    (D / "thin_feasibility.json").write_text(json.dumps({"report": report, "selection_events_excluded": len(excluded)}, indent=2))
    print("feasible series:", sorted(keep), "| selection-period events excluded:", len(excluded))


# ---------------- pinned fit / rule / gate (shared by power and the real run) ----------------
def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_logistic(x, y, iters=25):
    """Newton-IRLS for y ~ a + b*x."""
    X = np.column_stack([np.ones_like(x), x])
    th = np.array([0.0, 1.0])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ th)))
        W = p * (1 - p)
        H = X.T @ (X * W[:, None]) + 1e-9 * np.eye(2)
        step = np.linalg.solve(H, X.T @ (y - p))
        th += step
        if np.abs(step).max() < 1e-10:
            break
    return th


def fee_pc(ask):
    """Per-contract fee for a C-contract order: ceil(0.07*C*P(1-P) to the cent) / C, dollars."""
    return np.ceil(0.07 * C * ask * (1 - ask) * 100 - 1e-9) / 100 / C


def gate(mid, ask, y, event_idx, is_test, seed=0):
    """Pinned rule: fit on non-test legs, buy YES at ask in test where phat - ask - fee > 0."""
    a, b = fit_logistic(logit(mid[~is_test]), y[~is_test])
    phat = 1 / (1 + np.exp(-(a + b * logit(mid))))
    trade = is_test & (phat - ask - fee_pc(ask) > 0)
    n = int(trade.sum())
    out = {"alpha": float(a), "beta": float(b), "trades": n, "pass": False}
    if n == 0:
        return out
    pnl = (y - ask - fee_pc(ask))[trade]
    ev = event_idx[trade]
    uniq, inv = np.unique(ev, return_inverse=True)
    sums, cnts = np.bincount(inv, weights=pnl), np.bincount(inv).astype(float)
    idx = np.random.default_rng(seed).integers(0, len(uniq), size=(BOOT, len(uniq)))
    boots = sums[idx].sum(1) / cnts[idx].sum(1)
    lo = float(np.quantile(boots, 0.025, method="nearest"))
    out.update(mean_pnl_pc=float(pnl.mean()), ci_lower=lo, pass_=None)
    out["pass"] = bool(lo > 0 and n >= MIN_TRADES)
    del out["pass_"]
    return out


def design(legs):
    """Arrays sorted into fit/test by close-date order of EVENTS (first half fit)."""
    ev_close = {}
    for l in legs:
        ev_close[l["event"]] = min(ev_close.get(l["event"], l["close"]), l["close"])
    order = sorted(ev_close, key=lambda e: ev_close[e])
    test_events = set(order[len(order) // 2:])
    ev_id = {e: i for i, e in enumerate(order)}
    return (np.array([l["mid"] for l in legs]), np.array([l["ask"] for l in legs]),
            np.array([l["spread"] for l in legs]), np.array([ev_id[l["event"]] for l in legs]),
            np.array([l["event"] in test_events for l in legs]), [l["ticker"] for l in legs])


def simulate(mid, spread, event_idx, tickers, beta, rng):
    """Truth p* = observed mid; outcome ~ Bernoulli(sigmoid(beta*logit p*)), complementary within an event;
    observed mid re-noised within the leg's real spread; execution at noisy mid + half the real spread."""
    ref = {}
    for i, e in enumerate(event_idx):  # reference leg per event = lowest ticker
        if e not in ref or tickers[i] < tickers[ref[e]]:
            ref[e] = i
    y = np.empty(len(mid))
    ev_out = {e: rng.random() < 1 / (1 + math.exp(-beta * float(logit(mid[i])))) for e, i in ref.items()}
    for i, e in enumerate(event_idx):
        won_ref = ev_out[e]
        y[i] = float(won_ref if i == ref[e] else (not won_ref))
    noisy = np.clip(mid + rng.uniform(-0.5, 0.5, len(mid)) * spread, 0.01, 0.99)
    return noisy, np.clip(noisy + spread / 2, 0.02, 0.99), y


def power(reps):
    legs = json.loads((D / "thin_usable.json").read_text())
    mid, ask, spread, ev, is_test, tickers = design(legs)
    print(f"legs {len(legs):,} | events {len(set(ev.tolist())):,} | test legs {int(is_test.sum()):,}", flush=True)
    rng, res = np.random.default_rng(20260917), {}
    for beta in BETAS:
        passes, enough, ci_pos, betas_hat, trades = 0, 0, 0, [], []
        for r in range(reps):
            m2, a2, y = simulate(mid, spread, ev, tickers, beta, rng)
            g = gate(m2, a2, y, ev, is_test, seed=r)
            passes += g["pass"]
            enough += g["trades"] >= MIN_TRADES
            ci_pos += g.get("ci_lower", -1) > 0
            betas_hat.append(g["beta"])
            trades.append(g["trades"])
        res[str(beta)] = {"gate": passes, "trades_ge_100": enough, "ci_lower_gt_0": ci_pos, "reps": reps,
                          "beta_hat_median": float(np.median(betas_hat)), "trades_median": int(np.median(trades))}
        print(f"beta={beta}: gate {passes}/{reps} | >=100 trades {enough}/{reps} | CI>0 {ci_pos}/{reps} | "
              f"beta_hat~{np.median(betas_hat):.3f} trades~{int(np.median(trades))}", flush=True)
    (D / "thin_power.json").write_text(json.dumps({"reps": reps, "result": res}, indent=2))


def beta_ci(mid, y, event_idx, is_test, seed=0):
    """Event-cluster bootstrap (BOOT) of the pooled logistic fit on the FIT half -> 95% percentile CI of beta."""
    fit = np.where(~is_test)[0]
    by_ev = defaultdict(list)
    for i in fit:
        by_ev[event_idx[i]].append(i)
    groups = [np.array(v) for v in by_ev.values()]
    rng = np.random.default_rng(seed)
    x, betas = logit(mid), []
    for _ in range(BOOT):
        idx = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
        betas.append(fit_logistic(x[idx], y[idx])[1])
    return [float(q) for q in np.quantile(betas, [0.025, 0.975])]


def label(passed, ci):
    if passed:
        return "PASS"
    if ci[0] > 1.0:
        return "calibration bias detected; not profitable under the pinned rule at this n"
    return "no evidence of bias >= 1.3 at 80% power; underpowered below"


def live_capacity(lo, hi):
    """Median top-of-book YES ask size among open markets whose best ask is in [lo, hi]."""
    from weather_markets.kalshi_api import KalshiClient
    c, sizes = KalshiClient(), []
    for s in CONFIRM:
        cur = None
        while True:
            d = c._request("GET", "/markets", params={"series_ticker": s, "status": "open", "limit": 1000,
                                                      **({"cursor": cur} if cur else {})})
            for m in d.get("markets", []):
                book = c._request("GET", f"/markets/{m['ticker']}/orderbook").get("orderbook_fp") or {}
                no = [(float(p), float(q)) for p, q in book.get("no_dollars") or []]
                if not no:
                    continue
                best_no, size = max(no)
                if lo <= 1 - best_no <= hi:
                    sizes.append(size)
            cur = d.get("cursor")
            if not cur or not d.get("markets"):
                break
    return (float(np.median(sizes)) if sizes else 0.0), len(sizes)


def run():
    legs = json.loads((D / "thin_usable.json").read_text())
    mid, ask, spread, ev, is_test, tickers = design(legs)
    y = np.array([1.0 if l["result"] == "yes" else 0.0 for l in legs])  # first read of real outcomes
    g = gate(mid, ask, y, ev, is_test, seed=0)
    ci = beta_ci(mid, y, ev, is_test)
    a, b = g["alpha"], g["beta"]
    phat = 1 / (1 + np.exp(-(a + b * logit(mid))))
    trade = is_test & (phat - ask - fee_pc(ask) > 0)
    out = {"legs": len(legs), "test_legs": int(is_test.sum()), **g, "beta_ci95_fit_half": ci}
    if trade.any():
        lo, hi = (float(q) for q in np.quantile(ask[trade], [0.1, 0.9]))
        med, n_live = live_capacity(lo, hi)
        out["capacity"] = {"ask_region_q10_q90": [lo, hi], "live_median_ask_size": med, "live_markets": n_live,
                           "pass": med >= C}
        out["gate_with_capacity"] = bool(g["pass"] and med >= C)
    else:
        out["gate_with_capacity"] = False
    out["label"] = label(out["gate_with_capacity"], ci)
    # REPORTED only: per-series fit and test-half P&L of the pooled rule
    series = np.array([l["series"] for l in legs])
    out["by_series_reported"] = {}
    for sname in CONFIRM:
        m = series == sname
        t = trade & m
        out["by_series_reported"][sname] = {
            "beta_fit_half": float(fit_logistic(logit(mid[m & ~is_test]), y[m & ~is_test])[1]) if (m & ~is_test).sum() > 50 else None,
            "trades": int(t.sum()),
            "mean_pnl_pc": float((y - ask - fee_pc(ask))[t].mean()) if t.any() else None}
    (D / "thin_result.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


def selftest():
    # start detection: flat OI then a jump -> index of the jump; no jump -> None
    mk = lambda oi, t: {"end_period_ts": t, "open_interest_fp": str(oi),
                        "yes_bid": {"close_dollars": "0.60"}, "yes_ask": {"close_dollars": "0.62"}}
    c = [mk(100 + i, 3600 * i) for i in range(8)] + [mk(5000, 3600 * 8)]
    assert detect_start(c)[1] == 8 and detect_start(c[:8])[1] is None
    q = prematch_quote(c)
    assert abs(q["mid"] - 0.61) < 1e-12 and abs(q["spread"] - 0.02) < 1e-12 and q["stale_h"] == 1
    # fee: 100 contracts at 50c -> $1.75 -> 1.75c per contract; at 2c -> 0.1372 -> $0.14
    assert abs(fee_pc(np.array(0.5)) - 0.0175) < 1e-12 and abs(fee_pc(np.array(0.02)) - 0.0014) < 1e-12
    # logistic recovers beta on synthetic data
    rng = np.random.default_rng(0)
    p = rng.uniform(0.1, 0.9, 50_000)
    y = (rng.random(50_000) < 1 / (1 + np.exp(-1.3 * logit(p)))).astype(float)
    a, b = fit_logistic(logit(p), y)
    assert abs(b - 1.3) < 0.05 and abs(a) < 0.05, (a, b)
    assert label(True, [0.9, 1.1]) == "PASS"
    assert label(False, [1.05, 1.3]).startswith("calibration bias detected")
    assert label(False, [0.95, 1.2]).startswith("no evidence")
    print("thin calib selftest OK")


if __name__ == "__main__":
    cmd = sys.argv[1:]
    if cmd == ["feasibility"]:
        feasibility()
    elif len(cmd) == 2 and cmd[0] == "power":
        power(int(cmd[1]))
    elif cmd == ["run"]:
        run()
    elif cmd == ["selftest"]:
        selftest()
    else:
        sys.exit(__doc__)
