"""s5 Step 0 fit — the rule pre-registered in docs/research/s5_step0_preregistration.md.

    uv run python scripts/analysis/cde_funding_step0_fit.py fit 24   # interim  (after ~09-17 20:05 UTC)
    uv run python scripts/analysis/cde_funding_step0_fit.py fit 48   # primary  (after ~09-18 20:05 UTC)
    uv run python scripts/analysis/cde_funding_step0_fit.py selftest # synthetic: spot->SPOT-OK, index->INDEX-WINS
    uv run python scripts/analysis/cde_funding_step0_fit.py power 48 null 1100 200  # outcome matrix, one generator/size

Model per ref: E_h = (1-w)*P_h + w*E_{h-1} (E starts at the first valid P; an invalid hour carries
state), r~ = k*E, rhat = round_1e-6(deadzone_d(r~)). k, w, d, deadzone variant and hour alignment
are chosen on TRAIN by pooled hourly RMSE; the recursion runs through train into test.
"""
import json
import math
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[2] / "data" / "research" / "cde_step0"
T0 = datetime(2026, 9, 16, 20, tzinfo=timezone.utc)
SPREAD_CAP = 0.0010          # 10bp, both legs
MIN_MINUTES = 45
TICK = 1e-6
K_GRID = np.logspace(-5, 0, 81)
W_GRID = np.round(np.arange(0, 1, 0.05), 2)
D_GRID = np.array([0, 0.5, 1, 1.5, 2, 3, 5, 10, 20, 50]) * TICK
MIN_TEST = {24: 75, 48: 150}
BOOT = 2000


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _mid(bid, ask):
    if not bid or not ask:
        return None, None
    b, a = float(bid), float(ask)
    m = (a + b) / 2
    return m, (a - b) / m


def load(path, t0, hours):
    """-> (minutes[pid][minute] = (p_spot, p_index), rates[pid][T] = rate, root, coverage)."""
    minutes, rates, root_of = defaultdict(dict), defaultdict(dict), {}
    rec = {"fut": 0, "spot": 0}
    lo, hi = t0 - timedelta(hours=1), t0 + timedelta(hours=hours + 1)
    for line in open(path):
        s = json.loads(line)
        for pid, (root, fb, fa, idx, rate, ftime, pts) in s["fut"].items():
            if root.startswith("CDE"):
                continue
            ts = _t(pts).replace(second=0, microsecond=0)
            if not lo <= ts < hi:
                continue
            root_of[pid] = root
            sb, sa = s["spot"].get(root, [None, None])
            if t0 <= ts < t0 + timedelta(hours=hours):
                rec["fut"] += bool(fb and fa)
                rec["spot"] += bool(sb and sa)
            if rate not in (None, "") and ftime:
                rates[pid][_t(ftime)] = float(rate)  # last observation for that funding_time wins
            fm, fsp = _mid(fb, fa)
            sm, ssp = _mid(sb, sa)
            if fm and sm and idx and fsp <= SPREAD_CAP and ssp <= SPREAD_CAP:
                minutes[pid][ts] = ((fm - sm) / sm, (fm - float(idx)) / float(idx))
                assert all(abs(x) < 0.05 for x in minutes[pid][ts]), f"{pid}: premium >5% -- contract multiplier?"
    cells = max(1, len(root_of)) * hours * 60
    return minutes, rates, root_of, {k: v / cells for k, v in rec.items()}


def hourly(minutes, T, align):
    start = T - timedelta(hours=1) if align == "before" else T
    got = [minutes[m] for m in (start + timedelta(minutes=i) for i in range(60)) if m in minutes]
    if len(got) < MIN_MINUTES:
        return None
    return tuple(float(np.mean([g[j] for g in got])) for j in (0, 1))


