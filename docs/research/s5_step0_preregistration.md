# s5 perp-vs-perp — Step 0 pre-registration (2026-09-16)

Fixed after two debate rounds (critic tdunn-95, defender tdunn-4a), adjudicated by tdunn-5c,
**committed before any fit code exists**. Do not change thresholds after seeing data.

## Decided
1. **ETF structure FAILED.** Kalshi BTC funding, complete public history 06-03 20:00 → 09-16 12:00
   (315 windows): 7.94%/yr < 9.28%. Monthly: Jun 5.66, Jul 2.74, Aug 11.75, Sep 14.66. Not
   sustained even at the bare-2pp 7.78%.
2. **Perp-vs-perp gate:** Kalshi − CDE ≥ **6.25%/yr** (capital 0.88× notional, margin earns
   nothing; 3.39% only if venue terms *document* collateral yield). Window = complete months
   Jun–Aug (Kalshi 6.76%/yr over 268 windows).
   **Pass condition on CDE BTC funding:** CDE_JunAug ≤ **+0.51%/yr** AND ≥2 of
   {Jun ≤ −0.59, Jul ≤ −3.51, Aug ≤ +5.50} (%/yr). Current CDE BTC print: 1 tick = +0.876%/yr.
   **Spans must match exactly** (amendment, critic, before any fit): Kalshi's June starts
   06-03 20:00 UTC, so CDE_Jun = 06-03 20:00 → 07-01 00:00, CDE_Jul = 07-01 → 08-01,
   CDE_Aug = 08-01 → 09-01, CDE_JunAug = 06-03 20:00 → 09-01 00:00 — the same spans as the
   Kalshi windows they are subtracted from. Since the current print already exceeds +0.51,
   a PASS requires CDE BTC funding to have been mostly zero or negative through the summer.
3. P1 (historical reconstruction) runs only if Step 0 returns SPOT-OK. Otherwise the gate is
   explicitly redefined on forward rolling windows of recorded CDE data.

## Step 0: is CDE's hourly funding reference spot or index, and what is the formula?
**Data** — `scripts/analysis/cde_funding_step0.py collect` on weather-01 (tmux, no cron), started
2026-09-16 19:53 UTC, 48h. Per minute, per hourly-funding CDE product, read back-to-back:
product detail (index_price, funding_rate, funding_time), `product_book` top of book for the
future, `product_book` for `<root>-USD` spot. Mark convention: mid of best bid/ask, both legs.

**Sample** — products having BOTH references (excludes the 5 CDE* index products), with ≥2
distinct published rates in the window. A minute is valid if both books are two-sided and each
spread ≤ **10bp**. A product-hour needs ≥45 of 60 valid minutes.

**Feature** — P_ref(h) = mean over the hour of (fut_mid − ref)/ref, ref ∈ {spot_mid, index}.
Hour alignment (the hour before vs after funding_time) chosen on TRAIN only.

**Model (per ref)** — unrounded state r̃_h = (1−w)·k·P_ref(h) + w·r̃_{h−1}; scored as
r̂_h = round_1e-6(deadzone_d(r̃_h)). k, w, d fit on the first 24h (min hourly RMSE); recursion
state carried from train into test. Scored on the last 24h.

**Nulls** — r̂ = 0 on hourly RMSE;
per-product train-mean constant on rolling-6h mean abs error. Persistence and start-of-day
carry-forward are REPORTED, not gated (one-step persistence's mean error telescopes to
(r_0 − r_24)/24, unbeatable by construction).

**Outcomes**
- **DATA-FAILURE** — two-sided books recorded on <80% of minutes on either leg → fix, rerun, unscored.
- **FORMULA-WRONG** — neither model beats r̂=0 on test hourly RMSE → P1 dead.
- **SPOT-OK → P1 GO** — spot model beats both nulls AND the product-block bootstrap (2,000
  reps) 95% CI upper bound of RMSE_spot/RMSE_index ≤ 1.10.
- **INDEX-WINS → P1 dead** — index model beats both nulls AND CI lower bound of
  RMSE_spot/RMSE_index > 1.10.
- **INCONCLUSIVE → P1 not run** — anything else, or <150 valid test product-hours. If short on
  count at 48h, extend once to 96h with the same half/half split.

**Transfer assumption (stated):** the reference and formula are identified pooled across
products; BTC's CDE print is near-flat, so applying them to BTC assumes one rulebook for all
CDE perp-style futures.

