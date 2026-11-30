# Defender case: FLB on liquid Kalshi ladders (T1 commodities, T2 crypto one-touch, T3 index)

Branch `research/flb-liquid-markets`, worktree `/home/tdunn/wt-flb-liquid`. Harness: `scripts/analysis/flb_liquid_backtest.py`; cache `data/research/flb_liquid/<SERIES>.jsonl`. Defender scripts: `scripts/analysis/defender_*.py`.

---

## 0. PRE-REGISTRATION (written 2026-09-20 17:19Z, before any outcome in the cache was inspected)

At write time the cache held KXSILVERD 100/1498 markets, KXINX 200/1440, one-touch partial. No `run`, no `index-fair`, no per-record read of `result` had been executed by the defender. The only numbers seen were the July 2026 prior-research figures quoted in the task brief.

### T1 — daily commodity ladders (primary, confirmatory test)

**Universe.** KXSILVERD, KXCOPPERD, KXGOLDD, KXNATGASD, KXBRENTD, KXWTI; every settled market in the cache (public API retains ~9–10 weeks; earliest close 2026-07-15).

**Unit of observation.** One *event-day* = `event_date(event_ticker)` (settlement date). All six series settling on the same calendar date are pooled into one observation (they are correlated through the macro tape; pooling by date is the conservative choice and is what the harness's `BY DATE` line does). Per-day net = sum over all traded strikes on that date of per-contract net P&L in cents, **one contract per strike, equal weight**.

**Split (by date, fixed before looking).** Unique event-days across the six series, sorted ascending. **Selection set = first 18 dates. Evaluation set = every remaining date** (expected 19). The split is by calendar date so no market in the evaluation set was open while any selection-set market was settling... (the two sets are disjoint in time; a 36h-life market can straddle the boundary only on the single boundary date, which belongs to the selection set).

**Side.** FADE only: buy NO on strikes whose entry mid `< fade_max`. The favourite side (buy YES at mid ≥ 50) is *exploratory* and takes no part in selection or the confirmatory test.

**Entry.** As the harness: last two-sided candle whose `end_period_ts ≤ open + entry_frac × life`, `spread ≤ 10c`. No look-ahead: candles carry the resting book forward through idle periods.

**Fill models (two, both pre-specified).**
- **MAKER** — rest NO at `100 − yes_ask` (i.e. join the YES ask queue). Maker fee **0** on `fee_type='quadratic'` (verified below from Kalshi's fee schedule; 1.75% stress reported). Fill rule (stricter than the harness, which assumes 100 % fill): a resting order is counted **filled only if a later candle in the same market (after the entry candle, before close) prints `volume > 0` with mean trade price ≥ the resting yes_ask**. Unfilled → 0 P&L and the strike is dropped from that day's sum. This is a "price touched with volume" proxy; it does not model queue position and is therefore still optimistic, which I state up front.
- **TAKER** — buy NO at `100 − yes_bid`, always filled, fee `0.07 · p · (1 − p)` per contract on the NO price.

**Candidate grid on the selection set (multiplicity = 18 configurations).** `entry_frac ∈ {0.3, 0.5, 0.7}` × `fade_max ∈ {10, 20, 30}` × `fill ∈ {MAKER(with fill rule), TAKER}`. Nothing else is examined on the selection set before the held-out look. `fav_min`, `max_spread`, and the fill rule are fixed at the values above.

**Selection rule.** Among configurations with ≥ 12 of the 18 selection days having ≥ 1 trade, choose the one with the **highest per-day t-statistic** on the selection set (ties → higher mean). If no eligible configuration reaches t ≥ 1.0 on the selection set, T1 is declared "not selected"; the harness default (0.7 / 30 / MAKER) is then the single pre-declared fallback for the held-out look, and the report says so.

**Held-out evaluation — ONE look.** The selected configuration is run on the evaluation days once. **Pass iff all three hold:** (i) mean per-day net > 0; (ii) t ≥ 2.0 (per-day sums, n − 1 d.f.); (iii) worst held-out day > −3 × mean held-out day. Anything reported after that look (grid on the full sample, maker-rate stress, favourite side, per-series breakdown) is labelled **EXPLORATORY** and carries no confirmatory weight.

**Capacity method (pre-specified, uses volume/OI only, never `result`).** Per faded strike: `V_post` = candle volume after the entry candle; `OI_entry` = open interest at the entry candle. Maker absorbable/day = Σ_strikes 0.25 × V_post (we are one of several resting sellers; 25 % participation). Taker absorbable/day = Σ_strikes 0.10 × V_day (sweeping more than ~10 % of a strike's daily volume moves the quote). $/day = contracts × measured net edge (c/contract) / 100. Compared with Miami ≈ 500 contracts/signal.

### T2 — monthly crypto one-touch (descriptive only)

Two fully elapsed months (July, August 2026). **No confirmatory test is possible and none is pre-registered.** Report: implied-vs-realised per series and pooled, per-coin-month P&L at entry_frac 0.3 (the "fade early" finding from July), and what n = 2 can and cannot say. Deliverable is the forward-collector design with a power calculation.

### T3 — daily index close ladders (descriptive grid, no hold-out)

`index-fair` at `sigma_mult ∈ {0.6, 0.8, 1.0}` × `thr ∈ {3, 5, 8}` (9 configs), entry 13:45Z (harness default), maker and taker. ≈ 48 event-days is too few for a split. Bar for even *considering* T3: pooled per-day t ≥ 2 in the majority of the 9 cells AND median per-strike volume at the traded strikes ≥ 100 contracts. The task brief already reports median per-strike volume 0; I expect T3 to fail on capacity regardless of edge and say so now.

### Multiplicity ledger
- Selection set (T1): 18 looks. Held-out (T1): 1 look. T2: 0 confirmatory looks. T3: 9 cells, descriptive.

---
## 1. Fee verification (maker fee = 0 on these series)

| Source | What it says | Status |
|---|---|---|
| Kalshi OpenAPI spec v3.30.0, `Series.fee_type` (https://docs.kalshi.com/openapi.yaml) | "`quadratic` is described by the General Trading Fees Table, `quadratic_with_maker_fees` is described by the General Trading Fees Table **with maker fees described in the Maker Fees section**, `quadratic_with_combo_maker_fees` is the same maker-fee structure with a 0.5 maker multiplier instead of 0.25, `flat` is described by the Specific Trading Fees Table." | fetched 2026-09-20 |
| `GET /series/{ticker}` (probe, 10 requests) | KXSILVERD, KXCOPPERD, KXGOLDD, KXNATGASD, KXBRENTD, KXWTI, KXINX, KXNASDAQ100, KXBTCMAXMON (and KXHIGHMIA): all `fee_type='quadratic'`, `fee_multiplier=1` | probed 2026-09-20 |
| `GET /series?limit=200` (one page, 14,169 series) | `quadratic`×1: 13,974; `quadratic`×0.5: 18; `quadratic`×0: 14; `quadratic_with_maker_fees`: 160; `quadratic_with_combo_maker_fees`: 3 | probed 2026-09-20 |
| `GET /series/fee_changes` | empty: no scheduled fee change on any series | probed 2026-09-20 |
| Kalshi Help Center, "Fees" (https://help.kalshi.com/trading/fees, updated 2026-04-19) | "**In some cases**, markets will have maker fees associated with them. Maker fees are charged for orders placed that are not immediately matched…" and points to the PDF | fetched |
| Bürgi, Deng & Whelan (2026), §3.3 | Taker fee = $0.07·P(1−P) × contracts, **rounded up to the next cent per order**; on a 100-lot at 50c the effective rate is 1.77% vs 1.75% nominal | fetched (PDF, text-extracted) |
| https://kalshi.com/docs/kalshi-fee-schedule.pdf ("Fee Schedule for July 2026 – 7.7.26 Update") | not directly readable from this box (Vercel bot checkpoint, HTTP 429 via four fetchers) | **not fetched** |

**Conclusion.** Maker fee is 0 on every series in T1–T3; the maker fee (0.25 × taker, i.e. 1.75%·p·(1−p)) applies only to the ~160 series flagged `quadratic_with_maker_fees` (none of ours). Third-party "maker fees are always 25 % of taker" claims (marketmath.io, pm.wiki) conflate the two fee types. The harness's `fee(p, rate)` continuous formula understates the taker fee by ≈1 % relative (round-up); immaterial at ≥100 contracts. The 1.75 % maker stress is still reported below because a fee_type change is a one-line exchange decision and the `fee_changes` endpoint is where it would show up first.

## 2. Capacity (volume/OI only; no outcomes used)

Method as pre-registered: per faded strike, `V_day` = market lifetime volume, `V_post` = candle volume after the entry candle, `OI_entry` = open interest at entry; per-day sums, then the **median day**. Maker absorbable = 0.25 × ΣV_post (one of several resting sellers); taker absorbable = 0.10 × ΣV_day. Contracts.

### T1 commodities, selected configuration (entry 0.7, fade < 10c)

| series | days | strikes/day | median vol/strike | ΣV_day | ΣV_post | ΣOI_entry | **maker /day** | **taker /day** |
|---|---|---|---|---|---|---|---|---|
| KXSILVERD | 49 | 12 | 268 | 7,933 | 4,421 | 1,907 | 1,105 | 793 |
| KXCOPPERD | 35 | 30 | 8 | 17,934 | 5,315 | 13,440 | 1,329 | 1,793 |
| KXGOLDD | 38 | 13 | 395 | 12,727 | 5,970 | 3,940 | 1,493 | 1,273 |
| KXNATGASD | 34 | 38.5 | 0 | 9,474 | 3,283 | 3,174 | 821 | 947 |
| KXBRENTD | 46 | 6 | 1,472 | 12,177 | 4,846 | 4,517 | 1,211 | 1,218 |
| KXWTI | 39 | 9 | 4,201 | 54,628 | 25,404 | 16,602 | 6,351 | 5,463 |
| **ALL** | 58 | 67 | 205 | 97,788 | 50,406 | 31,216 | **12,602** | **9,779** |

At the harness default (0.7, fade < 30c) the pooled figures are maker 46,892 / taker 28,542 contracts/day (per series maker 2.5–7.7k; WTI 28.9k).

**Against Miami (~500 contracts/signal):** each commodity series alone absorbs 0.8–1.5k contracts/day at maker (WTI 6.4k), i.e. 2–3× a Miami signal per series and ~25× pooled. Capacity is **not** the binding constraint for T1. Note that volume is concentrated: NATGAS and COPPER strikes have median volume 0–8 contracts, so the pooled number is carried by a few strikes per day near the money and by WTI.

**$/day at the measured net edge (from §3):**

| fill model | net edge c/contract | contracts/day | $/day |
|---|---|---|---|
| taker, held-out (pre-registered) | −0.61 | 9,779 | **−$60** |
| maker, strict fill (≈25 % of resting orders fill; those that do are adversely selected) | ≈ −2.0 | ≈ 3,150 filled | **≈ −$60** |
| maker, harness 100 %-fill assumption (upper bound, not achievable) | ≈ +1.4 | 12,602 | ≈ +$180 |

So even the unattainable upper bound is ~$180/day pooled across six series; the realistic fill models are negative. The contracts are there; the cents are not.

### T2 one-touch (entry 0.3, fade < 30c), per coin-month

Pooled over 16 series: ΣV_day 6.1 M, ΣV_post 4.7 M contracts per month; maker absorbable ≈ **1.17 M** contracts/month, taker ≈ 612 k. KXBTCMAXMON alone: maker 774 k/month, OI at entry 580 k. Capacity is essentially unlimited relative to this book; the constraint is the sign of the edge (§4), not size.

### T3 index ladders (entry 0.7, fade < 30c)

KXINX: 26 fade strikes/day, **median volume per strike 0**, ΣV_day 26.6 k, maker 4,270 / taker 2,657 per day but concentrated in a handful of near-the-money strikes; KXNASDAQ100: 30 strikes/day, median 0, ΣV_day 2.6 k, maker 525 / taker 264. At the near-the-money strikes where a fair-value trade would occur, per-strike volume is 3–8 k (KXINX) and 200–600 (KXNASDAQ100), i.e. ~500–1,500 contracts/day at 10–25 % participation: Miami-sized.

## 3. T1 — daily commodity ladders: the pre-registered test

**Data actually available.** 11,726 cached market records (silver 1,928; copper 1,868; gold 1,500; natgas 2,910 unique of 3,748 lines — two pulls overlapped, de-duplicated by ticker; brent 1,192; WTI 1,490). **59 unique event-days, 2026-06-23 → 09-17**, not the 37 in the brief: a second pull launched by another reviewer used the harness's new historical endpoint and extended silver/brent/WTI to 44–49 days; gold and natgas have 34–38. The pre-registered rule was applied exactly as written: **selection = first 18 dates (06-23 → 07-21), evaluation = every remaining date (41 dates, 07-22 → 09-17)**. Defender script md5 `4a81c28d` at both runs; helpers vendored verbatim from the harness at md5 `a130b996` (the version read at pre-registration) because the shared harness was edited mid-session.

### 3.1 Selection phase — 18 configurations on the first 18 days (per-day net, cents, 1 contract/strike)

| entry_frac | fade_max | fill | trades | days | mean | sd | t | worst | best |
|---|---|---|---|---|---|---|---|---|---|
| 0.3 | 10 | maker | 148 | 18 | −22.3 | 122.5 | −0.77 | −376 | 69 |
| 0.3 | 10 | taker | 409 | 18 | −12.1 | 128.1 | −0.40 | −358 | 150 |
| 0.3 | 20 | maker | 218 | 18 | −31.1 | 229.1 | −0.58 | −472 | 187 |
| 0.3 | 20 | taker | 541 | 18 | +7.2 | 264.1 | 0.12 | −461 | 422 |
| 0.3 | 30 | maker | 283 | 18 | −32.4 | 300.3 | −0.46 | −576 | 413 |
| 0.3 | 30 | taker | 640 | 18 | +30.6 | 386.0 | 0.34 | −616 | 743 |
| 0.5 | 10 | maker | 159 | 18 | +20.9 | 81.6 | 1.09 | −278 | 120 |
| 0.5 | 10 | taker | 451 | 18 | +34.2 | 94.4 | 1.54 | −271 | 207 |
| 0.5 | 20 | maker | 220 | 18 | +9.5 | 161.6 | 0.25 | −436 | 252 |
| 0.5 | 20 | taker | 569 | 18 | +49.5 | 210.7 | 1.00 | −413 | 464 |
| 0.5 | 30 | maker | 285 | 18 | −30.0 | 245.5 | −0.52 | −477 | 435 |
| 0.5 | 30 | taker | 667 | 18 | +34.4 | 346.0 | 0.42 | −461 | 787 |
| 0.7 | 10 | maker | 144 | 18 | +21.6 | 75.1 | 1.22 | −268 | 79 |
| **0.7** | **10** | **taker** | 467 | 18 | **+42.4** | 88.6 | **2.03** | −256 | 216 |
| 0.7 | 20 | maker | 205 | 18 | +21.1 | 137.4 | 0.65 | −319 | 208 |
| 0.7 | 20 | taker | 565 | 18 | +55.0 | 176.3 | 1.32 | −320 | 367 |
| 0.7 | 30 | maker | 252 | 18 | −1.1 | 192.0 | −0.02 | −365 | 363 |
| 0.7 | 30 | taker | 640 | 18 | +58.4 | 251.3 | 0.99 | −376 | 524 |

All 18 were eligible (every selection day had trades). Selection rule → **entry 0.7, fade < 10c, taker** (t = 2.03 ≥ 1.0 gate).

### 3.2 The one held-out look — **FAIL**

`defender_flb.py t1-holdout --frac 0.7 --fade-max 10 --fill taker`, 18:23:27Z:

| | value |
|---|---|
| held-out dates | 41 (07-22 → 09-17); 40 with trades |
| trades | 3,403 |
| mean per-day net | **−59.0c** |
| sd / t | 390.4 / **−0.96** |
| worst day | **−2,099c** (2026-08-19) |
| best day | +248c |
| criterion (i) mean > 0 | FAIL |
| criterion (ii) t ≥ 2 | FAIL |
| criterion (iii) worst > −3 × mean | FAIL |

Per-day path: 27 of 40 days positive (typically +80 to +250c), 13 days negative, 10 of them beyond −200c; the losses are concentrated on days when one commodity gapped (08-19: silver 10 of 22 faded strikes resolved YES, gold 12 of 19, −2,164c between them; 09-01: WTI 5 of 7).

**Cache drift, stated plainly.** Another reviewer's historical pull kept appending to the commodities cache during this session, and it appends *earlier* dates. The pre-registered run above executed at 18:23:27Z on 11,726 records / 59 unique dates (silver 1,928; copper 1,868; gold 1,500; natgas 3,748 lines; brent 1,192; WTI 1,490). At assembly time (18:28Z) the cache held 12,717 records / 74 dates, so the "first 18 dates" boundary had moved back to 06-28 and the identical command now evaluates 56 held-out dates (06-29 → 09-17): **mean −26.9c/day, sd 339.1, t = −0.59, worst −2,099c, best +248c — FAIL on all three criteria.** Same configuration, same rule, shifted split, same verdict. The assembly-time cache is frozen at `data/research/flb_liquid/defender_snapshot_20260920T1828Z.tgz` (md5 4c4f5db6, 3.6M) so both numbers can be reproduced; the 18:23 state was not snapshotted and is recoverable only as the record counts above.

### 3.3 Why it failed — diagnostics on the held-out trades (exploratory, computed after the look)

- Realised YES rate of the faded strikes: **1.91 %** (67 of 3,514) against an implied mid of **2.40 %**. The longshots *were* overpriced — by 0.5pp — but break-even for the taker needed a loss rate below **1.30 %**, because the mean NO price paid was **98.6c**: **58.6 % of the sub-10c strikes had yes_bid = 0**, so the taker "fade" bought NO at 100c — zero upside, full downside. That is a flaw in the pre-registered configuration (no minimum bid), and it is reported as such. Mean spread at entry 2.0c on a 2.4c mid.
- Per series (held-out, taker c/contract): copper **+0.72** (1 loser in 856), natgas −0.14, WTI −1.10, silver −1.15, brent −2.28, gold −2.70.
- Fix applied as an exploratory rerun (**yes_bid ≥ 1 only**, 0.7 / < 10): 1,804 trades, implied 4.47 %, realised 3.27 % (FLB of 1.2pp, present), mean NO price 96.6c, spread 2.2c → taker **−0.13 c/contract**, held-out mean −12.7c/day, t = −0.34. Present but smaller than the spread.

### 3.4 Exploratory sweeps (full sample = 59–64 days; "sel" = 18-day selection half; "hold" = held-out half)

fade < 10c, all entry fractions, all fill models (per-day mean / t):

| entry | fill | fill-rate | ALL mean / t | sel mean / t | hold mean / t |
|---|---|---|---|---|---|
| 0.3 | taker | – | −60.4 / −1.40 | +2.7 / 0.09 | −86.6 / −1.45 |
| 0.3 | maker strict | 32 % | −58.8 / −1.39 | −8.1 / −0.27 | −80.4 / −1.37 |
| 0.3 | maker 100 % fill | (assumed) | +100.7 / 2.41 | +67.1 / 1.58 | +114.7 / 2.02 |
| 0.5 | taker | – | −39.4 / −0.87 | +33.2 / 1.45 | −69.4 / −1.11 |
| 0.5 | maker strict | 28 % | −52.0 / −1.16 | +19.8 / 1.02 | −83.3 / −1.31 |
| 0.5 | maker 100 % fill | (assumed) | +106.8 / 2.33 | +92.9 / 2.52 | +112.6 / 1.78 |
| 0.7 | taker | – | −26.8 / −0.62 | +41.0 / 1.89 | −54.9 / −0.91 |
| 0.7 | maker strict | 25 % | −40.8 / −0.98 | +24.1 / 1.25 | −68.4 / −1.17 |
| 0.7 | maker 100 % fill | (assumed) | **+116.6 / 2.63** | +100.9 / 2.86 | +123.1 / 2.01 |

fade < 20c and < 30c: every taker and strict-maker cell is negative on the held-out half (worst: 0.3 / < 30 strict maker −378c/day, t = −3.49); the 100 %-fill maker is positive in all cells but never t ≥ 2 on the held-out half above fade < 10. **Maker-rate 0.0175 stress**: shifts each maker cell by −2 to −9c/day; no sign changes. **Selection-half vs held-out**: 17 of the 18 taker/strict cells are higher on the selection half — the 18-day half was the benign regime, which is exactly what the split was for.

**The maker question is decided by adverse selection, not by fees.** At 0.7 / < 10 across the full sample: strikes where a later candle traded at or through our resting ask (the ones a resting order could actually have filled on) had implied 3.79 % and **resolved YES 6.88 %** (n = 1,017); strikes that never traded up to our ask had implied 2.10 % and **resolved YES 0.00 %** (n = 2,979). The +117c/day of the 100 %-fill column is earned entirely on strikes where nobody ever paid our price. A resting NO seller at the ask is filled precisely when the underlying is moving toward the strike.

**Favourite side (buy YES ≥ 50c, entry 0.7):** maker strict −180c/day (t = −2.14, 60 days), taker −31c/day (t = −0.35). Not harvestable.

**Calibration at entry 0.7, all 10,101 two-sided strikes** (implied mid → realised YES %): [0,10) 2.5 → **1.8** (n = 3,891); [10,20) 14.3 → 15.6; [20,30) 24.4 → 27.7; [30,40) 34.8 → 38.2; [40,50) 45.0 → 47.0; [50,60) 54.9 → 55.3; [60,70) 65.1 → 66.4; [70,80) 75.0 → 76.5; [80,90) 85.1 → 87.9; [90,100) 97.3 → **98.3** (n = 2,928). The FLB signature exists only at the two extremes (≈0.7pp and ≈1pp) and is *inverted* in the 10–50c range, where the July 2026 reading of "+6 to +18pp overpricing of < 30c longshots" came from n = 4–10 strikes per series. On 1,048 strikes in 10–30c the longshots were **under**priced by ~2pp. The July numbers were noise.

**Per series, entry 0.7 / < 30, full sample (strict maker per-day t):** silver −0.63, copper −0.34, gold −0.97, natgas −1.45, brent −1.70, WTI −2.13. All negative.

### 3.5 What would settle it — data, not model

The residual uncertainty is entirely in the maker fill process (fill rate 25 % vs 100 %, adverse selection of fills), which candle data cannot resolve. The experiment: **live 1-lot maker probe** — rest 1 NO contract at the ask on every sub-10c strike across the six series (~67 strikes/day, maximum loss ≈ $65/day, expected ≈ 0), log fill/no-fill, time-to-fill, the book at fill, and settlement. Power: to separate the adverse-selection alternative (filled strikes resolve YES 6.9 %) from fair (3.8 %) at α = 5 % one-sided / 80 % power needs ≈ 290 filled strikes; at ~20 fills/day that is **~15 trading days**; a 4–6 week probe also yields the fill-rate estimate to ±5pp. Secondary: an hourly order-book snapshot on the same strikes (depth at the ask, which the candles lack). Also preserve the history: weekly `pull --group commodities` cron so the 9–10-week retention window stops being the ceiling.

## 4. T2 — monthly crypto one-touch (n = 2 elapsed months: July, August 2026)

Descriptive only, as pre-registered. 323 settled markets (108 July, 215 August), 16 series. "Fade" = buy NO on strikes with entry mid < 30c; maker rests at 100 − yes_ask (fee 0), taker crosses at 100 − yes_bid (7 %). `fill` = pre-registered strict fill proxy. Per-contract net, cents.

| entry_frac | markets | coin-months | implied YES % | realised YES % | maker c/ct | taker c/ct | worst coin-month (maker, c) |
|---|---|---|---|---|---|---|---|
| 0.1 | 188 | 29 | 6.5 | **16.0** | −8.2 | −10.9 | −514 |
| 0.3 | 183 | 24 | 5.1 | **13.7** | −7.5 | −9.9 | −544 |
| 0.5 | 196 | 29 | 4.6 | **13.8** | −7.9 | −10.6 | −460 |
| 0.7 | 214 | 30 | 4.1 | **12.6** | −7.1 | −10.2 | −538 |

Split by direction (entry_frac 0.3):

| side | series (n strikes) | implied % | realised % | maker c/ct |
|---|---|---|---|---|
| MAX (up-touch) | BTC 32, ETH 15, SOL 22, XRP 23, DOGE 16, HYPE 1, BNB 3 | 3–20 | **13–100** | −8.5 … −93 (every MAX series negative) |
| MIN (down-touch) | BTC 14, ETH 12, SOL 14, XRP 14, DOGE 12, HYPE 5 | 2.5–13 | 0 (HYPE 20) | +3.0 … +6.6 (every MIN series positive except HYPE) |

Premium decay (mean mid of strikes that were < 30c at 10 % of life, re-quoted later): 6.5c at 0.1 → 4.5c at 0.3 → 4.3c at 0.5 → 4.6c at 0.7 → 4.5c at 0.9. The July "fade early" observation reproduces as a **price** fact (the longshot premium is gone by 30 % of life) but not as a **P&L** fact: realised up-touch rates of 13–28 % swamp even the 6.5c early price.

**What n = 2 can say.** July–August 2026 was one regime draw: crypto rallied, every MAX ladder in every coin was touched more often than priced, every MIN ladder was never touched. Within a coin-month the strikes are nested (touching the 5th strike touches the first four), so the 183 "trades" are ≈ 24 correlated observations and really ≈ 2 independent regime observations. The pooled −7.5 c/contract is therefore neither evidence that the fade loses in general nor that it wins; it is evidence that **direction risk dominates the longshot premium** at this horizon, which is what the July KXBTCMINMON "INVERSE" reading already hinted at.

**What n = 2 cannot say.** Whether the ~2–4c early premium is a harvestable bias net of touches over many regimes. That requires forward data, and the power calculation below says how much.

### 4.1 Forward collector (design) and power

Kalshi's public API keeps settled markets for ~9–10 weeks, so the binding constraint is *retention*, not access. Collector = two cron jobs, both read-only public API, no auth:

| job | what | cadence | why |
|---|---|---|---|
| `flb_liquid_backtest.py pull --group onetouch` | settled one-touch markets + 60-min candles (bid/ask/mean/vol/OI) into the existing jsonl cache, append-only | weekly (Sunday, ~3 min) | preserves outcomes beyond the retention window; identical schema to the backtest |
| orderbook snapshot `GET /markets/{ticker}/orderbook` for every open one-touch strike with yes_ask ≤ 15c | hourly (~150 requests/h) | the candle file has no depth; this measures resting size at the ask (queue we would join) and the taker depth at the bid — needed for the maker fill model and for capacity |
| underlying spot at each snapshot (CF Benchmarks reference used for settlement) | hourly, same job | lets the fair touch probability be modelled (distance-to-strike / realised vol) so the test is *fade vs model*, not just *fade vs price* |

**Power (simulation, `defender_flb.py t2-power`).** Unit = coin-month ladder of < 10c strikes at 30 % of life (22 ladders in the two months, 6.8 strikes/ladder, ≈ 11 coin-months per calendar month). Touches nested within a ladder. Null: price is fair. Alternative: a 6c strike truly touches 2 %/month (probabilities scaled proportionally). Test: realised P&L sum > 95th percentile of the null P&L sum (one-sided α = 5 %; a t-test is invalid because samples with no touches have zero variance).

| months | coin-months | null 95th pct (c) | power |
|---|---|---|---|
| 2 | 22 | 544 | 0.15 |
| 6 | 66 | 1,231 | 0.43 |
| 12 | 132 | 1,920 | 0.62 |
| 18 | 198 | 2,378 | 0.76 |
| **24** | **264** | **2,990** | **0.81** |

**≈ 24 months** of forward data at the current 11 coin-months/month to reach 80 % power, even under a generous 3× overpricing alternative. Each new coin series Kalshi lists shortens this proportionally (16 series → 11 cheap-strike ladders/month today). This is the honest T2 verdict: not testable on the retained history, and not confirmable in under ~2 years of collection.

## 5. T3 — daily S&P 500 / Nasdaq-100 close ladders vs a VIX-lognormal fair

2,880 settled markets (1,440 per series), 48 event-days; strike types: 2,688 `between` brackets, 96 `greater`, 96 `less`. Note the harness's original `index-fair` priced every market as `P(close > floor)`, which mis-prices the 93 % of the ladder that is a range bracket; both scorers below price `between` as `N(z_floor) − N(z_cap)`.

Two fair-value constructions, both descriptive (no hold-out, as pre-registered):

- **A. Defender scorer** (`defender_flb.py t3`): quote = last two-sided hourly candle at/before **13:45Z**; S = day's cash open, σ = VIX_open/√252 × mult (full-day sigma). Strict maker fill rule from §0.
- **B. Harness scorer** (edited by another reviewer during this session, read-only run): quote = hourly candle ending **14:00Z**; S and VIX from the 30-min Yahoo bar at that instant; σ time-scaled by √(hours_left/6.5). Maker fill assumed 100 %.

### KXINX (S&P 500), per-day sums, 1 contract/strike, cents

| σ_mult | thr | A: days / trades | A: med vol at traded strikes | A: taker mean / t | A: maker 100 % mean / t | A: maker strict mean / t | B: taker mean / t | B: maker 100 % mean / t | B: Brier fair vs market |
|---|---|---|---|---|---|---|---|---|---|
| 0.6 | 3 | 38 / 100 | 4,074 | +1.7 / 0.21 | +13.6 / 1.72 | +3.4 / 0.49 | −9.4 / −0.96 | −0.7 / −0.07 | 0.0304 vs 0.0288 (market) |
| 0.6 | 5 | 29 / 50 | 4,222 | +3.6 / 0.38 | +11.4 / 1.18 | −4.4 / −0.56 | −4.9 / −0.51 | +1.7 / 0.17 | market |
| 0.6 | 8 | 18 / 22 | 7,615 | +16.1 / 1.78 | +22.2 / 2.44 | +10.7 / 0.86 | −2.5 / −0.19 | +2.9 / 0.23 | market |
| 0.8 | 3 | 43 / 146 | 2,958 | −5.9 / −0.74 | +8.5 / 1.07 | −4.9 / −0.78 | −22.5 / −2.85 | −10.8 / −1.41 | 0.0319 vs 0.0288 (market) |
| 0.8 | 5 | 38 / 82 | 4,198 | +0.5 / 0.06 | +10.7 / 1.28 | −1.8 / −0.27 | −15.1 / −1.69 | −5.6 / −0.64 | market |
| 0.8 | 8 | 28 / 40 | 7,010 | −1.2 / −0.13 | +6.1 / 0.65 | −2.5 / −0.26 | −13.5 / −1.40 | −6.4 / −0.66 | market |
| 1.0 | 3 | 44 / 167 | 3,050 | −12.1 / −1.58 | +3.9 / 0.51 | −10.4 / −1.73 | −24.0 / −3.13 | −8.8 / −1.16 | 0.0330 vs 0.0288 (market) |
| 1.0 | 5 | 40 / 99 | 4,914 | −9.8 / −1.32 | +2.7 / 0.36 | −8.7 / −1.37 | −19.1 / −2.11 | −8.0 / −0.89 | market |
| 1.0 | 8 | 38 / 64 | 5,728 | −3.6 / −0.48 | +5.1 / 0.66 | −3.3 / −0.46 | −19.4 / −2.33 | −10.1 / −1.23 | market |

### KXNASDAQ100, same layout (cells with < 15 days are degenerate: all-NO outcomes, near-zero variance, t of 10–35 on 2–8 days — not evidence)

| σ_mult | thr | A: days / trades | A: med vol | A: taker mean / t | A: maker 100 % | A: maker strict | B: taker mean / t | B: maker 100 % | B: Brier |
|---|---|---|---|---|---|---|---|---|---|
| 0.6 | 3 | 15 / 22 | 227 | degenerate | degenerate | degenerate (8 d) | −9.1 / −0.83 | +0.4 / 0.03 | market |
| 0.6 | 5 | 8 / 10 | 227 | degenerate | degenerate | degenerate (2 d) | −4.5 / −0.36 | +2.4 / 0.20 | market |
| 0.6 | 8 | 0 | – | – | – | – | 4 trades | 4 trades | market |
| 0.8 | 3 | 33 / 69 | 553 | −1.1 / −0.13 | +9.0 / 1.05 | −3.2 / −0.40 | −20.3 / −2.53 | −8.3 / −1.04 | 0.0327 vs 0.0309 (market) |
| 0.8 | 5 | 22 / 35 | 499 | −3.9 / −0.41 | +3.5 / 0.35 | −11.3 / −1.03 | −13.5 / −1.38 | −3.9 / −0.39 | market |
| 0.8 | 8 | 7 / 7 | 165 | degenerate | degenerate | degenerate (2 d) | −4.3 / −0.35 | +3.9 / 0.32 | market |
| 1.0 | 3 | 36 / 113 | 610 | +4.5 / 0.53 | +19.8 / 2.30 | +1.1 / 0.16 | −22.4 / −3.27 | −7.5 / −1.12 | 0.0335 vs 0.0309 (market) |
| 1.0 | 5 | 32 / 70 | 493 | −0.9 / −0.10 | +9.7 / 1.09 | −2.9 / −0.36 | −20.3 / −2.66 | −8.1 / −1.07 | market |
| 1.0 | 8 | 17 / 24 | 308 | +7.2 / 0.66 | +13.8 / 1.26 | −3.6 / −0.32 | −12.0 / −1.12 | −2.0 / −0.18 | market |

**Reading.** (i) The market's Brier beats the VIX-lognormal fair in **all 18 cells** of scorer B: the quote is a better forecast than the model at 14:00Z. (ii) Every taker cell with ≥ 15 days is ≤ 0 or insignificant; the only positive taker cell (A, KXINX 0.6/8, t = 1.78) is 22 trades on 18 days. (iii) The 100 %-fill maker column is the only place the sign is reliably positive, and it evaporates under the strict fill rule (KXINX strict maker: 8 of 9 cells ≤ +3.4c, 6 negative). "Fair beats the quote by more than fees + spread" is not supported; what the maker column shows is the ordinary *spread capture* of resting inside a wide book, which is a market-making return, not a model edge, and it is exactly what disappears when you must actually get filled. (iv) Capacity: at frac 0.7 the < 30c fade strikes have **median volume 0** (KXINX 26 strikes/day, 26.6k contracts/day total but concentrated in a handful; KXNASDAQ100 2.6k/day total). The near-the-money strikes where scorer A trades carry 3–8k (KXINX) and 200–600 (KXNASDAQ100) contracts per strike per day, so even a real edge there would be ~500–1,500 contracts/day at 10–25 % participation — Miami-sized, not larger.

**T3 verdict: fails on edge before it fails on capacity, and it also fails on capacity.** Confidence that the VIX-lognormal fair beats the quote net of fees at a tradeable hour: low (< 10 %). Consistent with the project's earlier intraday-fair-value gate finding.

## 6. External evidence: does FLB survive professional market makers in commodity/financial binaries?

**For persistence (with the specific caveats each source carries):**

1. **Bürgi, Deng & Whelan, "Makers and Takers: The Economics of the Kalshi Prediction Market" (UCD, Jan 2026; GWU CER WP 2026-001, Feb 2026).** https://www.karlwhelan.com/Papers/Kalshi.pdf and https://www2.gwu.edu/~forcpgm/2026-001.pdf (both fetched). Transaction-level data on >300,000 Kalshi contracts. FLB null rejected in **every** category (Table 8, pre-fee profit on price): Financials ψ = 0.032*** (n = 27,123), Crypto 0.058*** (n = 8,150), Economics 0.034***. It is present in **non-exclusive multi-strike ladders** — their example is literally "GDP larger than 2 % and GDP larger than 3 %" — at ψ = 0.036*** (Table 4 col. 3), i.e. the structure of KXSILVERD/KXINX. Table 6: no evidence that higher-volume quintiles are more efficient ("other than [the lowest quintile], there is no evidence of prices in higher-volume markets being more efficient predictors"). Makers vs takers: "both Makers and Takers earn negative returns on cheap contracts, but Takers lose substantially more"; there is "evidence for positive returns for Makers when buying higher-priced contracts" — buying NO at 90c+ against a cheap YES is exactly that trade. **Caveat they raise themselves:** "There is some evidence of a weakening in the favorite–longshot bias because the ψ coefficient for the 2025 data is smaller and less statistically significant" (Table 9), and they ask whether the pattern "will persist now that [it has] been publicly documented."
2. **Cardozo & Rivero-Wildemauwe, "The Favorite–Longshot Bias in Prediction Markets: Evidence from Polymarket" (arXiv:2609.12878, 11 Sep 2026).** https://arxiv.org/abs/2609.12878 (fetched, full text). 588 M trades. FLB "most robust in Crypto and Politics". **Two caveats that bear directly on ladders:** (i) with each *parent event* weighted equally the longshot return flips from −6.3 % to **+4.1 %** — a ladder with 40 strikes is one parent event, so per-strike FLB statistics overweight ladders, and the per-event-day unit in this pre-registration is the correct one; (ii) in the *Finance* category the bias is "concentrated in the dollars invested rather than broadly distributed across listed markets" — under equal child-market weighting both tails' CIs include zero. Flow-weighted FLB ≠ harvestable per-strike FLB.
3. **Hodges, Tompkins & Ziemba, "The Favorite/Long-shot Bias in S&P 500 and FTSE 100 Index Futures Options: The Return to Bets and the Cost of Insurance" (EFA 2003; Handbook of Sports and Lottery Markets, 2008).** https://ideas.repec.org/h/wsi/wschap/9789814405461_0022.html (fetched); SSRN 424421 (HTTP 403 from this box). CME/LIFFE index-option markets, 1985–2002 — venues quoted by professional market makers throughout — show the horse-race pattern: small profits on deep ITM and ATM calls, "increasingly greater losses as the call options are out-of-the-money". This is the closest analogue to T3 (index close ladders) and it survived two decades of professional liquidity provision.
4. **Ottaviani & Sørensen, "The Favorite–Longshot Bias: An Overview of the Main Explanations."** https://web.econ.ku.dk/sorensen/papers/FLBsurvey.pdf (fetched). Theoretical point relevant to the maker case: with bookmakers/market makers in the Copeland–Galai / Glosten–Milgrom role, the bias persists in equilibrium when the MM faces adverse selection on favourites plus uninformed demand for longshots; the MM's quote *embeds* the bias rather than removing it. Being a resting seller of the longshot means joining that quote, not beating it.

**Against persistence / reasons it may not pay here:**

5. Whelan's 2025 weakening (above) and the "publicised anomaly" mechanism they cite (Zaremba et al. 2020; Shanaev & Ghimire 2021).
6. Polymarket evidence that the bias is **absent in Sports** and sign-flips under event weighting (above), i.e. it is a property of how flow concentrates, not a universal per-contract mispricing.
7. Kalshi's Liquidity Incentive Program and Market Maker tier pay for **resting** two-sided quotes at maximum spread / minimum size (https://www.navnoorbawaresearch.com/p/kalshi-publishes-one-liquidity-subsidy, fetched). A maker-side fade competes for queue position with subsidised MMs whose quotes define the ask; the strict fill rule in §0 exists because "rest at the ask" is optimistic against that queue.
8. This project's own July 2026 survey of fast markets (docs/research, "Fast-Market Prediction-Market Strategy Research", 2026-07-27): zero retail-reachable edges in the crypto/index families other than FLB; the market reprices public information faster than we act.

Net: the literature supports FLB **existing** in financial/commodity binaries under professional market making (1, 3, 4), including in non-exclusive ladders (1). It does not establish that the *per-strike* residual is harvestable at the unit that matters (2), and it flags decay (5). The pre-registered T1 test is the right instrument: per-event-day unit, maker fill discipline, held-out half.

## 7. Verdicts

| thesis | pre-registered / primary result | verdict | P(harvestable net of fees at ≥ Miami scale) |
|---|---|---|---|
| **T1** commodity ladders | Held-out **FAIL**: mean −59c/day, t −0.96, worst −2,099c. FLB present (0.5–1.2pp at < 10c) but below the 2c spread; maker route adversely selected (filled 6.9 % vs unfilled 0.0 % realised) | **Not harvestable as tested.** Capacity is ample (10–50k contracts/day pooled; 0.8–6k per series at maker) — the constraint is cents, not contracts | taker < 5 %; maker ≈ 15 % pending the 1-lot live probe (§3.5) |
| **T2** crypto one-touch | n = 2 months, descriptive: every MAX ladder touched 3–4× its implied rate, every MIN ladder untouched; pooled fade −7.5c/contract. Premium decays to ~4.5c by 30 % of life | **Not testable on retained data; ≈ 24 months of forward collection to 80 % power** at 11 coin-months/month. Capacity unlimited (≈ 1.2M contracts/month at maker) | ≈ 10 % |
| **T3** index ladders vs VIX-lognormal | Market Brier beats the fair in 18 of 18 cells; strict-maker per-day t ≤ 0.9 everywhere with ≥ 15 days; fade strikes have median volume 0 | **No.** Fails on edge and on capacity | < 5 % |

**The strongest honest defender case.** The behavioural structure the July work pointed at is real and reproduces on 10,101 strikes: cheap strikes resolve less often than priced, expensive strikes more often, on Kalshi's own commodity ladders, which is what Bürgi–Deng–Whelan report for Financials and non-exclusive ladders. What does not survive is the *size* of it: 0.7–1.2pp at the sub-10c end against a 2c spread, and the only execution that beats the spread (resting at the ask) fills on the wrong strikes. Nothing in this cache supports Sharpe > 2.5 walk-forward for any of the three; the selection-half t of 2.03 was the benign-regime half and inverted out of sample, which is the single most useful thing this exercise produced.

**Multiplicity ledger (final).** Selection set: 18 configurations. Held-out: 1 look (plus an identical re-run to check cache drift). Exploratory after the look: 45 grid cells (§3.4), 8 bid ≥ 1 cells, 1 adverse-selection split, favourite side (6), per-series (6), calibration (10 buckets). T2: descriptive only (4 entry fractions × 16 series). T3: 9 pre-registered cells with scorer A plus 9 with scorer B (added because the shared harness changed; descriptive, no hold-out).

**Recommended next data collection (in priority order).** (1) T1 live 1-lot maker probe, 4–6 weeks, ≈ \$65/day at risk, answers the only open question. (2) Weekly `pull` crons for all three groups to defeat the 9–10-week retention window (cost: minutes). (3) Hourly order-book snapshots on sub-15c strikes (commodities and one-touch) for depth-at-ask. (4) Nothing for T3.

**Scripts.** `/home/tdunn/wt-flb-liquid/scripts/analysis/defender_flb.py` (`selftest`, `t1-select`, `t1-holdout`, `t1-explore`, `capacity`, `t2`, `t2-power`, `t3`); cache `/home/tdunn/wt-flb-liquid/data/research/flb_liquid/*.jsonl`. Nothing committed; production checkout untouched; no writes to the `weather` DB.