def build(minutes, rates, t0, hours):
    """Per product: hour list with P under both alignments; scored iff rate + P valid under BOTH."""
    prods = {}
    Ts = [t0 + timedelta(hours=i) for i in range(hours)]
    for pid in minutes:
        if len({rates[pid][T] for T in Ts[:hours // 2] if T in rates[pid]}) < 2:
            continue  # movers only, judged on TRAIN hours (test-half movement would select on the outcome)
        rows = []
        for i, T in enumerate(Ts):
            pb, pa = hourly(minutes[pid], T, "before"), hourly(minutes[pid], T, "after")
            rows.append({"i": i, "r": rates[pid].get(T), "before": pb, "after": pa,
                         "scored": T in rates[pid] and pb is not None and pa is not None})
        prods[pid] = rows
    return prods


def ema(rows, ref, align, w):
    """E per hour (None before the first valid P); carries state across invalid hours."""
    j = 0 if ref == "spot" else 1
    out, e = [], None
    for row in rows:
        p = row[align]
        if p is not None:
            e = p[j] if e is None else (1 - w) * p[j] + w * e
        out.append(e)
    return out


def predict(x, d, variant):
    y = np.where(np.abs(x) >= d, x, 0.0) if variant == "hard" else np.sign(x) * np.maximum(np.abs(x) - d, 0.0)
    return np.floor(y / TICK + 0.5) * TICK


def split_arrays(prods, ref, align, w, half):
    """(E, r, product index) for scored hours in train (i < half) or test (i >= half)."""
    tr, te = ([], [], []), ([], [], [])
    for n, rows in enumerate(prods.values()):
        for row, e in zip(rows, ema(rows, ref, align, w)):
            if row["scored"] and e is not None:
                dst = tr if row["i"] < half else te
                dst[0].append(e), dst[1].append(row["r"]), dst[2].append(n)
    return [tuple(np.array(a) for a in t) for t in (tr, te)]


def fit_ref(prods, ref, half):
    best = None
    for align in ("before", "after"):
        for w in W_GRID:
            (E, r, _), _ = split_arrays(prods, ref, align, w, half)
            if len(E) == 0:
                continue
            X = K_GRID[:, None] * E[None, :]
            for d in D_GRID:
                for variant in ("hard", "soft"):
                    rmse = np.sqrt(((predict(X, d, variant) - r) ** 2).mean(axis=1))
                    i = int(rmse.argmin())
                    if best is None or rmse[i] < best["train_rmse"]:
                        best = {"align": align, "w": float(w), "k": float(K_GRID[i]), "d": float(d),
                                "variant": variant, "train_rmse": float(rmse[i])}
    return best


def roll6(hrs):
    """(sum, count) over 6-hour windows (>=4 scored hours) of |mean(pred) - mean(actual)|; hrs = {i: (pred, actual)}."""
    tot, cnt = 0.0, 0
    for s in range(min(hrs), max(hrs) - 4) if hrs else ():
        win = [hrs[i] for i in range(s, s + 6) if i in hrs]
        if len(win) >= 4:
            tot += abs(np.mean([p for p, _ in win]) - np.mean([a for _, a in win]))
            cnt += 1
    return tot, cnt


def evaluate(prods, hours, seed=0):
    """Rule v2: SPOT-OK / INDEX-WINS need a SIGNIFICANT win over both nulls (paired product-block
    bootstrap, two-sided 95% CI lower bound > 0), plus the RMSE-ratio condition."""
    half = hours // 2
    names = list(prods)
    P = len(names)
    res = {"n_products": P, "rule": "v2", "products": names}
    parts, test_count = {}, 0   # parts[ref][metric] = per-product array
    for ref in ("spot", "index"):
        f = fit_ref(prods, ref, half)
        res[ref] = f
        if f is None:
            return {**res, "outcome": "INCONCLUSIVE", "why": "no scorable hours"}
        (_, rtr, ptr), (E, r, pidx) = split_arrays(prods, ref, f["align"], f["w"], half)
        pred = predict(f["k"] * E, f["d"], f["variant"])
        test_count = len(r)
        tmean = {n: float(rtr[ptr == n].mean()) if (ptr == n).any() else 0.0 for n in range(P)}
        test_i = [row["i"] for rows in prods.values() for row, e in zip(rows, ema(rows, ref, f["align"], f["w"]))
                  if row["scored"] and e is not None and row["i"] >= half]
        hm, hc = defaultdict(dict), defaultdict(dict)
        for p_, a, n, i in zip(pred, r, pidx, test_i):
            hm[n][i], hc[n][i] = (p_, a), (tmean[n], a)
        rm = [roll6(hm[n]) for n in range(P)]
        rc = [roll6(hc[n]) for n in range(P)]
        parts[ref] = {
            "sse": np.array([((pred - r)[pidx == n] ** 2).sum() for n in range(P)]),
            "sse0": np.array([(r[pidx == n] ** 2).sum() for n in range(P)]),
            "n": np.array([(pidx == n).sum() for n in range(P)], dtype=float),
            "rm": np.array([x[0] for x in rm]), "rc": np.array([x[0] for x in rc]),
            "wn": np.array([x[1] for x in rm], dtype=float),
        }
        if ref == "spot":  # reported only: persistence (published r_{h-1})
            prev = {(n, i): a for a, n, i in zip(r, pidx, test_i)}
            pe = [(a - prev[(n, i - 1)]) ** 2 for a, n, i in zip(r, pidx, test_i) if (n, i - 1) in prev]
            res["persistence_rmse_reported"] = float(np.sqrt(np.mean(pe))) if pe else float("nan")
    res["test_product_hours"] = test_count

    def metrics(idx):
        """idx: (B, P) product resample -> dict of (B,) arrays; every metric on the SAME resample."""
        out = {}
        for ref, d in parts.items():
            n = d["n"][idx].sum(-1)
            wn = d["wn"][idx].sum(-1)
            with np.errstate(divide="ignore", invalid="ignore"):
                out[ref + "_rmse"] = np.sqrt(d["sse"][idx].sum(-1) / n)
                out[ref + "_d_zero"] = np.sqrt(d["sse0"][idx].sum(-1) / n) - out[ref + "_rmse"]
                out[ref + "_d_const"] = (d["rc"][idx].sum(-1) - d["rm"][idx].sum(-1)) / wn
        with np.errstate(divide="ignore", invalid="ignore"):
            out["ratio"] = out["spot_rmse"] / out["index_rmse"]
        return out

    point = {k: float(v) for k, v in metrics(np.arange(P)[None, :]).items() for v in [v[0]]}
    boot = metrics(np.random.default_rng(seed).integers(0, P, size=(BOOT, P)))
    ci = {k: [float(q) for q in np.nanquantile(np.where(np.isfinite(v), v, np.inf), [0.025, 0.975], method="nearest")]
          for k, v in boot.items()}
    res.update(point=point, ci95=ci, ratio=point["ratio"], ratio_ci95=ci["ratio"])
    for ref in ("spot", "index"):
        res[ref]["test_rmse"] = point[ref + "_rmse"]
        res[ref]["sig_beats_nulls"] = bool(ci[ref + "_d_zero"][0] > 0 and ci[ref + "_d_const"][0] > 0)
    res["loo_ratio_reported"] = {names[n]: float(metrics(np.delete(np.arange(P), n)[None, :])["ratio"][0]) for n in range(P)}
    if test_count < MIN_TEST.get(hours, 150):
        res["outcome"] = "INCONCLUSIVE"
    elif not (point["spot_d_zero"] > 0 or point["index_d_zero"] > 0):
        res["outcome"] = "FORMULA-WRONG"
    elif res["spot"]["sig_beats_nulls"] and ci["ratio"][1] <= 1.10:
        res["outcome"] = "SPOT-OK"
    elif res["index"]["sig_beats_nulls"] and ci["ratio"][0] > 1.10:
        res["outcome"] = "INDEX-WINS"
    else:
        res["outcome"] = "INCONCLUSIVE"
    return res


def run(path, t0, hours):
    minutes, rates, root_of, cov = load(path, t0, hours)
    if min(cov.values()) < 0.80:
        return {"outcome": "DATA-FAILURE", "coverage": cov}
    res = evaluate(build(minutes, rates, t0, hours), hours)
    res["coverage"] = cov
    return res


GENERATORS = {
    # kind: (reference, k, d, basis innovation sd, basis mean)  -- premium ~20bp sd, rates ~2 ticks sd
    "spot":          ("spot",  1 / 720, 1 * TICK, 1.5e-4, 8e-4),
    "spot_eq_index": ("spot",  1 / 720, 1 * TICK, 2.0e-6, 0.0),   # index ~= spot: SPOT-OK is acceptable
    "index":         ("index", 1 / 720, 1 * TICK, 1.5e-4, 8e-4),   # spot-based bias ~1pp/yr: must NOT be SPOT-OK
    "index_dz":      ("index", 1 / 360, 3 * TICK, 1.5e-4, 8e-4),   # index + wider dead zone: must NOT be SPOT-OK
    "null":          (None,    0.0,     1 * TICK, 1.5e-4, 8e-4),   # rate unrelated to either: must NOT be SPOT-OK
    "null_level":    ("level", 0.0,     1 * TICK, 1.5e-4, 8e-4),   # null + per-product rate level (REPORTED: false INDEX-WINS?)
}


def synth(path, kind, t0, hours=48, n=14, seed=1):
    """Minute JSONL in the collector's schema; the published rate follows `kind`."""
    ref, k, d, b_sd, b_mean = GENERATORS[kind]
    rng = np.random.default_rng(seed)
    w = 0.25
    levels = rng.normal(0, 3 * TICK, n) if ref == "level" else np.zeros(n)
    with open(path, "w") as f:
        state = [dict(spot=100.0, prem=0.0, basis=0.0, e=None, rate=0.0, latent=0.0, acc=[]) for _ in range(n)]
        for m in range(-120, (hours + 1) * 60):
            ts = t0 + timedelta(minutes=m)
            line = {"ts": ts.isoformat(), "fut": {}, "spot": {}}
            for j, st in enumerate(state):
                st["spot"] *= math.exp(rng.normal(0, 3e-4))
                st["prem"] = 0.97 * st["prem"] + rng.normal(0, 5e-4)      # futures premium, ~20bp sd
                st["basis"] = 0.97 * st["basis"] + rng.normal(0, b_sd)    # index - spot, around b_mean
                index = st["spot"] * (1 + b_mean + st["basis"])
                refp = index if ref == "index" else st["spot"]
                fut = refp * (1 + st["prem"])
                if ts.minute == 0 and st["acc"]:  # publish from the previous hour's premiums (T-60..T-1)
                    if ref in (None, "level"):
                        st["latent"] = 0.8 * st["latent"] + rng.normal(0, 1.5 * TICK)
                        x = st["latent"] + levels[j]
                    else:
                        P = float(np.mean(st["acc"][-60:]))
                        st["e"] = P if st["e"] is None else (1 - w) * P + w * st["e"]
                        x = k * st["e"]
                    st["rate"] = round((x if abs(x) >= d else 0.0) / TICK) * TICK
                st["acc"].append((fut - refp) / refp)
                fmid = fut * (1 + rng.normal(0, 2e-4))                    # quote noise ~2bp
                ftime = ts.replace(minute=0)
                root = f"R{j}"
                line["fut"][f"{root}-CDE"] = [root, f"{fmid * 0.9997:.8f}", f"{fmid * 1.0003:.8f}", f"{index:.8f}",
                                              f"{st['rate']:.6f}", ftime.isoformat(), ts.isoformat()]
                line["spot"][root] = [f"{st['spot'] * 0.99995:.8f}", f"{st['spot'] * 1.00005:.8f}"]
            f.write(json.dumps(line) + "\n")


def selftest():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        for kind, want in (("spot", "SPOT-OK"), ("index", "INDEX-WINS")):
            p = Path(tmp) / f"{kind}.jsonl"
            synth(p, kind, t0)
            res = run(p, t0, 48)
            print(kind, res["outcome"], f"ratio={res.get('ratio')} ci={res.get('ratio_ci95')}")
            assert res["outcome"] == want, res
    print("selftest OK")


def power(hours, kind, first_seed, n_seeds):
    """Outcome matrix for one generator at one run size; appends a JSON line to power_v2.jsonl."""
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    counts = defaultdict(int)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "g.jsonl"
        for seed in range(first_seed, first_seed + n_seeds):
            synth(p, kind, t0, hours=hours, seed=seed)
            counts[run(p, t0, hours)["outcome"]] += 1
    row = {"rule": "v2", "hours": hours, "kind": kind, "seeds": [first_seed, first_seed + n_seeds - 1], "outcomes": dict(counts)}
    with open(DATA / "power_v2.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")
    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 6 and sys.argv[1] == "power":  # power HOURS KIND FIRST_SEED N_SEEDS
        power(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    elif len(sys.argv) == 3 and sys.argv[1] == "fit" and sys.argv[2] in ("24", "48"):
        hours = int(sys.argv[2])
        res = run(DATA / "samples.jsonl", T0, hours)
        out = DATA / f"fit_{hours}h.json"
        out.write_text(json.dumps(res, indent=2, default=float))
        print(json.dumps({k: res.get(k) for k in ("outcome", "coverage", "test_product_hours", "ratio", "ratio_ci95")}, default=float))
        print("full result:", out)
    else:
        sys.exit(__doc__)