## Two runs on the one data stream (amendment 2026-09-16 23:00 UTC, user request, before any fit)
Hours are funding hours T (the published rate's funding_time), counted from T0 = 2026-09-16 20:00 UTC.
- **24h INTERIM:** T in [T0, T0+24h). Train = first 12 hours, test = next 12. Same model, nulls,
  bootstrap and outcome rule; minimum **75** valid test product-hours. The 12/12 split is
  confounded by time of day (sessions differ) — stated beside the result.
- **48h PRIMARY:** T in [T0, T0+48h), train 24 / test 24, min 150 — unchanged. **The primary governs.**
- The interim's train and test both lie inside the primary's TRAIN half, so the primary's test
  hours are untouched by the interim look. Grid search is exhaustive — no warm start from the
  interim fit. **No change to model, grid, filters or rule after the interim is seen.**
- If the interim is SPOT-OK, P1 may be computed early and reported as **PROVISIONAL**; it
  becomes final only if the primary is also SPOT-OK, and is withdrawn if the primary disagrees.
  Any other interim outcome: wait for the primary. Neither run stops the other.

## Amendment 2 (2026-09-16 23:05 UTC, critic + defender, committed before the power results are seen)
- **Eligibility on TRAIN hours only:** ≥2 distinct published rates among the train-half hours,
  in both runs. Admitting a product because its test half moved would select on the outcome.
- **False-positive gate on the pipeline.** Synthetic generators in `cde_funding_step0_fit.py`
  (premium ~20bp sd, ~2bp quote noise, 6bp futures spread, EMA w=0.25, 1e-6 ticks):
  `spot`, `spot_eq_index` (basis ≈ 0), `index` (index−spot basis ~6bp sd around +8bp, so a
  spot-based reconstruction is biased ~1pp/yr), `index_dz` (same, dead zone 3 ticks), `null`
  (rate unrelated to either). 40 seeds each, at 24h (12/12) and 48h (24/24).
  **A run size may license P1 only if P(SPOT-OK) ≤ 2/40 under EACH of `index`, `index_dz`
  and `null` at that size.** If the 24h size fails, the interim cannot license a provisional P1.
  If the 48h size fails, Step 0 cannot license P1 at all, and the gate moves to forward windows.
  P(SPOT-OK) under `spot` and `spot_eq_index` is reported as power.
- **Provisional vs final P1:** the provisional P1 (from the interim fit, validated on interim test
  hours) is **withdrawn unless the primary returns SPOT-OK**. Final P1 is **recomputed from the
  primary fit** (validated on primary test hours); the provisional number is discarded either way,
  and recorded as superseded if the verdicts differ. Interim + primary SPOT-OK counts as **one**
  confirmation (they share evidence), never two.
- **No-change clause extends to P1:** the candle pipeline below is pinned before the interim closes.

## Power result v1 (2026-09-16 ~23:20 UTC) — the pipeline FAILS its own false-positive gate
    P(SPOT-OK) of 40      spot  spot_eq_index  index  index_dz  null
    24h (12/12)            40        27           0       0        7
    48h (24/24)            40        25           0       0        8
`null` exceeds 2/40 at both sizes. **Per the gate above, this pipeline cannot license P1 at
either size.** No real data has been fit. Likely mechanism: when neither reference drives the
rate, both fitted models collapse toward ~0 predictions, the RMSE ratio sits near 1 (CI ≤ 1.10),
and "beats r̂=0" is a strict point comparison that noise passes by chance. A revised rule must be
pre-registered and re-tested on FRESH seeds before the interim closes, or P1 is off.

## Rule v2 (2026-09-16 ~23:45 UTC; critic + defender; committed BEFORE any v2 power run)
**Change (the only one):** SPOT-OK requires the spot model to beat BOTH nulls SIGNIFICANTLY —
paired product-block bootstrap (2,000; every metric on the same resample), two-sided 95% CI
lower bound > 0 (i.e. one-sided 97.5%) for (RMSE_zero − RMSE_spot) AND for
(roll6_trainmean − roll6_spot) — plus RMSE-ratio CI upper ≤ 1.10. INDEX-WINS is symmetric
(ratio CI lower > 1.10). FORMULA-WRONG and INCONCLUSIVE unchanged. v1 is superseded.
**Guards:**
- **v2 is the LAST iteration.** If v2 fails its power test at a size, that size cannot license
  P1; if it fails at 48h, P1 is OFF. No v3. Generators are frozen as committed here.
- **Fresh seeds, n fixed now:** `index`, `index_dz`, `null` (gated) and `null_level` (reported)
  at seeds **1100–1299 (200)**; `spot`, `spot_eq_index` at **1100–1139 (40)**. Both sizes. No
  adding seeds after seeing results.
- **FP gate at a size:** P(SPOT-OK) **≤ 10/200** under EACH of `index`, `index_dz`, `null` (same
  5% rate as the old ≤2/40, better resolved). Clopper-Pearson one-sided 95% upper bound REPORTED.
- **Power floor at a size:** P(SPOT-OK | `spot`) **≥ 32/40**, else UNDERPOWERED (same consequence).
- **Reported, not gated:** full outcome matrix per generator, incl. P(INDEX-WINS | spot),
  P(INCONCLUSIVE | spot), and `null_level` (null with per-product rate levels ~3 ticks sd — can the
  index's +8bp basis act as an intercept and produce a false INDEX-WINS kill?).

## Rule v2 addendum (critic; recorded while runs execute, BEFORE any v2 result is opened)
- **`null_level` also GATES (tightening only):** P(SPOT-OK | `null_level`) ≤ 10/200 at a size,
  like `index`/`index_dz`/`null`. Exceeding it is a gate failure at that size.
- **Reading the power floor:** UNDERPOWERED at 28–31/40 is recorded as "power unresolved at
  n=40", not "low power" (P(UNDERPOWERED | true power 80%) = 40.7%). P1 stays off either way.
- Defender's discrimination note for ≤10/200: P(pass | true FP 5%) = 0.583, 8% = 0.069,
  10% = 0.008 — a pass is strong evidence against ≥8%, weak against exactly 5%.

## Power result v2 (2026-09-17 ~00:00 UTC, fresh seeds) — PASSES at both sizes
    outcomes                     24h (12/12)                     48h (24/24)
    index      (gate, 200)   SPOT-OK 0 | INDEX-WINS 200       SPOT-OK 0 | INDEX-WINS 200
    index_dz   (gate, 200)   SPOT-OK 0 | INDEX-WINS 200       SPOT-OK 0 | INDEX-WINS 200
    null       (gate, 200)   SPOT-OK 0 | F-WRONG 121 INC 79   SPOT-OK 0 | F-WRONG 139 INC 61
    null_level (gate, 200)   SPOT-OK 0 | F-WRONG 75 INC 125   SPOT-OK 0 | F-WRONG 103 INC 97
    spot       (floor, 40)   SPOT-OK 40                        SPOT-OK 40
    spot_eq_index (rep, 40)  SPOT-OK 20 | INC 20               SPOT-OK 29 | INC 11
- Every gated generator 0/200 SPOT-OK → one-sided 95% Clopper-Pearson upper bound **1.49%** (gate ≤10/200).
- Power 40/40 at both sizes (one-sided 95% lower bound 92.8%; floor 32/40). P(INDEX-WINS | spot) = 0,
  P(INCONCLUSIVE | spot) = 0. No false INDEX-WINS under `null_level` (critic's intercept concern).
- **Both sizes may license P1** under the committed rules (interim → PROVISIONAL only).
- **Known limitation (reported, no change — v2 is final):** when index ≈ spot, v2 returns
  INCONCLUSIVE 50% (24h) / 28% (48h) — P1 is then not run even though spot would serve. If the
  real CDE index tracks Coinbase spot closely, INCONCLUSIVE is a live possibility.
- The generators validate the decision RULE on idealised data; they do not validate that CDE's
  real formula resembles the modelled family.

## Reading the real result (defender; recorded before the interim fit — labels only, no rule change)
- The generators' index is contemporaneous (spot × (1 + basis), independent AR(1)). The **live CDE
  index LAGS spot** (defender's BTC sample: spot moved ~$65 vs index ~$9; spot−index converged
  +10.0 → +0.2bp in 32s). A lagging index makes the basis trend-correlated, which the generators
  cannot produce, and it can make the index model fit spuriously well. This errs conservative
  (P1 wrongly not run, never wrongly licensed).
- **So: a real INDEX-WINS is recorded as "P1 not licensed", NOT as evidence that CDE's formula is
  index-referenced.** A real SPOT-OK is well supported by the power table.
- Live basis ~10bp (critic: +9.82bp, range 3.4–15.6), and live BTC fut−spot within ~±2bp, is closer
  to the separated generators than to `spot_eq_index`, so INCONCLUSIVE-from-closeness is less likely.

## Fit-plan notes (REPORTED, not gated — added before any fit)
- Defender's live read (2026-09-16 ~20:00 UTC): 14 products pass moving + spot pair + ≤10bp
  (PAXG, ENA, BCH, AAVE, SUI, XLM, ZEC, ONDO, LINK, HYPE, NEAR, LTC, BNB, HBAR) → ≤336 test
  product-hours at 48h vs the 150 minimum. ONDO/NEAR/LTC/ENA sit near the cap and will shed hours.
- Report leave-one-product-out RMSE ratios; flag any single product (e.g. PAXG, a gold token)
  that flips the outcome on its own.
- Transfer to BTC is an ASSUMPTION the data cannot resolve: the formula is identified on alts
  quoting 4–9bp wide and applied to BTC at ~1.3bp futures / 0.1bp spot. A depth-dependent mark
  (e.g. an impact mid) would break it. State this beside any SPOT-OK result.

## P1 candle pipeline (pinned 2026-09-16 23:10 UTC, before the interim closes; no-change clause applies)
- **Inputs:** Coinbase public `market/products/{id}/candles`, ONE_MINUTE, for `BIP-20DEC30-CDE`
  and `BTC-USD`, 2026-06-02 19:00 → 2026-09-01 01:00 UTC (24h recursion warm-up before
  06-03 20:00, plus one alignment hour each side).
- **Price field:** candle `close` on both legs. **Staleness:** a minute with no candle is
  forward-filled from the last close for ≤5 minutes; beyond that the minute is invalid (either leg).
- **Premium:** (fut_close − spot_close)/spot_close per valid minute; hour valid with ≥45 valid
  minutes in the governing fit's alignment window.
- **Model:** the governing run's SPOT fit (k, w, d, variant, alignment), recursion from
  06-02 20:00, an invalid hour carries state and still accrues the carried r̂; r̂ rounded to 1e-6.
- **Spans:** as pinned above. CDE_span = mean hourly r̂ × 8760. A span with >10% invalid
  hours is INCONCLUSIVE.
- **Validation band:** the IDENTICAL candle pipeline, on each Step 0 sample product's future
  and its -USD spot, over the governing run's test hours (24h candle warm-up before test start),
  scored against published rates. Per-product bias = mean(r̂_candle − r_published); pooled mean
  bias, product-block bootstrap (2,000) 95% CI × 8760 → band [lo, hi] in %/yr.
  BTC's own candle reconstruction vs its published rates over those hours: REPORTED.
- **Correction:** true CDE_span ∈ [CDE_span − hi, CDE_span − lo].

## P1 amendment (code review, critic + defender; before any real candle is fetched)
Both only widen or harden; nothing real has been seen.
- **Band = prediction interval for ONE new product** (critic): pooled mean ± t(0.975, n−1) ·
  sd_between · √(1 + 1/n), sd_between over per-product mean biases, %/yr. Replaces the
  product-block CI of the pooled mean, which shrinks with n and ignores how far BTC can sit from
  the alts, so it could produce a false PASS.
- **Same invalid-hour rule for validation** (critic): a validation product with >10% invalid test
  hours is excluded from the band. Fewer than **5** products left → band None → INCONCLUSIVE.
- **BTC's own bias widens the band** (defender): effective band = [min(lo, b_BTC), max(hi, b_BTC)],
  b_BTC = BTC's candle-vs-published mean bias over the same test hours (unavailable → INCONCLUSIVE).
  If b_BTC lies outside the alt band, label "band does not transfer to BTC". Reason: the fit keeps
  only ≤10bp-spread quote-mid minutes on sparse alts, while P1 uses last-trade candles on dense BTC.
- **Inputs:** retried GETs, candle pages cached on disk, near-full-page check with up to 3 refetches
  for BTC-USD/BIP (remaining short pages reported), and a sha256 of the Jun–Aug pages so provisional
  and final P1 use byte-identical inputs. Contract-multiplier guard: in P1 a single >5% minute is invalid and a MEDIAN premium >5%
  aborts (critic: a per-minute abort would kill the run on one stale close); Step 0 keeps a per-minute
  abort (premiums there come only from ≤10bp books).
- **Expectation (defender, before any result):** a single-product prediction interval from as few
  as 5 products, widened by BTC's own bias, will be wide — PASS may be close to unreachable and
  INCONCLUSIVE the likeliest P1 outcome. Conservative; INCONCLUSIVE routes to forward windows.
- **Stated beside any verdict:** candle-vs-published bias measured on September test hours is
  assumed stationary across Jun–Aug (incl. the W34 rally). Untestable here.
- Self-test is a cross-file round trip (Step 0 load/build/ema/predict vs P1 reconstruct), both
  alignments × both dead-zone variants, with gaps: 2,688 product-hours identical, 168 invalid hours.

## P1 outcome rule (if it runs)
Validation error band = 95% product-bootstrap CI of the test-period mean error (bias), from the
same candle-style inputs used for history (never the live index). PASS if the pass condition
holds at the band's unfavourable edge (every span at CDE_span − lo); FAIL if it fails at the
favourable edge (every span at CDE_span − hi); else INCONCLUSIVE.
Dollar ceiling even on PASS: ~$100–300/yr, and it needs two new derivatives accounts.

## P1 RESULT (2026-09-20) — **FAIL**, governing run 48h, status FINAL

Step 0 licensed P1 (24h interim and 48h primary both SPOT-OK; winning fit align=before, w=0.4,
k=0.04217 ≈ 1/24 matching Coinbase's documented divisor, soft, test_rmse 4.07e-06, beats both nulls).
Reconstruction of Jun–Aug 2026 CDE funding from 1-minute candles, `history_inputs_sha256`
`ab36e9fbdc1eb0e7e564432e7e78e78fea8cee5192657dbf7c4c7552bfce9bb0`:

    window    measured    bound     miss | at favourable band edge  passes?
    Jun          +5.30    -0.59    +5.89 |                  -0.10      NO
    Jul          +8.70    -3.51   +12.21 |                  +3.30      NO
    Aug          +6.49    +5.50    +0.99 |                  +1.09      yes
    JunAug       +6.89    +0.51    +6.38 |                  +1.49      NO

Measurement band (prediction interval, 16 alt products, widened to include BTC's own test-hour bias
of +0.33): **[−5.73, +5.40] %/yr**. Pooled bias −0.17 %/yr. Invalid-hour fraction 0.6–1.6% per
window, all well under the 10% cap.

**The FAIL is decisive, not marginal.** The pre-registered rule returns FAIL only when the trade
fails *even at the favourable edge of the measurement band* — i.e. granting the most generous
reading of every source of reconstruction error. August alone clears there; June and July miss by
large margins, and the governing JunAug window still misses by 0.98 %/yr. At the point estimate CDE
funding would have to be **6.38 %/yr cheaper** for this structure to clear its bar. That is not a
near miss and it is not an artifact of the uncertainty band.

**Both perps structures are now closed.** The ETF structure FAILED 2026-09-16 (7.94%/yr carry vs a
9.28%/yr bar). The perp-vs-perp structure now FAILS its historical reconstruction over Jun–Aug.
Nothing in the S5 perps thread is licensed for forward work.

### Defender review (tdunn-25, adjudicated 2026-09-20) — the FAIL was UNDERSTATED

**The durable finding is not "misses the gate by 6.38%/yr". It is that the spread is ZERO.** Derived
from the pinned bounds (bound = Kalshi − 6.25 gate) and verified against the recorded Kalshi figure
of 6.76%/yr over 268 windows:

    window   Kalshi    CDE   spread     (gate needs >= +6.25)
    Jun        5.66   5.30    +0.36
    Jul        2.74   8.70    -5.96
    Aug       11.75   6.49    +5.26
    JunAug     6.76   6.89    -0.13

**Kalshi − CDE = −0.13 %/yr over Jun–Aug.** Not below the bar — zero. Month to month the spread
swings ±6 points and averages nothing. **This cannot be rescued by any choice of bound**, which makes
it a stronger and more durable result than the miss-distance framing, and it answers (d): the bar was
not set wrong. At a spread of −0.13, every positive bar fails; even the collateral-yield variant
(3.39%) misses by ~3.5 points. The bar would only have mattered in the 3–6% range.

**ROOT-CAUSE LESSON — this is why s5 existed at all.** The original survey's "+7.0%/yr edge on all 13
assets" was measured against **Hyperliquid, which a US person cannot trade**. That was an **access
premium, not a venue differential**. Rule for every future venue survey: *a differential is an edge
only between two venues you can BOTH trade; a differential against an inaccessible venue measures
access.* Same asset, two accessible venues, same regime → the spread is zero, which is exactly what
was measured here.

**Second transferable lesson:** where differentials can survive is where the venues' **rules** differ,
not where their demand differs — dead zone vs continuous, 8-hourly vs hourly.

**NOT A LEAD — a candidate requiring explicit user approval before any work.** The gate covered BTC
alone. The two venues run different funding rules (Kalshi 8-hourly with a ±1bp dead zone, measured
54–97% exact-zero windows; CDE hourly and continuous), and alt pairs were never tested. Capacity is
not the blocker at this size ($3.5k = 0.10–0.36% of OI on ETH, HYPE, XRP, ZEC, BCH, SOL, NEAR). The
alts are also better conditioned than BTC was: the 16 alt products were IN the bias-validation set, so
each carries a measured per-product bias rather than needing BTC's ±5.5%/yr prediction interval.
**But the defender's own supporting snapshot is noise and they said so** — annualising a single hourly
CDE print ×8760 is wildly unstable, and their 09-16 and 09-20 snapshots disagree by 20–50 points on
the same assets (SOL 0 → +27%, ZEC +7 → +60%, HYPE −4 → +13%). **If this is ever run it must
pre-register the asset set with a pooled statistic or Bonferroni** — picking the best of 12 assets
after a failed BTC test is the winner's-curse setup we have already been bitten by.

**Collector `cde_step0` STAYS RUNNING.** Both reviewers converged here and it supersedes the earlier
"can be stopped" note. Stopping is the one irreversible act: CDE publishes no history, so a stop loses
those hours permanently and a restart begins at zero, while the reconstruction cannot substitute at
this bar (±5.5%/yr for a new product against a 6.25% threshold). It costs one cron line.

### Critic review (tdunn-b0, adjudicated 2026-09-20) — verdict upheld, three claims sharpened

**August does NOT clear — claim withdrawn.** On point estimates **all four windows miss**: Jun +5.89,
Jul +12.21, **Aug +0.99**, JunAug +6.38. August "clears" only when handed the full +5.40pp favourable
adjustment against the loosest of the three bounds — and that bound is loosest precisely because
Kalshi funding was highest in August. Per the earlier s5 work, Kalshi BTC ran **16.26%/yr after the
W34 rally against a 4.14%/yr pre-rally baseline**, so August is the momentum transient, not the
representative month. There is no reading in which it supports continuing.

**Stated assumption (load-bearing, untested by the reconstruction):** the candle-vs-published bias
measured on the September test hours is stationary across Jun–Aug. **"Least sensitive to it" was too
strong and is withdrawn.** The precise sensitivity, which is what belongs beside the verdict:

- Flipping to INCONCLUSIVE needs a summer bias **≥ +6.38 %/yr**. The band's upper edge is **+5.40**,
  so **the FAIL survives by 0.98pp — an 18% wider upper edge would flip it.** The mechanism is
  plausible: the band was calibrated on calm September hours, while Jun–Aug contains the +22% W34
  week, and candle-close-versus-mid bias is exactly what trending, one-sided flow distorts.
- What actually carries the verdict is BTC's own measurement, not the alt band: **+6.38 is 19× BTC's
  measured test-hour bias (+0.33)**. Correcting with BTC's own bias instead leaves JunAug at +6.56
  against a +0.51 bound — a **6.05pp miss**.
- **PASS was never in play:** at the unfavourable edge JunAug is **+12.63** against +0.51.

So the honest statement is: **the FAIL is overwhelming on the directly relevant measurement and
survives the conservative alt-product band by ~1pp** — not that it is insensitive to stationarity.

**The band-widening safeguard was inert here.** Widening lowers `lo` or raises `hi`, and PASS is
judged at `x − lo` while FAIL is judged at `x − hi`, so it can only push toward INCONCLUSIVE — the
argument is sound. But b_BTC = +0.33 sits inside [−5.73, +5.40], so it did no work, and the verdict
rests entirely on the 16-product interval that carries the 1pp margin.

**Invalid-hour exclusion: COMPLIANT, verified.** The critic flagged BNB (0.833) and PAU (0.333) as
contaminating the band set. They did not — the run measured 21 products and used 16; all five above
the 10% cap (BNB 0.833, PAU 0.333, AVE 0.208, BCP 0.125, DOP 0.125) were excluded, and every product
at or under the cap was kept. `band_products_invalid_hour_share` reports all 21 for transparency and
is not the band set; `band_products_used` is.

~~**Collector `cde_step0` can be stopped.**~~ **SUPERSEDED** — see the defender review: it stays running.
