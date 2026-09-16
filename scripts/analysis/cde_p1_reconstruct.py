"""s5 P1: reconstruct CDE BTC hourly funding Jun-Aug from 1-min candles and apply the pinned gate.

Implements "P1 candle pipeline" + "P1 outcome rule" in docs/research/s5_step0_preregistration.md.
Runs ONLY after a Step 0 SPOT-OK (interim -> PROVISIONAL, primary -> final).

    uv run python scripts/analysis/cde_p1_reconstruct.py run 24|48   # needs data/research/cde_step0/fit_<h>h.json = SPOT-OK
    uv run python scripts/analysis/cde_p1_reconstruct.py selftest    # synthetic only, no network
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cde_funding_step0_fit import DATA, T0, TICK, predict, load  # noqa: E402

B = "https://api.coinbase.com/api/v3/brokerage/market/products"
UTC = timezone.utc
STALE_MIN = 5
MIN_MINUTES = 45
BOOT = 2000
SPANS = {  # identical to the Kalshi windows they are subtracted from
    "Jun": (datetime(2026, 6, 3, 20, tzinfo=UTC), datetime(2026, 7, 1, tzinfo=UTC)),
    "Jul": (datetime(2026, 7, 1, tzinfo=UTC), datetime(2026, 8, 1, tzinfo=UTC)),
    "Aug": (datetime(2026, 8, 1, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
    "JunAug": (datetime(2026, 6, 3, 20, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
}
BOUNDS = {"Jun": -0.59, "Jul": -3.51, "Aug": 5.50, "JunAug": 0.51}   # %/yr, CDE must be <= these
WARM_START = datetime(2026, 6, 2, 20, tzinfo=UTC)


def fetch_closes(http, pid, start, end):
    """{minute: close} from ONE_MINUTE candles; minutes with no trades are simply absent."""
    out, t = {}, start
    while t < end:
        u = min(t + timedelta(minutes=300), end)
        r = http.get(f"{B}/{pid}/candles", params={"start": int(t.timestamp()), "end": int(u.timestamp()) - 1,
                                                   "granularity": "ONE_MINUTE"}).raise_for_status().json()
        for c in r.get("candles", []):
            out[datetime.fromtimestamp(int(c["start"]), UTC)] = float(c["close"])
        t = u
    return out


def ffill(closes, start, end):
    """Minute -> price, forward-filled from the last close for <= STALE_MIN minutes, else None."""
    out, last, age = {}, None, None
    m = start
    while m < end:
        if m in closes:
            last, age = closes[m], 0
        elif last is not None:
            age += 1
        out[m] = last if last is not None and age <= STALE_MIN else None
        m += timedelta(minutes=1)
    return out


def reconstruct(fut, spot, start, end, fit):
    """{T: rhat} for funding hours T in [start, end). Invalid hour carries state and accrues the carried rhat."""
    k, w, d, variant, align = fit["k"], fit["w"], fit["d"], fit["variant"], fit["align"]
    rhat, invalid, e = {}, set(), None
    T = start
    while T < end:
        s = T - timedelta(hours=1) if align == "before" else T
        prem = [(fut[m] - spot[m]) / spot[m] for m in (s + timedelta(minutes=i) for i in range(60))
                if fut.get(m) is not None and spot.get(m) is not None]
        if len(prem) >= MIN_MINUTES:
            p = float(np.mean(prem))
            e = p if e is None else (1 - w) * p + w * e
        else:
            invalid.add(T)
        rhat[T] = float(predict(np.array(k * e), d, variant)) if e is not None else 0.0
        T += timedelta(hours=1)
    return rhat, invalid


def span_stats(rhat, invalid, lo, hi):
    hrs = [T for T in rhat if lo <= T < hi]
    return float(np.mean([rhat[T] for T in hrs]) * 8760 * 100), len([T for T in hrs if T in invalid]) / len(hrs)


def verdict(spans, band):
    """spans: {name: %/yr or None if INCONCLUSIVE}; band: [lo, hi] bias %/yr. True CDE in [x - hi, x - lo]."""
    if any(v is None for v in spans.values()):
        return "INCONCLUSIVE"

    def passes(adj):
        months = sum(adj[m] <= BOUNDS[m] for m in ("Jun", "Jul", "Aug"))
        return adj["JunAug"] <= BOUNDS["JunAug"] and months >= 2

    if passes({k: v - band[0] for k, v in spans.items()}):   # unfavourable edge (largest CDE)
        return "PASS"
    if not passes({k: v - band[1] for k, v in spans.items()}):  # fails even at the favourable edge
        return "FAIL"
    return "INCONCLUSIVE"


def bias_band(diffs_by_product, seed=0):
    """Pooled mean bias (rhat - published), product-block bootstrap 95% CI, in %/yr."""
    names = list(diffs_by_product)
    sums = np.array([np.sum(diffs_by_product[n]) for n in names])
    cnts = np.array([len(diffs_by_product[n]) for n in names], dtype=float)
    idx = np.random.default_rng(seed).integers(0, len(names), size=(BOOT, len(names)))
    boots = sums[idx].sum(1) / cnts[idx].sum(1) * 8760 * 100
    return [float(q) for q in np.quantile(boots, [0.025, 0.975], method="nearest")], float(sums.sum() / cnts.sum() * 8760 * 100)


def run(hours):
    fitres = json.loads((DATA / f"fit_{hours}h.json").read_text())
    assert fitres["outcome"] == "SPOT-OK", f"P1 not licensed: Step 0 {hours}h = {fitres['outcome']}"
    fit = fitres["spot"]
    test_lo, test_hi = T0 + timedelta(hours=hours // 2), T0 + timedelta(hours=hours)
    _, rates, root_of, _ = load(DATA / "samples.jsonl", T0, hours)
    diffs, report = {}, {}
    with httpx.Client(timeout=30, headers={"User-Agent": "weather-project/1.0"}) as http:
        w0, w1 = test_lo - timedelta(hours=25), test_hi + timedelta(hours=1)
        for pid in fitres["loo_ratio_reported"]:  # the governing run's Step 0 sample products
            fut = ffill(fetch_closes(http, pid, w0, w1), w0, w1)
            spot = ffill(fetch_closes(http, f"{root_of[pid]}-USD", w0, w1), w0, w1)
            rhat, _ = reconstruct(fut, spot, test_lo - timedelta(hours=24), test_hi, fit)
            diffs[pid] = [rhat[T] - rates[pid][T] for T in rhat if test_lo <= T < test_hi and T in rates[pid]]
        band, bias = bias_band(diffs)
        # REPORTED: BTC's own candle reconstruction vs its published rates over the test hours
        fut = ffill(fetch_closes(http, "BIP-20DEC30-CDE", w0, w1), w0, w1)
        spot = ffill(fetch_closes(http, "BTC-USD", w0, w1), w0, w1)
        rhat, _ = reconstruct(fut, spot, test_lo - timedelta(hours=24), test_hi, fit)
        bt = [rhat[T] - rates["BIP-20DEC30-CDE"][T] for T in rhat if test_lo <= T < test_hi and T in rates.get("BIP-20DEC30-CDE", {})]
        report["btc_test_bias_pct_yr"] = float(np.mean(bt) * 8760 * 100) if bt else None
        h0, h1 = WARM_START - timedelta(hours=1), SPANS["JunAug"][1] + timedelta(hours=1)
        fut = ffill(fetch_closes(http, "BIP-20DEC30-CDE", h0, h1), h0, h1)
        spot = ffill(fetch_closes(http, "BTC-USD", h0, h1), h0, h1)
    rhat, invalid = reconstruct(fut, spot, WARM_START, SPANS["JunAug"][1], fit)
    spans, invalid_frac = {}, {}
    for name, (lo, hi) in SPANS.items():
        x, frac = span_stats(rhat, invalid, lo, hi)
        spans[name], invalid_frac[name] = (x if frac <= 0.10 else None), frac
    out = {"governing_run": f"{hours}h", "status": "PROVISIONAL" if hours == 24 else "FINAL",
           "fit": fit, "band_pct_yr": band, "pooled_bias_pct_yr": bias, "spans_pct_yr": spans,
           "invalid_hour_frac": invalid_frac, "bounds": BOUNDS, "verdict": verdict(spans, band), **report}
    (DATA / f"p1_{hours}h.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


def selftest():
    utc = lambda *a: datetime(*a, tzinfo=UTC)
    # ffill: <=5 stale minutes kept, 6th dropped
    c = ffill({utc(2026, 1, 1, 0, 0): 1.0}, utc(2026, 1, 1, 0, 0), utc(2026, 1, 1, 0, 8))
    assert [c[utc(2026, 1, 1, 0, i)] for i in range(8)] == [1.0] * 6 + [None, None]
    # reconstruct matches the model on clean synthetic candles (spot ref, 'before', hard deadzone)
    rng = np.random.default_rng(3)
    fit = {"k": 1 / 720, "w": 0.25, "d": TICK, "variant": "hard", "align": "before"}
    start, end = utc(2026, 1, 1, 1), utc(2026, 1, 3, 0)
    fut, spot, prem, e, want = {}, {}, 0.0, None, {}
    m = start - timedelta(hours=1)
    hour_prem = []
    while m < end:
        prem = 0.97 * prem + rng.normal(0, 5e-4)
        spot[m], fut[m] = 100.0, 100.0 * (1 + prem)
        hour_prem.append(prem)
        m += timedelta(minutes=1)
        if m.minute == 0 and m <= end - timedelta(hours=1):
            p = float(np.mean(hour_prem[-60:]))
            e = p if e is None else 0.75 * p + 0.25 * e
            x = e / 720
            want[m] = round((x if abs(x) >= TICK else 0.0) / TICK) * TICK
    rhat, invalid = reconstruct(fut, spot, start, end - timedelta(hours=1), fit)
    assert not invalid and all(abs(rhat[T] - want[T]) < 1e-12 for T in rhat), "reconstruction != model"
    # verdict at the band edges
    assert verdict({"Jun": -3, "Jul": -5, "Aug": 1, "JunAug": -2}, [-0.1, 0.1]) == "PASS"
    assert verdict({"Jun": 2, "Jul": 1, "Aug": 3, "JunAug": 2}, [-0.1, 0.1]) == "FAIL"
    assert verdict({"Jun": -0.5, "Jul": -3.4, "Aug": 5.4, "JunAug": 0.45}, [-0.2, 0.2]) == "INCONCLUSIVE"
    assert verdict({"Jun": None, "Jul": -5, "Aug": 1, "JunAug": -2}, [0, 0]) == "INCONCLUSIVE"
    # bias band: zero-bias products give a band around 0
    band, bias = bias_band({"a": [1e-7, -1e-7], "b": [0.0, 0.0], "c": [2e-7, -2e-7]})
    assert abs(bias) < 1e-9 and band[0] <= 0 <= band[1]
    print("P1 selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 3 and sys.argv[1] == "run" and sys.argv[2] in ("24", "48"):
        run(int(sys.argv[2]))
    else:
        sys.exit(__doc__)
