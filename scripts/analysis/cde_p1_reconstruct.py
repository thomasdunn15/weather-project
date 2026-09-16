"""s5 P1: reconstruct CDE BTC hourly funding Jun-Aug from 1-min candles and apply the pinned gate.

Implements "P1 candle pipeline" + "P1 outcome rule" in docs/research/s5_step0_preregistration.md.
Runs ONLY after a Step 0 SPOT-OK (interim -> PROVISIONAL, primary -> final).

    uv run python scripts/analysis/cde_p1_reconstruct.py run 24|48   # needs data/research/cde_step0/fit_<h>h.json = SPOT-OK
    uv run python scripts/analysis/cde_p1_reconstruct.py selftest    # synthetic only, no network
"""
import hashlib
import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cde_funding_step0_fit import DATA, T0, TICK, build, ema, load, predict, synth  # noqa: E402

B = "https://api.coinbase.com/api/v3/brokerage/market/products"
UTC = timezone.utc
STALE_MIN = 5
MIN_MINUTES = 45
MIN_BAND_PRODUCTS = 5
MAX_INVALID = 0.10
SPANS = {  # identical to the Kalshi windows they are subtracted from
    "Jun": (datetime(2026, 6, 3, 20, tzinfo=UTC), datetime(2026, 7, 1, tzinfo=UTC)),
    "Jul": (datetime(2026, 7, 1, tzinfo=UTC), datetime(2026, 8, 1, tzinfo=UTC)),
    "Aug": (datetime(2026, 8, 1, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
    "JunAug": (datetime(2026, 6, 3, 20, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
}
BOUNDS = {"Jun": -0.59, "Jul": -3.51, "Aug": 5.50, "JunAug": 0.51}   # %/yr, CDE must be <= these
WARM_START = datetime(2026, 6, 2, 20, tzinfo=UTC)
CACHE = DATA / "candles"
# A page for a product that trades every minute should be near-full; short = API fault, refetch.
FULL_PAGE_MIN = {"BTC-USD": 295, "BIP-20DEC30-CDE": 270}


def _get(http, url, params, tries=6):
    for i in range(tries):
        try:
            r = http.get(url, params=params)
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError(str(r.status_code), request=r.request, response=r)
            return r.raise_for_status().json()
        except (httpx.HTTPStatusError, httpx.TransportError):
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def fetch_closes(http, pid, start, end, short_pages=None):
    """{minute: close} from ONE_MINUTE candles (minutes with no trade are absent). Pages are cached on
    disk; a short page for a product in FULL_PAGE_MIN is refetched up to 3 times, then recorded."""
    out, t = {}, start
    (CACHE / pid).mkdir(parents=True, exist_ok=True)
    while t < end:
        u = min(t + timedelta(minutes=300), end)
        f = CACHE / pid / f"{int(t.timestamp())}_{int(u.timestamp())}.json"
        if f.exists():
            candles = json.loads(f.read_text())
        else:
            need = FULL_PAGE_MIN.get(pid, 0) * (u - t).total_seconds() / 18000
            for attempt in range(4):
                candles = _get(http, f"{B}/{pid}/candles", {"start": int(t.timestamp()), "end": int(u.timestamp()) - 1,
                                                            "granularity": "ONE_MINUTE"}).get("candles", [])
                if len(candles) >= need:
                    break
                time.sleep(2 ** attempt)
            if len(candles) < need and short_pages is not None:
                short_pages.append((pid, t.isoformat(), len(candles)))
            f.write_text(json.dumps(candles))
        for c in candles:
            out[datetime.fromtimestamp(int(c["start"]), UTC)] = float(c["close"])
        t = u
    return out


def _page_starts(start, end):
    t = start
    while t < end:
        yield t
        t += timedelta(minutes=300)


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
    rhat, invalid, e, seen = {}, set(), None, []
    T = start
    while T < end:
        s = T - timedelta(hours=1) if align == "before" else T
        raw = [(fut[m] - spot[m]) / spot[m] for m in (s + timedelta(minutes=i) for i in range(60))
               if fut.get(m) is not None and spot.get(m) is not None]
        seen += raw
        prem = [x for x in raw if abs(x) < 0.05]  # a single >5% minute (stale close in a fast move) is invalid
        if len(prem) >= MIN_MINUTES:
            p = float(np.mean(prem))
            e = p if e is None else (1 - w) * p + w * e
        else:
            invalid.add(T)
        rhat[T] = float(predict(np.array(k * e), d, variant)) if e is not None else 0.0
        T += timedelta(hours=1)
    # A contract multiplier (1000x SHIB/PEPE) is a PERSISTENT ~999 premium, not a spike: abort on the median.
    assert not seen or float(np.median(np.abs(seen))) < 0.05, "median premium >5%: contract multiplier?"
    return rhat, invalid


def span_stats(rhat, invalid, lo, hi):
    hrs = [T for T in rhat if lo <= T < hi]
    return float(np.mean([rhat[T] for T in hrs]) * 8760 * 100), len([T for T in hrs if T in invalid]) / len(hrs)


def effective_band(band, btc_bias):
    """Widen the alt-measured band to include BTC's own test-hour bias (BTC is what the spans measure).
    Widening can only make PASS and FAIL harder, never easier."""
    if btc_bias is None:
        return None
    return [min(band[0], btc_bias), max(band[1], btc_bias)]


def verdict(spans, band):
    """spans: {name: %/yr or None if INCONCLUSIVE}; band: [lo, hi] bias %/yr (None -> INCONCLUSIVE).
    True CDE in [x - hi, x - lo]."""
    if band is None:
        return "INCONCLUSIVE"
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


def bias_band(diffs_by_product):
    """Prediction interval for ONE new product's bias (rhat - published), %/yr:
    pooled mean +/- t(0.975, n-1) * sd_between * sqrt(1 + 1/n), sd_between over per-product mean biases.
    (A CI of the pooled mean would shrink with n and ignore how far BTC can sit from the alts.)
    Returns (band or None if < MIN_BAND_PRODUCTS, pooled mean)."""
    names = [n for n in diffs_by_product if diffs_by_product[n]]
    if len(names) < MIN_BAND_PRODUCTS:
        return None, None
    per = np.array([np.mean(diffs_by_product[n]) for n in names]) * 8760 * 100
    pooled = float(np.sum([np.sum(diffs_by_product[n]) for n in names]) /
                   np.sum([len(diffs_by_product[n]) for n in names]) * 8760 * 100)
    n = len(names)
    half = float(stats.t.ppf(0.975, n - 1) * per.std(ddof=1) * np.sqrt(1 + 1 / n))
    return [pooled - half, pooled + half], pooled


def run(hours):
    fitres = json.loads((DATA / f"fit_{hours}h.json").read_text())
    assert fitres["outcome"] == "SPOT-OK", f"P1 not licensed: Step 0 {hours}h = {fitres['outcome']}"
    fit = fitres["spot"]
    test_lo, test_hi = T0 + timedelta(hours=hours // 2), T0 + timedelta(hours=hours)
    _, rates, root_of, _ = load(DATA / "samples.jsonl", T0, hours)
    diffs, report, short = {}, {}, []
    with httpx.Client(timeout=30, headers={"User-Agent": "weather-project/1.0"}) as http:
        w0, w1 = test_lo - timedelta(hours=25), test_hi + timedelta(hours=1)
        inv_share = {}
        for pid in fitres["products"]:  # the governing run's Step 0 sample products
            fut = ffill(fetch_closes(http, pid, w0, w1, short), w0, w1)
            spot = ffill(fetch_closes(http, f"{root_of[pid]}-USD", w0, w1, short), w0, w1)
            rhat, inv = reconstruct(fut, spot, test_lo - timedelta(hours=24), test_hi, fit)
            hrs = [T for T in rhat if test_lo <= T < test_hi and T in rates[pid]]
            inv_share[pid] = len([T for T in hrs if T in inv]) / max(1, len(hrs))
            if hrs and inv_share[pid] <= MAX_INVALID:  # same invalid-hour rule as the spans
                diffs[pid] = [rhat[T] - rates[pid][T] for T in hrs]
        band, bias = bias_band(diffs)
        report["band_products_invalid_hour_share"] = inv_share
        report["band_products_used"] = sorted(diffs)
        # REPORTED: BTC's own candle reconstruction vs its published rates over the test hours
        fut = ffill(fetch_closes(http, "BIP-20DEC30-CDE", w0, w1, short), w0, w1)
        spot = ffill(fetch_closes(http, "BTC-USD", w0, w1, short), w0, w1)
        rhat, _ = reconstruct(fut, spot, test_lo - timedelta(hours=24), test_hi, fit)
        bt = [rhat[T] - rates["BIP-20DEC30-CDE"][T] for T in rhat
              if test_lo <= T < test_hi and T in rates.get("BIP-20DEC30-CDE", {})]
        report["btc_test_bias_pct_yr"] = float(np.mean(bt) * 8760 * 100) if bt else None
        h0, h1 = WARM_START - timedelta(hours=1), SPANS["JunAug"][1] + timedelta(hours=1)
        fut = ffill(fetch_closes(http, "BIP-20DEC30-CDE", h0, h1, short), h0, h1)
        spot = ffill(fetch_closes(http, "BTC-USD", h0, h1, short), h0, h1)
    pages = sorted((CACHE / pid / f"{int(t.timestamp())}_{int(min(t + timedelta(minutes=300), h1).timestamp())}.json")
                   for pid in ("BIP-20DEC30-CDE", "BTC-USD") for t in _page_starts(h0, h1))
    report["history_inputs_sha256"] = hashlib.sha256(b"".join(f.read_bytes() for f in pages)).hexdigest()
    rhat, invalid = reconstruct(fut, spot, WARM_START, SPANS["JunAug"][1], fit)
    spans, invalid_frac = {}, {}
    for name, (lo, hi) in SPANS.items():
        x, frac = span_stats(rhat, invalid, lo, hi)
        spans[name], invalid_frac[name] = (x if frac <= 0.10 else None), frac
    btc_b = report["btc_test_bias_pct_yr"]
    eff = effective_band(band, btc_b) if band is not None else None
    if band is not None and btc_b is not None and not band[0] <= btc_b <= band[1]:
        report["band_note"] = "band does not transfer to BTC (BTC's own bias outside the alt band)"
    out = {"governing_run": f"{hours}h", "status": "PROVISIONAL" if hours == 24 else "FINAL",
           "fit": fit, "band_pct_yr": band, "pooled_bias_pct_yr": bias,
           "effective_band_pct_yr": eff, "spans_pct_yr": spans,
           "invalid_hour_frac": invalid_frac, "bounds": BOUNDS, "short_pages_after_refetch": short,
           "verdict": verdict(spans, eff),
           "assumption": "candle-vs-published bias measured on the Sep test hours is stationary across Jun-Aug", **report}
    (DATA / f"p1_{hours}h.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


def selftest():
    utc = lambda *a: datetime(*a, tzinfo=UTC)
    # ffill: close at 00:00 is kept while <= 5 minutes stale (00:05), dropped at 6 (00:06)
    c = ffill({utc(2026, 1, 1, 0, 0): 1.0}, utc(2026, 1, 1, 0, 0), utc(2026, 1, 1, 0, 8))
    assert [c[utc(2026, 1, 1, 0, i)] for i in range(8)] == [1.0] * 6 + [None, None]

    # Cross-file round trip: the SAME synthetic minutes through Step 0 (load/build/ema/predict) and P1
    # (reconstruct) must give identical hourly rates, for both alignments, both dead-zone variants, with
    # gaps that create invalid hours (so carry + accrue is exercised).
    t0, hours = utc(2026, 1, 1), 48
    with tempfile.TemporaryDirectory() as tmp:
        raw, path = Path(tmp) / "raw.jsonl", Path(tmp) / "gappy.jsonl"
        synth(raw, "spot", t0, hours=hours, seed=7)
        drop = [(utc(2026, 1, 1, 9), utc(2026, 1, 1, 9, 30)), (utc(2026, 1, 2, 3, 10), utc(2026, 1, 2, 4, 50))]
        with open(raw) as fi, open(path, "w") as fo:
            for line in fi:
                ts = datetime.fromisoformat(json.loads(line)["ts"])
                if not any(a <= ts < b for a, b in drop):
                    fo.write(line)
        minutes, rates, _, _ = load(path, t0, hours)
        prods = build(minutes, rates, t0, hours)
        assert prods, "synthetic products must be eligible"
        checked = invalid_seen = 0
        for align in ("before", "after"):
            for variant in ("hard", "soft"):
                fit = {"k": 1 / 720, "w": 0.25, "d": TICK, "variant": variant, "align": align}
                for pid, rows in prods.items():
                    E = ema(rows, "spot", align, fit["w"])
                    fut = {m: 1.0 + v[0] for m, v in minutes[pid].items()}  # premium (fut-spot)/spot == p_spot
                    spot = {m: 1.0 for m in minutes[pid]}
                    rhat, invalid = reconstruct(fut, spot, t0, t0 + timedelta(hours=hours), fit)
                    invalid_seen += len(invalid)
                    for row, e in zip(rows, E):
                        if e is None:
                            continue
                        T = t0 + timedelta(hours=row["i"])
                        assert rhat[T] == float(predict(np.array(fit["k"] * e), fit["d"], variant)), (pid, align, variant, T)
                        checked += 1
        assert invalid_seen > 0, "gaps must create invalid hours"
    print(f"round trip: {checked} product-hours identical across step0 and P1 ({invalid_seen} invalid hours exercised)")

    # verdict at the band edges; effective band only widens
    assert verdict({"Jun": -3, "Jul": -5, "Aug": 1, "JunAug": -2}, [-0.1, 0.1]) == "PASS"
    assert verdict({"Jun": 2, "Jul": 1, "Aug": 3, "JunAug": 2}, [-0.1, 0.1]) == "FAIL"
    assert verdict({"Jun": -0.5, "Jul": -3.4, "Aug": 5.4, "JunAug": 0.45}, [-0.2, 0.2]) == "INCONCLUSIVE"
    assert verdict({"Jun": None, "Jul": -5, "Aug": 1, "JunAug": -2}, [0, 0]) == "INCONCLUSIVE"
    assert verdict({"Jun": -3, "Jul": -5, "Aug": 1, "JunAug": -2}, None) == "INCONCLUSIVE"
    assert effective_band([-0.1, 0.1], 0.4) == [-0.1, 0.4] and effective_band([-0.1, 0.1], None) is None
    # multiplier guard: one spike is an invalid minute, a persistent 1000x premium aborts
    one, fl = utc(2026, 1, 1, 1), {}
    spike = {one - timedelta(minutes=60 - i): (1.2 if i == 30 else 1.0) for i in range(60)}
    r, inv = reconstruct(spike, {m: 1.0 for m in spike}, one, one + timedelta(hours=1), {"k": 1 / 720, "w": 0.25, "d": TICK, "variant": "hard", "align": "before"})
    assert one not in inv
    try:
        reconstruct({m: 1000.0 for m in spike}, {m: 1.0 for m in spike}, one, one + timedelta(hours=1), {"k": 1 / 720, "w": 0.25, "d": TICK, "variant": "hard", "align": "before"})
        raise SystemExit("multiplier guard did not fire")
    except AssertionError:
        pass
    spans = {"Jun": -0.7, "Jul": -3.6, "Aug": 5.3, "JunAug": 0.3}
    assert verdict(spans, [0.1, 0.15]) == "PASS" and verdict(spans, effective_band([0.1, 0.15], -0.3)) != "PASS"
    # prediction band: wider than the between-product spread / sqrt(n); None below MIN_BAND_PRODUCTS
    d = {f"p{i}": [b / 8760 / 100] * 6 for i, b in enumerate([-1.0, -0.5, 0.0, 0.5, 1.0, 0.2])}
    band, pooled = bias_band(d)
    assert band[0] < pooled < band[1] and band[1] - band[0] > 2 * np.std([-1, -.5, 0, .5, 1, .2], ddof=1)
    assert bias_band({k: d[k] for k in list(d)[:4]}) == (None, None)
    print("P1 selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 3 and sys.argv[1] == "run" and sys.argv[2] in ("24", "48"):
        run(int(sys.argv[2]))
    else:
        sys.exit(__doc__)
