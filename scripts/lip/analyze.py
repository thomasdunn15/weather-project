"""LIP gate analysis per the 2026-12-01 pre-registration. Reads data_lip/{sample,snaps,history}.json."""
import sys, json, math, statistics as st, datetime as dt, bisect
sys.path.insert(0, "scripts/lip")
from common import ts, daily_pool

Q, TARGET, DF = 100.0, 1000.0, 0.5


def step_at(price, ranges):
    for r in ranges:
        if float(r["start"]) <= price <= float(r["end"]):
            return float(r["step"])
    return 0.01


def ref_price(levels):
    """levels: [(price, size)] best-first. First level where cum size >= Target/5."""
    cum = 0.0
    for p, s in levels:
        cum += s
        if cum >= TARGET / 5:
            return p
    return levels[-1][0] if levels else None


def side_score(book, ranges):
    """book: orderbook side list [[price_str, size_str]] ascending. Returns (share, ok, ref, depth_at_ref, best)."""
    lv = sorted(((float(p), float(s)) for p, s in book or []), reverse=True)
    if not lv:
        return 0.0, False, None, 0.0, None
    ref = ref_price(lv)
    d_ref = sum(s for p, s in lv if abs(p - ref) < 1e-9)
    # ponytail: ticks = price gap / step at that price; exact only within one price range
    w = sum(s * (1.0 if p >= ref - 1e-9 else DF ** round((ref - p) / step_at(p, ranges))) for p, s in lv)
    total = sum(s for _, s in lv) + Q
    return Q / (w + Q), total >= TARGET, ref, d_ref, lv[0][0]


def reward_model(p, snaps):
    rng = p["market"]["price_ranges"]
    per, ky, kn, dy, dn, cap = [], [], [], [], [], []
    for sn in snaps:
        ob = sn["ob"] or {}
        sy, oky, ry, dry, by = side_score(ob.get("yes_dollars"), rng)
        sno, okn, rn, drn, bn = side_score(ob.get("no_dollars"), rng)
        per.append((sy + sno) / 2 if (oky and okn) else 0.0)
        if ry is not None and rn is not None:
            ky.append(by - ry); kn.append(bn - rn); dy.append(dry); dn.append(drn); cap.append(Q * (ry + rn))
    if not cap:
        return None
    return dict(reward_day=daily_pool(p) * st.mean(per), both_ok=st.mean(1.0 if x > 0 else 0.0 for x in per),
                share=st.mean(per), k_yes=st.median(ky), k_no=st.median(kn),
                d_yes=st.median(dy), d_no=st.median(dn), capital=st.median(cap))


def series_from_candles(candles):
    """-> sorted ts list, bid list, ask list (None where missing)."""
    rows = []
    for c in candles:
        b = (c.get("yes_bid") or {}).get("close_dollars"); a = (c.get("yes_ask") or {}).get("close_dollars")
        rows.append((c["end_period_ts"], float(b) if b else None, float(a) if a else None))
    rows.sort()
    return [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]


def at(series, t):
    T, B, A = series
    i = bisect.bisect_right(T, t) - 1
    return (B[i], A[i]) if i >= 0 else (None, None)


def mid_at(series, t):
    b, a = at(series, t)
    if b and a:
        return (b + a) / 2
    return b if b else a


def fill_model(p, rm, h, k_shift=0.0, full_at_level=False):
    rng = p["market"]["price_ranges"]
    ser = series_from_candles(h["candles"])
    maker_fee = p["series"]["fee_type"] == "quadratic_with_maker_fees"
    trades = sorted(h["trades"], key=lambda x: x["created_time"])
    fills = []  # (side, price, qty, t)
    rem = {}
    for tr in trades:
        t = ts(tr["created_time"]); minute = int(t.timestamp()) // 60 * 60
        b, a = at(ser, minute)  # book as of the start of this minute (previous minute's close)
        key = minute
        if key not in rem:
            rem = {key: {"yes": Q, "no": Q}}
        r = rem[key]
        py, size = float(tr["yes_price_dollars"]), float(tr["count_fp"])
        if tr["taker_side"] == "no" and b:  # sells YES into YES bids
            ours = max(b - max(rm["k_yes"] - k_shift * step_at(b, rng), 0), 0)
            if py < ours - 1e-9: q = min(r["yes"], size)
            elif abs(py - ours) < 1e-9: q = min(r["yes"], size if full_at_level else size * Q / (Q + rm["d_yes"]))
            else: q = 0
            if q > 0: r["yes"] -= q; fills.append(("yes", ours, q, minute))
        elif tr["taker_side"] == "yes" and a:  # buys YES = hits NO bids
            nb = 1 - a
            ours = max(nb - max(rm["k_no"] - k_shift * step_at(nb, rng), 0), 0)
            pn = 1 - py
            if pn < ours - 1e-9: q = min(r["no"], size)
            elif abs(pn - ours) < 1e-9: q = min(r["no"], size if full_at_level else size * Q / (Q + rm["d_no"]))
            else: q = 0
            if q > 0: r["no"] -= q; fills.append(("no", ours, q, minute))
    out = {"n_contracts": sum(f[2] for f in fills)}
    for hz, sec in (("1h", 3600), ("24h", 86400)):
        pnl = 0.0
        for side, px, q, t in fills:
            m = mid_at(ser, t + sec)
            if m is None: continue
            pnl += q * ((m - px) if side == "yes" else ((1 - m) - px))
        out["markout_" + hz] = pnl  # $ total (contracts pay $1)
    out["fees"] = sum(math.ceil(0.0175 * q * px * (1 - px) * 100) / 100 for _, px, q, _ in fills) if maker_fee else 0.0
    return out


