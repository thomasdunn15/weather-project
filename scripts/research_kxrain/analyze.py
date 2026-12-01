"""KXRAIN gate — walk-forward evaluation per docs/research/md/2026-12-01-kxrain-gate-prereg.md.
Usage: uv run python scripts/research_kxrain/analyze.py"""
import json, re, sys
from datetime import datetime, timedelta, timezone
import numpy as np, pandas as pd
from scipy.optimize import minimize

sys.path.insert(0, "src")
from weather_markets.expansion.catalog import fee_cents
sys.path.insert(0, "scripts/research_kxrain")
D = "data_kxrain"
OFF = {"ABQ":-7,"ATL":-5,"AUS":-6,"BOS":-5,"ORD":-6,"CLE":-5,"CLL":-6,"CMH":-5,"DFW":-6,"DCA":-5,"DEN":-7,
       "DTW":-5,"EWR":-5,"HOU":-6,"IAH":-6,"IND":-5,"LAX":-8,"LEX":-5,"LAS":-8,"MIA":-5,"MKE":-6,"MSP":-6,
       "MSY":-6,"NYC":-5,"OKC":-6,"PHL":-5,"PHX":-7,"PIT":-5,"PVD":-5,"SAN":-8,"SAT":-6,"SDF":-5,"SEA":-8,
       "SFO":-8,"SGF":-6,"STL":-6,"TPA":-5,"TTN":-5,"DJT":-5}
MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless"]
OOS_START, OOS_END = pd.Timestamp("2026-09-01"), pd.Timestamp("2026-11-30")
THR = 0.05


def px(side):  # historical candles: plain keys; live: *_dollars
    v = side.get("close") if "close" in side else side.get("close_dollars")
    return None if v is None else round(float(v) * 100)


