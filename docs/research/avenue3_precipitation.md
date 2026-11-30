# Avenue 3 — daily precipitation (KXRAIN): advocate's brief (tdunn-e1, 2026-09-12)

## Verified

`KXRAIN` is real: **1,000 markets returned (cap), 956 finalized, 44 active**, 49 event days
2026-07-27..2026-09-13, **yes-rate 22.3%** (213/956) — matches a9's 22%. Status is
`finalized`, not `settled` (my first query returned 0 partly for that reason and partly
because I was rate-limited — a reminder that a 429 reads exactly like an empty result).

Rule, verbatim: *"If the total precipitation at CLITTN in Trenton in Sep 12, 2026 is
**strictly greater than 0 inches**, then the market resolves to Yes."* **No trace handling
anywhere in `rules_primary`.**

## Q1 — breadth is the best card, and the arithmetic is genuinely favourable

Two effects compound, not one: the fee is lower away from p=0.5 **and so is the variance**
(required edge scales with sd = √(p(1−p))).

    rain   p=0.223  sd=0.416  fee=0.07·p(1−p)=1.21c   n≈7,120/yr (19.5 mkts/day × 365)
    temp   p=0.5    sd=0.500  fee=1.75c               n≈2,190/yr (6 cities × 365)

    required NET edge for Sharpe 2.5 = 2.5·sd/√n
      rain  n=7,120: 1.23c net  → +1.21c fee +0.5c half-spread = **2.94c gross**
      temp  n=2,190: 2.67c net  → +1.75c fee +0.5c half-spread = **4.92c gross**

**The bar is ~40% lower.** That is a real structural advantage and it is the strongest thing
in this avenue. Two honest deductions: you cannot bet all 7,120 (dry-season desert markets
price near 2% with no edge), and 49 days of history is **all summer convective** — scattered
thunderstorms, the single hardest precipitation regime to forecast, with no winter
stratiform coverage at all. The available sample is the worst-case regime.

## Q2 — a9's cost claim is BACKWARDS. This is mostly pipeline.

> "This is a new TARGET, not a new data source — the marginal cost is an EMOS variant."

**There is no precipitation data anywhere in the system.** Verified:
- `forecasts` holds `temperature_f`, `tmax_f` — nothing else.
- `SELECT ... WHERE column_name ~* 'precip|qpf|rain|pop'` across all of `public` → **0 rows**.
- The GEFS/ECMWF/HRRR ingest code does not request QPF/APCP at all.
- `observations` holds `high_temp_f`, `low_temp_f` — **no precipitation ground truth**, so
  there is no training target either.

| transfers | does NOT transfer |
|---|---|
| Kalshi client, order placement, execution/fee policy | QPF ingest for 3 models (new fields, new code) |
| Walk-forward backtest harness | Schema for precip forecasts **and** observations |
| `_fit_logistic` / blend module | Backfill of both (depth varies by model — see P0 probe) |
| Station metadata, cron, dashboard, reconciliation | The model itself: temperature EMOS is Gaussian; precip is **zero-inflated and non-Gaussian** |

The **trading** stack transfers nearly fully; the **data and model** stack transfers nearly
not at all. One mitigation: for a *binary* target you don't need the full distribution, just
a calibrated P(precip > 0) — ensemble member fraction plus logistic calibration. That is
simpler than temperature EMOS. But it is still new code against data that does not exist yet.

## Q3 + Q4 are the SAME question, and the avenue reduces to it

a9 is right that this is the objection that matters, and right about the shape of the
temperature edge: NWS gives a point forecast for the high but **no calibrated distribution
over 1F brackets** — EMOS manufactures the distribution, and that is the edge.

For rain, **NWS publishes PoP directly**. A binary contract needs exactly one number, and
NWS publishes that number, human-adjusted, free, in every weather app. That is the tennis
structure precisely: the public product *is* the answer.

The gaps between PoP and the contract:

| gap | exploitable? |
|---|---|
| 12h period vs calendar day | No — combining two PoPs is arithmetic anyone can do (dependence aside) |
| zone vs point (CLITTN) | Small for a station inside its own zone |
| forecaster-adjusted vs raw ensemble | This is where model edge *could* live — but it's the same question the temperature book answers, not a new one |
| **≥0.01" (PoP definition) vs ">0" (contract)** | **This is the whole avenue.** |

**If trace counts as YES**, the contract threshold sits *below* PoP's threshold, so PoP
systematically **understates** P(contract=YES) — a definitional, one-directional wedge that
no public product captures and no competitor's PoP-anchored model prices. Real edge.

**If trace does not count**, the contract is a restatement of PoP and this is tennis: the
market already holds a better version of what any model would produce.

So Q4 is not a side detail — it *determines* Q3. The rulebook does not say, which makes it
simultaneously the edge and the landmine. Precedent cuts both ways in this book: the WU
basis was real but already absorbed; the PM bracket semantics were a live bug that cost money.