def run(k_shift=0.0, full_at_level=False, hz="24h", verbose=False):
    sample = json.load(open("data_lip/sample.json"))
    snaps = json.load(open("data_lip/snaps.json"))
    hist = json.load(open("data_lip/history.json"))
    rows = []
    for p in sample:
        t = p["market_ticker"]
        rm = reward_model(p, [s for s in snaps if s["ticker"] == t])
        if rm is None:
            rows.append(dict(stratum=p["stratum"], ticker=t, usable=False)); continue
        h = hist[t]
        days = (ts(h["window_end"]) - ts(h["window_start"])).total_seconds() / 86400
        fm = fill_model(p, rm, h, k_shift, full_at_level)
        cost_day = max(0.0, -fm["markout_" + hz]) / days + fm["fees"] / days
        net = rm["reward_day"] - cost_day
        rows.append(dict(stratum=p["stratum"], ticker=t, usable=True, days=round(days, 2), pool=daily_pool(p),
                         reward_day=rm["reward_day"], both_ok=rm["both_ok"], k_yes=rm["k_yes"], k_no=rm["k_no"],
                         d_yes=rm["d_yes"], d_no=rm["d_no"], capital=rm["capital"],
                         fills_day=fm["n_contracts"] / days, mo1h=fm["markout_1h"] / days, mo24h=fm["markout_24h"] / days,
                         fees_day=fm["fees"] / days, cost_day=cost_day, net_day=net, net_per100=net * 100 / rm["capital"]))
    return rows


def summary(rows):
    res = {}
    for s in ("S", "N"):
        u = [r for r in rows if r["stratum"] == s and r["usable"]]
        if not u: continue
        res[s] = dict(n=len(u), frac_pos=sum(r["net_day"] > 0 for r in u) / len(u),
                      agg_per100=sum(r["net_day"] for r in u) * 100 / sum(r["capital"] for r in u),
                      reward_per100=sum(r["reward_day"] for r in u) * 100 / sum(r["capital"] for r in u),
                      cost_per100=sum(r["cost_day"] for r in u) * 100 / sum(r["capital"] for r in u),
                      median_net_per100=st.median(r["net_per100"] for r in u))
    return res


if __name__ == "__main__":
    # self-check of the reference-price walk
    assert ref_price([(0.5, 150), (0.49, 100), (0.48, 500)]) == 0.49
    s, ok, ref, d, b = side_score([["0.48", "900"], ["0.49", "100"], ["0.50", "150"]], [{"start": "0", "end": "1", "step": "0.01"}])
    assert ref == 0.49 and ok and abs(s - 100 / (150 + 100 + 900 * 0.5 + 100)) < 1e-9
    base = run()
    json.dump(base, open("data_lip/rows_base.json", "w"), indent=1)
    for r in base:
        if r["usable"]:
            print(f"{r['stratum']} {r['ticker'][:40]:40s} pool {r['pool']:6.1f} ok {r['both_ok']:.2f} rew/d {r['reward_day']:6.2f} "
                  f"k {r['k_yes']*100:4.1f}/{r['k_no']*100:4.1f}c fills/d {r['fills_day']:7.1f} mo24/d {r['mo24h']:7.2f} mo1h/d {r['mo1h']:7.2f} "
                  f"fee/d {r['fees_day']:5.2f} net/d {r['net_day']:7.2f} per100 {r['net_per100']:7.2f} cap {r['capital']:5.1f}")
        else:
            print(r["stratum"], r["ticker"], "UNUSABLE")
    print("BASE 24h", json.dumps(summary(base), indent=0))
    print("1h horizon", json.dumps(summary(run(hz="1h"))))
    print("SENS k-1tick + full at-level", json.dumps(summary(run(k_shift=1, full_at_level=True))))
