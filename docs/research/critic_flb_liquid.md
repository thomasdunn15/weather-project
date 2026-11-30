# Critic review: FLB on liquid Kalshi ladders (T1 commodities, T2 crypto one-touch, T3 index)

Date: 2026-09-20 (weather-01, worktree `wt-flb-liquid`). Harness under review:
`scripts/analysis/flb_liquid_backtest.py` (version of 17:22Z, with `--entry-days`). Critic cuts:
`scripts/analysis/critic_flb.py` (read-only on the same cache; reuses the harness' `load/entry_quote/trade/fee`).

Cache coverage at the time of the numbers below (the commodities pull was still running; KXCOPPERD,
KXGOLDD, KXNATGASD, KXBRENTD and KXNASDAQ100 had **not** been pulled yet):

| group | series cached | events |
|---|---|---|
| commodities | KXSILVERD 1347 mkts (34 event-days; pull at 1300/1498 when the final numbers were taken), KXWTI 1230 mkts (40 event-days) | 41–42 calendar days pooled |
| onetouch | all 16 series, 323 mkts | July + August 2026 only (2 months) |
| index | KXINX 905 mkts (30 event-days) | 30 days |

Re-run when the pull log ends with `[pull] done`:
`uv run python scripts/analysis/critic_flb.py commodities 0.5 0.7`, `... onetouch 0.1 0.5`, `... index 0.6 0.8 1.0`.
Nothing in the verdicts below hinges on the missing series unless gold/copper turn out to be a
*different sign* from silver — which is exactly the multiple-comparisons problem in §1.7.

---

## 0. Verdicts (one paragraph each)

**T1 — daily commodity ladders, fade <30c / buy ≥50c: NOT SUPPORTED, confidence high that it is not +EV as a
taker and medium-high that it is ≈0 at the maker ceiling (two of six series available; gold/copper/natgas/
brent pending).** On the harness' own trade logic the <30c fade, pooled by calendar date over 41–42 days, is
taker −108c/day (t = −2.00) at entry 0.5 and −74c/day (t = −1.61) at 0.7; the maker line (zero fee, filled at
the far side of the spread, including 209–308 fades on strikes with **no bid**) is −48c/day (t = −0.90) and
−14c/day (t = −0.31). KXSILVERD alone — the series the July +8.4pp came from — is taker −29/−41c per day and
maker +14/+4c per day (t = 0.31 / 0.10): the most flattering fill model gets silver to zero, not to an edge,
and its positive part is entirely the +1c-gain <5c strikes (maker sum +631c on <5c vs −2148c on ≥10c). The
observed loss rate on the fade is 8.5–11.1% against a break-even of 5.6–6.5% (mean win +5–6c, mean loss
−85c). Split-half: taker negative in both halves at 0.5; at 0.7 the first 21 days are +0.4c/ct (maker
+2.6c/ct, t = 1.2) and the last 21 days −6.1c/ct (t = −2.2) — a noisy zero with a fat left tail, not a
persistent sign. The July "+8.4pp" was computed on `n_markets=40` = **one** event-day (Jul 27) and that day
is inside the current window, so this is the original one-day sample regressing, not an OOS test that
failed. The single number that would change my mind: calendar-date pooled *maker* t ≥ +2.5 over **≥ 60
independent calendar days** across all six series, with bid = 0 strikes excluded and the fade loss rate
< 5% — none of which the ~10-week live retention can deliver (the historical endpoint can).

**T2 — monthly crypto one-touch, fade cheap touches early: NOT SUPPORTED and, on this window, the sign is
inverse; confidence medium-high on the sign, high on "untestable at n=2".** The fade is −10.6 to −10.9c/ct
(t ≈ −2.2 to −2.35 on 29 coin-months, which are really two calendar months). July was +3.5 to +6.7c/ct, August
−18.7 to −21c/ct — one BTC rally month flips it. The calibration table shows the 0–5c bucket resolving YES
7.6–9.9% of the time against an implied 1.5–2%: cheap touches were *under*priced in this window. The
apparent +22c/ct, 100%-win "favourite" result at `entry_frac=0.5` is an artefact of outcome-conditioned
entry timing (YES markets close early, so 0.5×life lands mid-run-up); with a fixed calendar entry
(`--entry-days 3`) the same trade is −22c/ct at a 49% win rate. The one-touch decision cannot be made on
2 months; Kalshi's `/historical/markets` endpoint lists KXBTCMAXMON back to **January 2026** (49 markets,
7 months; touch rates Jan 2/8, Feb 0/8, Mar 3/8, Apr 4/8, May 2/8, Jun 0/8, Jul 1/8, Aug 7/28) and documents
`/historical/markets/{ticker}/candlesticks` — so the n=2 limitation is self-imposed. Number that would change
my mind: fade P&L positive in ≥ 6 of 8 months with calendar-day entry and the July-touch survivorship checked.