## Q5 — cheapest decisive measurement (run in this order)

1. **The PoP test — no new pipeline, and it is the actual gate.** For the 956 finalized
   markets, compare the **market price** against the **published NWS PoP** for that
   station-day. If price ≈ PoP, the market anchors on the public product and the only edge
   available is whatever beats PoP — a hypothesis that then needs the full build to test.
   If price deviates from PoP systematically, that deviation *is* the tradeable quantity and
   is measurable before writing any ingest code. This is the direct analogue of the tennis
   gate and it costs no pipeline work.

2. **The trace test.** Join those same 956 markets to NWS CLI daily precipitation and look
   only at station-days where CLI reported **"T"**. T→YES means the wedge is real and its
   frequency is immediately quantifiable; T→NO kills the avenue as a PoP restatement.
   Needs ~1,000 station-days of CLI precip — a small scrape, not a pipeline.
   ⚠️ Note the precedent: non-numeric CLI values have already broken his ingest once
   (`project_kmia_obs_outage_fix` — a month of Miami obs lost to a CF6 `'M'` parser crash).
   `"T"` is the same class of value and would hit the same code path.

## Advocate's honest verdict

The breadth arithmetic is the best card in any avenue so far — a 40% lower bar, same
settlement source as his existing book (no WU basis problem), binary rather than bracketed
(no bracket-semantics landmine). But Q3 is close to fatal unless trace creates the wedge,
the build is a pipeline rather than a model variant, and the only market history available
is the hardest forecasting regime.

**Run test 1 before writing a line of ingest code.** It is cheap, it needs nothing he
doesn't have, and it answers the only question that matters.

---

## MEASURED — the breadth card does not survive (tdunn-e1)

⚠️ **First attempt was wrong and I caught it.** I measured the tradeable fraction from
`last_price_dollars` on finalized markets and got "2% tradeable". Garbage: on a finalized
market that field is the **settlement value**, not a trading price — 95.5% sat at the
extremes and the ≥95c bucket (21.9%) exactly matched the 22.3% yes-rate. Same in-play trap
the tennis debate identified. Redone with candlesticks at **t−12h**, n=70 of 956:

    PRE-CLOSE (t-12h) price distribution
      <=5c              42   60.0%
      5-10c              7   10.0%
      10-90c TRADEABLE  13   18.6%
      >=95c             10   14.3%

    market Brier @t-12h = 0.0338   climatology(0.171) = 0.1420   SKILL = +76.2%

**74% of markets are already at a near-certain price 12 hours out.** The tradeable band
holds ~19%, so effective n ≈ **1,322/yr**, not 7,120.

Re-running the bar on the natural scale (log-odds, not % of price):

| | gross edge | log-odds shift |
|---|---|---|
| temperature, n=2,190 | 4.92c | **0.197** |
| rain, all listed n=7,120 | 2.94c | 0.163 |
| **rain, tradeable n=1,322** | **4.57c** | **0.247** |

**The breadth advantage reverses once you count only tradeable markets** — the bar is ~25%
*higher* than the temperature book, not 18% lower. And the market is already highly
skillful (+76% over climatology) at the decision time.

Caveats: n=70 of 956; summer convective only; t−12h is one decision time — trading earlier
would put more markets in the band, but with a less-informed model on both sides.

### CORRECTION — the 18.6% was itself a biased sample

Re-measured on a **random sample of 90 across all 956** (the first-70 sample came off the
API's default ordering and was not representative):

    t-12h price present: 90/90, ZERO missing   <- no trade-based dropout exists
    <=5c 55.6% | 5-10c 12.2% | 10-90c TRADEABLE 30.0% | >=95c 7.8%

**Tradeable fraction is ~30%, not 18.6%.** Effective n ≈ 2,136/yr:

    required net 2.25c + fee 1.21c + half-spread 0.50c = 3.96c gross
    log-odds shift = 0.216   vs temperature 0.197

**The breadth card does NOT reverse — it is roughly neutral** (~10% worse than the
temperature book, not 25%). My earlier reversal was over-claimed on a biased sample.

**Verdict: Avenue 3 still isn't worth building, but for the structural and data reasons,
not breadth.** (1) The mechanism doesn't transfer — temperature edge is *shape* manufacture
where NWS gives only a point; KXRAIN is a scalar and the scalar is the public product.
(2) No precipitation data exists anywhere — a full pipeline, not a model variant.
(3) The tradeable 30% are adversely selected for skill: they are the days the market is
uncertain 12h out, i.e. the marginal convective cases where forecast skill is lowest *for
everyone*. On the easy ~70% the market is right; on the hard ~30% nobody knows.
What remains is the trace wedge alone, and that is an n=1 test.