def build():
    ms = json.load(open(f"{D}/rain_markets.json"))["KXRAIN"]
    cs = json.load(open(f"{D}/candles.json"))
    q = json.load(open(f"{D}/qpf_day2.json"))
    qi = {s: pd.DataFrame(h).assign(time=lambda x: pd.to_datetime(x.time)).set_index("time") for s, h in q.items()}
    rows = []
    for m in ms:
        if m.get("result") not in ("yes", "no"): continue
        r = re.search(r"precipitation at (?:CLI|K)(\w{3})", m.get("rules_primary", ""))
        if not r or r.group(1) not in OFF: continue
        stn = r.group(1)
        ev = pd.Timestamp(datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d"))
        if ev > OOS_END: continue
        start = ev - pd.Timedelta(hours=OFF[stn])  # local-standard midnight in UTC
        win = qi[stn].loc[start: start + pd.Timedelta(hours=23)]
        f = {}
        for mod in MODELS:
            col = win[f"precipitation_previous_day2_{mod}"]
            f[f"tot_{mod}"] = np.log1p(col.sum()); f[f"hrs_{mod}"] = (col >= 0.1).sum()
        bid = ask = None
        cand = [k for k in cs.get(m["ticker"], [])
                if k["end_period_ts"] <= (ev - pd.Timedelta(hours=9)).timestamp()]  # <= 15Z D-1
        if cand:
            k = max(cand, key=lambda k: k["end_period_ts"])
            bid, ask = px(k["yes_bid"]), px(k["yes_ask"])
        rows.append(dict(ticker=m["ticker"], city=m["ticker"].split("-")[-1], stn=stn, ev=ev,
                         y=int(m["result"] == "yes"), bid=bid, ask=ask, **f))
    return pd.DataFrame(rows)


def fit_logit(X, y, C=1.0):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    def nll(w):
        z = Z @ w
        return np.sum(np.logaddexp(0, z) - y * z) + 0.5 * np.sum(w[1:] ** 2) / C
    def grad(w):
        p = 1 / (1 + np.exp(-(Z @ w)))
        g = Z.T @ (p - y); g[1:] += w[1:] / C; return g
    w = minimize(nll, np.zeros(Z.shape[1]), jac=grad, method="L-BFGS-B").x
    return lambda Xn: 1 / (1 + np.exp(-(np.c_[np.ones(len(Xn)), (Xn - mu) / sd] @ w)))


FEATS = [f"{a}_{m}" for m in MODELS for a in ("tot", "hrs")] + ["city_rate"]


def walk_forward(df):
    df = df.copy(); df["p_model"] = np.nan
    refit = OOS_START
    while refit <= OOS_END:
        tr = df[df.ev < refit - pd.Timedelta(days=2)]
        te_idx = df.index[(df.ev >= refit) & (df.ev < refit + pd.Timedelta(days=7))]
        pooled = tr.y.mean()
        g = tr.groupby("city").y.agg(["sum", "count"])
        rate = ((g["sum"] + 10 * pooled) / (g["count"] + 10)).to_dict()
        tr = tr.assign(city_rate=tr.city.map(rate))
        te = df.loc[te_idx].assign(city_rate=lambda x: x.city.map(rate).fillna(pooled))
        pred = fit_logit(tr[FEATS].to_numpy(float), tr.y.to_numpy(float))
        df.loc[te_idx, "p_model"] = pred(te[FEATS].to_numpy(float))
        refit += pd.Timedelta(days=7)
    return df


def trades(oos, thr):
    out = []
    for r in oos.itertuples():
        a, b = r.ask, r.bid
        ey = r.p_model - a / 100 - fee_cents(a) / 100
        no_px = 100 - b
        en = (1 - r.p_model) - no_px / 100 - fee_cents(no_px) / 100
        if ey >= thr and ey >= en:
            out.append(dict(ev=r.ev, city=r.city, side="YES", px=a, pnl=(100 if r.y else 0) - a - fee_cents(a)))
        elif en >= thr:
            out.append(dict(ev=r.ev, city=r.city, side="NO", px=no_px, pnl=(0 if r.y else 100) - no_px - fee_cents(no_px)))
    return pd.DataFrame(out, columns=["ev", "city", "side", "px", "pnl"])


def stats(t):
    n = len(t)
    if n < 2: return dict(n=n, mean=np.nan, t_cl=np.nan, t_iid=np.nan, days=0)
    m = t.pnl.mean(); e = t.pnl - m
    se_cl = np.sqrt((e.groupby(t.ev).sum() ** 2).sum()) / n
    se_iid = t.pnl.std(ddof=1) / np.sqrt(n)
    return dict(n=n, mean=round(m, 2), t_cl=round(m / se_cl, 2), t_iid=round(m / se_iid, 2), days=t.ev.nunique())


def blend_reg(oos):
    lg = lambda p: np.log(p / (1 - p))
    pm = np.clip((oos.bid + oos.ask) / 200, 0.01, 0.99); pf = np.clip(oos.p_model, 0.01, 0.99)
    X = np.c_[np.ones(len(oos)), lg(pm), lg(pf)]; y = oos.y.to_numpy(float)
    nll = lambda w: np.sum(np.logaddexp(0, X @ w) - y * (X @ w))
    w = minimize(nll, np.zeros(3), method="BFGS").x
    p = 1 / (1 + np.exp(-(X @ w)))
    H = X.T @ (X * (p * (1 - p))[:, None])
    se = np.sqrt(np.diag(np.linalg.inv(H)))  # iid SEs (optimistic under day clustering)
    return dict(b_market=round(w[1], 3), se_m=round(se[1], 3), b_model=round(w[2], 3), se_f=round(se[2], 3))


def main():
    df = walk_forward(build())
    df.to_csv(f"{D}/panel.csv", index=False)
    oos = df[(df.ev >= OOS_START) & df.p_model.notna()]
    print("all settled rows", len(df), "| OOS rows", len(oos))
    q = oos[oos.bid.notna() & oos.ask.notna() & (oos.bid >= 1) & (oos.ask <= 99) & (oos.ask > oos.bid)]
    print("OOS with valid quote", len(q), "| YES rate", round(q.y.mean(), 3),
          "| median spread", (q.ask - q.bid).median(), "| mid quartiles", ((q.bid + q.ask) / 2).quantile([.25, .5, .75]).tolist())
    mid = (q.bid + q.ask) / 200
    bm, bf = ((mid - q.y) ** 2).mean(), ((q.p_model - q.y) ** 2).mean()
    print(f"Brier market {bm:.4f} | model {bf:.4f} | OOS-constant-rate (cheating ref) {((q.y.mean() - q.y) ** 2).mean():.4f}")
    print("blend regression (OOS, logit y ~ logit mid + logit model):", blend_reg(q))
    t = trades(q, THR)
    print(f"\nPRE-REG thr={THR}:", stats(t), "| total $", round(t.pnl.sum() / 100, 2))
    for s in ("YES", "NO"): print("  side", s, stats(t[t.side == s]))
    print("  price buckets:", t.groupby(pd.cut(t.px, [0, 10, 50, 90, 100])).pnl.agg(["count", "mean"]).round(2).to_dict("index"))
    print("\nthreshold sweep:")
    for th in (0.0, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15):
        print(" ", th, stats(trades(q, th)))
    print("\nper-city (thr=0.05, n>=10):")
    pc = t.groupby("city").pnl.agg(["count", "mean", "sum"]).query("count>=10").sort_values("sum")
    print(pc.round(2).to_string())
    print("\nper-month:", t.groupby(t.ev.dt.month).pnl.agg(["count", "mean"]).round(2).to_dict("index"))
    # market calibration on full OOS: did the market leave money on the table at all?
    print("\nmarket calibration (OOS, mid buckets): ")
    print(q.assign(b=pd.cut(mid, [0, .05, .15, .35, .65, .85, .95, 1])).groupby("b", observed=True)
          .agg(n=("y", "size"), mid=("bid", lambda s: ((s + q.loc[s.index, "ask"]) / 200).mean()), yes=("y", "mean"),
               model=("p_model", "mean")).round(3).to_string())


if __name__ == "__main__":
    main()