**T3 — VIX-lognormal fair vs KXINX/KXNASDAQ100 quotes: NOT SUPPORTED, confidence high; the harness result is
invalid as coded.** 843 of 905 KXINX markets are `strike_type='between'` (25-point ranges); `index_fair`
prices every market as P(close > floor), so on a range it always exceeds the quote and it "buys YES" on
477–539 ranges with a 4–6% win rate (t = −6 to −21). With the strike type respected the model still does
not beat the book: at the harness' 13:45Z entry the quote actually used is the **13:00Z pre-open candle**
(631 of 771 quotes), 30 minutes *older* than the 09:30 ET open the fair is built from; with the first
post-open candle (14:00Z) the corrected model is −11 to −17c/ct (t = −2.3 to −4.0) at σ-mult 0.6–1.0.
The counterparty is Susquehanna (Kalshi's designated MM "starting with indices, economics, crypto, FX",
2–3c spreads, 100k depth), and a VIX-lognormal is not a sharp reference against an options market-maker's
0DTE-derived quote. Per-strike volume of 0 (500/905 markets) is a secondary problem: a maker cannot be
filled where nobody trades. Number that would change my mind: none from this model; a fair built from SPX
0DTE option prices beating the 14:00Z quote by > 5c net on ≥ 60 days would reopen it.

---

## 1. Harness code review — what flatters the result

### 1.1 Entry quote / look-ahead
- `entry_quote` takes the last candle with `end_period_ts <= open + frac*life`. Kalshi's `yes_bid/yes_ask.close`
  at `end_period_ts` is the book at the end of the period, so within-candle look-ahead is not an issue.
  Verified on the KXSILVERD example: the book carries forward through idle hours (no trades, quotes change).
- **Outcome-conditioned entry (T2)**: `life = close_ts − open_ts` uses the *actual* close. One-touch YES
  markets close at the touch (KXBTCMAXMON-…-6500000 opened 08-01, closed 08-07 16:14; NO markets close
  09-01 03:59). So `frac*life` is earlier in calendar time for YES than for NO markets, and for the FAV side
  0.5×life sits in the middle of the run-up to the touch. Effect measured: FAV at frac=0.5 is +22c/ct,
  100% win (24 trades) vs **−22c/ct, 48.6% win with `--entry-days 3`**. The defender added `--entry-days`
  during the review; it fixes this and must be the only entry mode used for one-touch.
- **T3 entry timing**: KXINX candles end on the hour; `entry_utc=13:45` selects the 13:00Z (09:00 ET) candle
  for 631/771 markets. The fair uses the Yahoo 09:30 ET open. The model therefore knows 30 minutes the
  quote does not. Measured: corrected-fair t ≈ 0 at 13:00Z vs t = −2.3…−4.0 at 14:00Z.

### 1.2 Fee model
- Series `fee_type` (from `/series/{ticker}`, not the market object where it is `null`): KXSILVERD, KXNATGASD,
  KXINX, KXNASDAQ100, KXBTCMAXMON are all `quadratic`, `fee_multiplier=1`. Kalshi's API schema defines
  `quadratic` = "General Trading Fees Table", `quadratic_with_maker_fees` = same table **plus** the Maker
  Fees section (0.25 multiplier), `quadratic_with_combo_maker_fees` = 0.5 multiplier
  ([docs.kalshi.com get-series schema](https://docs.kalshi.com/api-reference/market/get-series.md)). So the
  harness default `--maker-rate 0` is **right** for these series; `0.0175` is the correct stress value
  (0.25 × 0.07). The July-2026 fee PDF itself returned HTTP 429 from this box; secondary sources agree on
  7%·p·(1−p) taker with maker fees only on designated series
  ([marketmath](https://marketmath.io/blog/kalshi-fees-guide-2026)). Open the PDF once from a browser to close this.
- `rate·p·(1−p)` with p = the NO price for a NO buy is correct (symmetric). Per-order rounding-up to the cent is
  negligible at ≥ 100 contracts but matters at 1–10 contracts on a 1c strike (0.33c → 1c triples the fee);
  irrelevant to the sign here.

### 1.3 Maker fill assumption
- Maker fade rests NO at `100 − yes_ask`, i.e. joins the YES offer, with zero fee and a guaranteed fill at the
  entry candle. This is the ceiling case. **209–308 of the 973–1044 fade trades have `yes_bid = 0`**: there is
  no bid at all, so the maker is assumed to get lifted on a strike nobody is bidding. Even at this ceiling the
  pooled maker is ≤ 0 and silver's is +4 to +14c/day (t 0.1–0.3), carried entirely by those +1c strikes (§2.5).
- Adverse selection is real but not the binding objection: 78–79% of longshot (ask ≤ 12c) volume prints at or
  above mid (YES-buyer aggressed), so lottery demand exists; the losses come from strikes ≥ 10c that later
  went in the money (51 of 72 losses), i.e. the book was right, not from queue position.

### 1.4 Survivorship / selection
- Live `status=settled` retains ~10 weeks. For one-touch that drops YES markets that touched before ~07-15.
  For KXBTCMAXMON the historical endpoint shows July had exactly 8 markets (1 YES, closed 07-15 06:34, present
  in both listings), so BTC July is complete. **Unverified for the other 15 coins**; July shows 6 YES / 102 NO
  across all coins vs 92 / 123 in August. One `/historical/markets?series_ticker=` call per series settles it.
- `max_spread=10` and the two-sided requirement drop 6/252 and 4/252 silver markets — immaterial.
- `bid=0` is admitted by `0 <= bid < ask`; for the taker it makes a 100c NO buy (P&L 0 or −100), which is
  punitive, not flattering; for the maker it is the flattering case above.

### 1.5 Aggregation unit
- Per-series `events` = event-days; the BY DATE line pools series by calendar day, which is the right unit.
  Silver × WTI same-day taker P&L correlation is −0.11/−0.06 (n=31), so those two are effectively
  independent; **metals vs metals is the pair that matters and is not yet measurable** (gold/copper pending).
  For one-touch the true unit is the calendar month: 29 "events" = 2 observations, and the BY DATE line
  (n=2 days) correctly reports t = −0.7.
- The Polymarket FLB paper (Cardozo & Rivero-Wildemauwe, Sep 2026) shows the sign of longshot returns
  flips with the aggregation choice (−6.3c equal-weighted vs +4.1c grouped by parent event)
  ([arXiv 2609.12878](https://arxiv.org/abs/2609.12878)); the same is true here — per-strike c/ct hides that
  a ladder's losses arrive together.

### 1.6 Index fair value (bug)
- `index_fair` skips `floor is None` (drops the 31 `less` markets) and computes `100·N(d)` = P(close > floor)
  for everything else, including the 843 `between` markets (width 25 index points, fair ≈ 5–15c ATM). It
  therefore reports `fair − ask > 5` on essentially every range and buys YES: 477–539 trades, 0 NO trades,
  4–6% win. Fix: `between → P(>floor) − P(>cap)`, `less → 1 − P(>cap)`.
- `sigma_mult` is fitted on the same 30 days it is scored on.

### 1.7 Multiple comparisons
- The commodity list was chosen in July because those series showed the largest positive numbers on **one
  event-day each** (`flb_regime.n_markets = 40` = one daily ladder; KXWTI, measured the same way, was
  −17.4pp "inverse"). Series × entry-frac (0.5/0.7) × side (fade/fav) × fill (taker/maker) × threshold is
  already 48 cells before a threshold sweep; at n = 26 days, expect |t| > 2 in 2–3 cells by chance.

---

## 2. Adversarial numbers — T1 commodity fade (KXSILVERD 34 days + KXWTI 40 days, Jul 15 → Sep 17 window)

Harness logic, `fade_max=30`, `max_spread=10`, taker 7%, maker 0 (unless stated). Earlier cuts on the
21-day silver cache gave the same signs with larger magnitudes (silver maker −7/−36c per day); the numbers
below are the larger sample.

### 2.1 Per-event-day P&L distribution (cents per 1 contract per strike, summed per day)

| entry_frac | unit | n days | mean | sd | t | worst day | p10 | median | best | neg days | worst / median day |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.5 | KXSILVERD taker | 34 | −29 | 257 | −0.65 | −1222 | −316 | +73 | +129 | 11 | 17× |
| 0.5 | KXSILVERD maker | 34 | +14 | 257 | +0.31 | −1180 | −249 | +119 | +191 | 9 | 10× (87× the mean) |
| 0.5 | KXWTI taker | 38 | −91 | 287 | −1.95 | −831 | −607 | +62 | +193 | 13 | 13× |
| 0.5 | KXWTI maker | 38 | −64 | 285 | −1.37 | −788 | −566 | +85 | +234 | 13 | 9× |
| 0.5 | ALL by calendar date taker | 41 | −108 | 345 | −2.00 | −1153 | −635 | +62 | +292 | 17 | 19× |
| 0.5 | ALL by calendar date maker | 41 | −48 | 339 | −0.90 | −1094 | −585 | +87 | +372 | 16 | 13× |
| 0.7 | KXSILVERD taker | 34 | −41 | 253 | −0.94 | −1232 | −246 | +71 | +113 | 12 | 17× |
| 0.7 | KXSILVERD maker | 34 | +4 | 253 | +0.10 | −1189 | −208 | +105 | +189 | 9 | 11× (279× the mean) |
| 0.7 | ALL by calendar date taker | 42 | −74 | 296 | −1.61 | −1167 | −427 | +45 | +236 | 18 | 26× |
| 0.7 | ALL by calendar date maker | 42 | −14 | 294 | −0.31 | −1101 | −353 | +74 | +306 | 14 | 15× |

Where the mean is positive (silver maker) one worst day erases 87–279 *average* days; against the median
(typical winning) day, one worst day erases 9–26 typical days everywhere. 33–43% of calendar days are net
losers.

### 2.2 Tail bound on the "98% win" claim
- Observed: 108 losses / 973 fades (11.1%) at 0.5; 89 / 1044 (8.5%) at 0.7. Clopper-Pearson 95% upper bound
  12.9% / 10.1%. Mean win +5.9c / +5.1c; mean loss −84.7c / −85.6c; **break-even loss rate 6.5% / 5.6%**.
  The observed loss rate is 1.5–2× break-even; the 98% figure is not what these ladders do at 0.5–0.7 of life.
- Even a hypothetical 0-loss 37-day sample only bounds the loss rate at ≈ 0.3% (rule of three on ~1000
  trades), but the trades are not independent: 80 of the 108 losses (0.5) are strikes ≥ 10c that crossed
  together on a trending day; the effective n is the number of trending days, not the number of strikes.

### 2.3 Split-half by date (20–21 / 21 calendar days)

| entry_frac | half | trades | win% | taker c/ct | taker mean/date (t) | maker c/ct | maker mean/date (t) |
|---|---|---|---|---|---|---|---|
| 0.5 | first | 471 | 90.9 | −2.02 | −48 (−0.67) | +0.25 | +6 (+0.08) |
| 0.5 | second | 502 | 87.1 | −6.93 | −166 (−2.07) | −4.12 | −99 (−1.25) |
| 0.7 | first | 502 | 94.2 | +0.41 | +10 (+0.19) | +2.62 | +63 (+1.23) |
| 0.7 | second | 542 | 88.9 | −6.10 | −157 (−2.16) | −3.51 | −91 (−1.25) |

Taker is ≤ 0 in every half; the maker ceiling is mildly positive in the first half at both entries and
clearly negative in the second. The sign does **not** hold across halves for the maker — this is a noisy
zero, and the second half (Sep) is the part with the trending days.

### 2.4 Stressed fees / fills (pooled by calendar date)

| entry_frac | stress | taker c/ct | taker t | maker c/ct | maker t |
|---|---|---|---|---|---|
| 0.5 | base (maker fee 0) | −4.55 | −2.00 | −2.01 | −0.90 |
| 0.5 | maker fee 0.0175 + 1c-worse fill | −5.49 | −2.40 | −3.12 | −1.39 |
| 0.7 | base | −2.97 | −1.61 | −0.56 | −0.31 |
| 0.7 | maker fee 0.0175 + 1c-worse fill | −3.91 | −2.11 | −1.66 | −0.91 |

(21-day cache: maker fee alone moved the maker line by −0.1c/ct; the 1c-worse fill by −1.0c/ct.) A 1c-worse
fill costs more than the maker fee because the median fade win is 1–5c.

### 2.5 Where the P&L comes from (entry_frac 0.5; 0.7 in brackets)

| slice | n | losses | taker sum (share of total) | maker sum (share) | mean gain if won |
|---|---|---|---|---|---|
| mid < 5c | 516 (625) | 11 (13) | −508c (12%) | **+631c** (+574c) | 1.23c (1.07c) |
| mid ≥ 10c | 296 (277) | 80 (66) | −3092c (70%) | −2148c (−1302c) | 17.0c (16.5c) |
| bid = 0 (subset) | 209 (308) | 4 | −400c | +84c (+249c) | 0 |

The <5c slice — 53–60% of all fades — nets +1c when it wins and −95c when it loses. It is the *only* slice
where the maker ceiling is positive, and 209–308 of those fills are assumed on strikes with no bid at all.
One bad day (11–13 losses ≈ −1000c) erases ~900 winning strikes. The "real" FLB zone (10–30c) is where the
losses are: those strikes went in the money at roughly twice their implied rate on trending days —
i.e. **no longshot overpricing at 0.5–0.7 of life in this window.**

### 2.6 Who is the counterparty (candle evidence)
- Spread at entry: 1–4c on 92–95% of silver strikes (SIG-style continuous quotes), book present in 100% of
  strikes at 0.5/0.7 of life while only 42/252 (17%) of entry candles have any trade: the two-sided book is a
  market-maker quote off Pyth spot, not resting retail orders.
- Longshot (ask ≤ 12c) flow: 78% (silver) / 79% (WTI) of traded volume prints at or above mid, so YES-buyers
  do aggress into the cheap strikes (lottery demand exists) — the mechanism is present; the MM already
  prices it. 32% of silver longshot volume prints in the final candle (settlement hour, at 0–1c).
- Median lifetime volume of a faded strike: 917 (silver) / 883 (WTI) contracts; 10% of faded strikes never
  trade. Capacity at "500 contracts/signal" would be the entire lifetime volume of a typical strike.

---

## 3. Adversarial numbers — T2 one-touch (all 16 series, Jul–Aug 2026)

| entry | side | n | events | win% | taker c/ct (t) | maker c/ct (t) | Jul c/ct (n) | Aug c/ct (n) |
|---|---|---|---|---|---|---|---|---|
| frac 0.1 | FADE | 188 | 29 | 84.0 | −10.94 (−2.20) | −8.24 (−1.78) | +6.4 (69) | −21.0 (119) |
| frac 0.5 | FADE | 196 | 29 | 86.2 | −10.58 (−2.35) | −7.88 (−1.86) | +3.5 (81) | −20.5 (115) |
| days 3 | FADE | 182 | 27 | 86.3 | −9.06 (−1.89) | −6.85 (−1.50) | +6.7 (69) | −18.7 (113) |
| days 10 | FADE | 183 | 25 | 85.2 | −10.73 (−2.12) | −8.16 (−1.67) | +3.9 (76) | −21.1 (107) |
| frac 0.5 | FAV | 24 | 9 | **100.0** | **+22.00 (+3.99)** | +27.38 (+3.60) | +33 (2) | +21 (22) |
| days 3 | FAV | 37 | 20 | 48.6 | −22.06 (−1.59) | −17.54 (−1.27) | −50 (17) | +1.8 (20) |
| days 10 | FAV | 18 | 11 | 61.1 | −3.16 (−0.19) | +1.78 (+0.11) | −27 (11) | +34 (7) |

- Calibration at entry (frac 0.5): implied 1.5% → realised 7.6% (0–5c), 7.2 → 19.0 (5–10c), 14 → 21 (10–20c),
  24 → 73 (20–30c). Every longshot bucket is *under*priced in this window: inverse FLB, the same sign the
  July regime table found for KXBTCMINMON.
- The FAV row at frac 0.5 is the outcome-conditioned entry artefact (§1.1); the harness' own `--entry-days`
  removes it. Do not cite the +22c/ct.
- Two calendar months, one of which contains a +30% BTC move that touched 7 of 8 August strikes and forced
  12 new strikes at 85k–132.5k on 08-21. n=2 months cannot say anything about a monthly lottery; the
  historical endpoint gives Jan–Aug (8 months) for the cost of ~8 listing calls plus candlesticks.
- Volume: single strikes carry 100k–1.8M contracts (KXBTCMAXMON-…-6750000: 1.8M), so capacity is not the
  gate; edge is.

---

## 4. Adversarial numbers — T3 index (KXINX, 30 days; KXNASDAQ100 not pulled)

| σ-mult | quote used | fair as coded (P > floor) | fair with strike_type |
|---|---|---|---|
| 0.6 | 13:00Z (pre-open) | 477 trades, all YES, win 5.7%, −2.15c/ct, t = −8.3 | 31 trades, 20 days, win 52%, −3.9c/ct, t = −0.6 |
| 0.6 | 14:00Z (post-open) | 412 trades, win 4.1%, −3.3c/ct, t = −6.4 | 38 trades, 21 days, win 34%, **−13.4c/ct, t = −2.3** |
| 0.8 | 13:00Z | 508 trades, win 5.3%, −2.6c/ct, t = −15.0 | 53 trades, 27 days, win 70%, −0.6c/ct, t = −0.1 |
| 0.8 | 14:00Z | 435 trades, win 4.1%, −3.3c/ct, t = −5.9 | 42 trades, 22 days, win 43%, **−17.4c/ct, t = −4.0** |
| 1.0 | 13:00Z | 539 trades, win 5.0%, −2.8c/ct, t = −21.1 | 68 trades, 27 days, win 71%, −4.6c/ct, t = −1.3 |
| 1.0 | 14:00Z | 453 trades, win 4.2%, −3.1c/ct, t = −6.6 | 46 trades, 23 days, win 59%, −11.5c/ct, t = −2.6 |

- Strike types: 843 between / 31 greater / 31 less. 500 of 905 markets have zero lifetime volume; every
  strike the *corrected* fair wanted to trade had volume (they are the near-the-money ranges), so
  "volume = 0 kills T3" is true of the ladder but not of the specific trades — the edge kills T3 first.
- Reading: the model looks flat only when its quote is 30 minutes stale relative to its own inputs; against
  a contemporaneous quote it loses 11–17c per contract. That is what "the book is sharper than a
  VIX-lognormal" looks like in data. A 6.5-hour open-to-close window has an intraday U-shaped variance
  profile, an overnight/announcement component that VIX (30-day, includes VRP) does not separate, and fat
  tails at 25-point granularity; SIG quotes these off listed SPX 0DTE options, which price all of that.

---

## 5. Literature / external — is this already arbitraged?

- **FLB exists on Kalshi, across categories, and is fading.** Bürgi, Deng & Whelan, *Makers and Takers: The
  Economics of the Kalshi Prediction Market* (2025; [PDF](https://www.karlwhelan.com/Papers/Kalshi.pdf)):
  transaction-level data 2021–Apr 2025, contracts open ≥ 24h with ≥ $1,000 volume; "investors who buy
  contracts costing less than 10c lose over 60 percent of their money"; the price coefficient ψ is
  significant in every category incl. Financials (0.032) and Crypto (0.058) (Table 8); by year ψ falls to
  0.021 (p < 0.1) in 2025 — "some evidence of a weakening in the favorite–longshot bias" (Table 9). Makers
  earn more than takers but *both* sides' returns show the FLB pattern, i.e. being the maker does not by
  itself capture it. They explicitly exclude markets open < 24h (hourly crypto/index), so nothing in that
  paper speaks to KXINX-type intraday ladders. Verified against the PDF text.
- **Aggregation flips the sign.** Cardozo & Rivero-Wildemauwe, *The Favorite–Longshot Bias in Prediction
  Markets: Evidence from Polymarket* (Sep 2026, [arXiv 2609.12878](https://arxiv.org/abs/2609.12878)):
  588M trades; longshots lose 6.3c/$ equal-weighted but *gain* 4.1c/$ when grouped by parent event; robust
  in Crypto and Politics, absent in Sports, and in Finance "concentrated in the dollars invested rather than
  broadly distributed across listed markets". Verified against the abstract/HTML.
- **The counterparty on index/crypto ladders is an options market-maker.** Kalshi, *Liquid Prediction
  Markets are (finally) here* (Apr 2024, [news.kalshi.com](https://news.kalshi.com/p/liquid-prediction-markets-are-finally-here)):
  Susquehanna "committed to providing liquidity in various markets, starting with indices, economics,
  crypto, FX", targeting 100,000-contract depth, 2–3c spreads, 98% availability. Kalshi's market-maker
  program grants "reduced fees and certain adjusted position limits" for "consistent, two-sided liquidity"
  ([help.kalshi.com](https://help.kalshi.com/en/articles/13823819-how-to-become-a-market-maker-on-kalshi));
  the Liquidity Provider Program pays Designated Liquidity Providers per Incentivized Series via auction
  ([help.kalshi.com](https://help.kalshi.com/en/articles/15410219-liquidity-provider-program)). Verified.
  Implication for T1/T3: the 1–4c two-sided quotes on 100% of commodity strikes and on every KXINX range
  are a professional's quote off the settlement source (Pyth spot for KXSILVERD/KXNATGASD per the series'
  `settlement_sources`; the S&P close for KXINX). Fading their longshot offer at 0.5–0.7 of life is trading
  against their delta-hedged inventory, not against retail. Retail longshot demand *does* hit these books
  (§2.6), but the MM has already priced it into the offer; what remains for a second seller is the tail.
- I found **no** paper documenting FLB on commodity or crypto *ladder* binaries specifically as
  arbitraged; the evidence above is (a) FLB on Kalshi is real but shrinking in 2025, (b) its sign depends on
  grouping, and (c) the ladders in question are MM-quoted. That is consistent with the data here: cheap
  strikes are quoted at fair-or-cheap, not rich.

---

## 6. Top objections ranked

1. **T1 is ≤ 0 on its own harness** — taker negative at both entry fractions and in every half-window
   (pooled t −2.0 / −1.6); the maker *ceiling* (no fee, far-touch fill, no-bid strikes filled) is −0.9 / −0.3
   pooled and +0.3 / +0.1 on silver alone, with all of silver's positive maker P&L in +1c-gain strikes; loss
   rate 1.5–2× break-even; the July +8.4pp was one event-day that sits inside this window. (Pending:
   gold/copper/natgas/brent; if one is positive, that is the multiple-comparisons draw, not a confirmation.)
2. **T3's harness is wrong for 93% of its markets** (range priced as one-touch-above) and its "13:45Z" quote is
   the 09:00 ET pre-open candle; with both fixed the model loses to the book with t ≈ −2 to −4.
3. **T2 has n = 2 months, an outcome-conditioned entry that manufactures a 100%-win favourite result, and an
   inverse sign on the fade** — while the historical endpoint that would give 8 months was not used.

Supporting: the maker fill is modelled at the ceiling (no fee, fill at the far touch, 24–34% of fades on
strikes with no bid) and is still negative; the effective n for ladders is trending days, not strikes.
