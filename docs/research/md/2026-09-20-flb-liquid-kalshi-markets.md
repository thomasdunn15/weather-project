# Can the favourite-longshot fade give scalable edge in liquid Kalshi markets? (commodity ladders, crypto one-touch, index ranges)

*2026-09-20 · status: final (critic + defender reviewed)*

## Question
The live Miami weather edge is real but book-capped (~500 contracts/signal). The operator asked whether
medium/high-volume Kalshi markets can carry a scalable edge. Prior work (July 2026) killed every speed-based
strategy for a retail participant and left one behavioural structure standing: the favourite-longshot bias (FLB)
fade. Three leads were carried forward from that work and are tested here, event-level and net of fees:

- **T1 — daily commodity ladders** (KXSILVERD, KXCOPPERD, KXGOLDD, KXNATGASD, KXBRENTD, KXWTI): fade <30c
  longshots (buy NO) / buy ≥50c favourites, hold to settlement.
- **T2 — monthly crypto one-touch** (KX{BTC,ETH,SOL,XRP,DOGE,HYPE,BNB,ZEC}{MAX,MIN}MON): fade cheap
  "will it ever touch X this month" contracts early in the month.
- **T3 — daily S&P 500 / Nasdaq-100 close ladders** (KXINX, KXNASDAQ100): a VIX-lognormal fair beats the
  Kalshi quote by more than fees + spread.

A critic agent and a defender agent reviewed the harness and the theses independently (their reports:
`docs/research/critic_flb_liquid.md`, `docs/research/defender_flb_liquid.md`); this paper adjudicates.

## TL;DR / Verdict
**No. None of the three leads gives a harvestable edge, let alone a scalable one — high confidence on the
sign, medium on magnitude.** Across ~14k commodity-ladder strikes (127 settlement days, Mar → Sep 2026),
939 crypto one-touch strikes (8 months) and ~1.8k index strikes (48 days), realised outcomes match the Kalshi
price to within the bid-ask spread: longshots are calibrated (or, at the extremes, *under*-priced), the
market's Brier score beats a VIX-lognormal fair, and every taker line is ≤ 0. The only positive numbers are
maker "ceilings" that assume a zero-fee fill at the far touch on every strike; the pre-registered
walk-forward on the one t > 2 cell failed on all three criteria, the defender's pre-registered fade test
failed on its held-out half, and a strict fill rule shows the fills that actually arrive are the losers.
The July "robust FLB" readings were one settlement day (commodities) and one month (one-touch) inside a
window that has since reversed. Biggest caveat: five months of a calm-to-trending commodity tape and one
crypto rally are not a full cycle — but that cuts against a premium-selling strategy, not for it.


## Methods & Data
**Read-only, public API only.** No DB writes, no live trading, no config change. Everything runs from the
research worktree `~/wt-flb-liquid` (branch `research/flb-liquid-markets`, uncommitted).

**Harness** — `scripts/analysis/flb_liquid_backtest.py` (stdlib only, self-test included):

- `pull --group {commodities,onetouch,index}` pages every settled market of each series from
  `GET /markets?status=settled`, then fetches the market's candlesticks (1-min / hourly / daily by life
  length) and caches one JSON record per market in `data/research/flb_liquid/<SERIES>.jsonl`
  (`[end_ts, yes_bid_c, yes_ask_c, mean_trade_price, volume, open_interest]` per candle).
- `run --group … --entry-frac f` takes, for each market, the **last** candle whose end timestamp is at or
  before `open + f·life` with a two-sided book (no look-ahead; Kalshi candles carry the resting book
  forward through idle periods, so a candle's close bid/ask is the live book at that instant). Mid < 30c →
  fade (buy NO); mid ≥ 50c → buy YES; 30–50c → no trade. Two fill models bracket reality: **taker** pays
  the touch (NO at 100−yes_bid, YES at yes_ask) and the 7 % taker fee; **maker** rests at the far touch
  (NO at 100−yes_ask, YES at yes_bid) and pays the series' maker fee. One contract per market. Fee =
  rate·p·(1−p) per contract, continuous (Kalshi rounds per order, negligible at size).
- **Aggregation unit = event** (one settlement day for a ladder, one coin-month for one-touch): P&L is
  summed across the strikes of an event and the t-statistic is on per-event sums. "By date" additionally
  pools every series settling on the same calendar day, because metals and energies move together and
  that is the true independent unit for a book that fades all of them.
- `index-fair` prices each KXINX / KXNASDAQ100 strike with a zero-drift lognormal using the day's cash
  open (Yahoo `^GSPC`/`^NDX`) and the VIX / VXN open scaled to a one-day sigma (× `sigma_mult`), takes the
  Kalshi book at 13:45 UTC (15 min after the cash open), and trades when |fair − touch| > `thr`.

**Fees.** Every series here reports `fee_type = quadratic`, `fee_multiplier = 1`. Kalshi's help-centre
Fees article states the taker fee is ⌈0.07·C·P·(1−P)⌉ per order and that maker fees apply only "in some
cases" (those series carry `fee_type = quadratic_with_maker_fees`, e.g. KXINXY, KXH100MON — none of the
series tested). The harness therefore defaults to maker rate 0 and stresses 0.0175.

**Data window — the binding constraint.** Kalshi's public API retains only the trailing ≈9–10 weeks of
settled markets. On 2026-09-20 the earliest retrievable settled close was **2026-07-15 for every series**;
June one-touch markets that the July sync had recorded now return 404 on `/markets/{ticker}` and on
candlesticks (only `/events` still lists their tickers). Consequences:

| lead | usable history | independent units |
|---|---|---|
| T1 commodities | 2026-07-15 → 09-17 | 37 settlement days/series (KXWTI 47), 20–70 strikes each |
| T2 one-touch | July + August 2026 coin-months only (September NO-markets still open ⇒ the settled list for September is survivorship-biased toward early-closed YES touches; excluded) | 2 months × 16 series |
| T3 index | 2026-07-15 → 09-18 | ≈48 settlement days, 30 strikes each |

The "deep re-sync to 50–100 event-days" that the July paper asked for is therefore impossible from public
data; 37 days is the ceiling, and it moves forward one day per day. Anything longer needs a forward
collector.

**Prior (July 2026) regime measurement, for reference** (`flb_regime` table, mature-window implied vs
realised, one week / one month of events):

| series | n | <30c longshot mass | longshot overpricing (pp) | verdict then |
|---|---|---|---|---|
| KXBTCMAXMON | 15 | 93 % | +2.4 | weak |
| KXBTCMINMON | 16 | 69 % | −11.2 | inverse |
| KXSOLMAXMON | 15 | 87 % | +6.2 | present |
| KXXRPMAXMON | 15 | 87 % | +8.8 | present |
| KXSILVERD | 40 | 40 % | +8.4 | present |
| KXCOPPERD | 40 | 75 % | +9.4 | present |
| KXGOLDD | 40 | 45 % | +6.0 | present |
| KXNATGASD | 40 | 42 % | +18.1 | present |
| KXBRENTD | 40 | 10 % | +16.6 | present |

Note the July memory summary ("robust one-touch FLB") overstated this: BTC was weak, BTC-min inverse, and
each number rests on ≈15 strikes of essentially one month.

## Internal Findings
### Liquidity structure (public `/markets`, settled, 2026-07-15 → 09-18; volume = contracts)

| series | settled mkts | events | strikes/event | median vol/strike | median vol/event |
|---|---|---|---|---|---|
| KXSILVERD | 1,498 | 37 | 40 | 353 | 59,738 |
| KXCOPPERD | 1,868 | 37 | 50 | 224 | 54,323 |
| KXGOLDD | 1,500 | 37 | 40 | 901 | 157,637 |
| KXNATGASD | 2,910 | 37 | 70 | 219 | 86,917 |
| KXBRENTD | 910 | 37 | 20 | 3,414 | 120,026 |
| KXWTI | 1,490 | 47 | 30 | 6,765 | 536,964 |
| KXINX (S&P daily) | 1,440 | 48 | 30 | **0** | 38,927 |
| KXNASDAQ100 | 1,440 | 48 | 30 | **0** | 11,738 |
| KXINXU (S&P hourly) | 2,400+ | 40/wk | 60 | 4 | 93,110 |
| KXBTCD (BTC hourly) | 2,400+ | 13/day | 188 | 0 | 972,242 |
| KXBTCMAXMON single strike (Aug, 70k) | — | — | — | 736,268 | OI 297k |
| KXHIGHMIA (live Miami, baseline) | 200 | 34 | 6 | 24,591 | 152,480 |

The index-ladder volume is in the **hourly** and up/down markets (speed products, already classed
HFT-gated), not in the daily close ladder: the daily ladder's median strike never trades. The one-touch
crypto strikes are the only genuinely deep books in the set.

### T2 — monthly crypto one-touch: calibrated, not overpriced (Jan → Aug 2026, 16 series, 91 coin-months)

The `/historical/markets` endpoint (found by the critic) extends the one-touch sample from 2 to 8 elapsed
months. Entry is a **fixed calendar day** after listing (day 2 / day 7), never a fraction of each market's
own life: one-touch YES markets close at the touch, so "half-life" entries sit inside the run-up to the
touch and manufacture a spurious 100 %-win favourite result (+22c/contract at frac 0.5 → −22c at day 3).
Strikes with no YES bid are excluded (`--min-bid 1`): a maker "fill" on a strike nobody bids is fiction.

| entry | fades | coin-months | implied touch % | realised touch % | win % | taker ¢/ct | maker ¢/ct (fee 0) | per-month taker mean / sd / t | per-month maker mean / sd / t | worst month |
|---|---|---|---|---|---|---|---|---|---|---|
| day 2 | 396 | 91 | 10.4 | 11.6 | 88.4 | −3.07 | +0.03 | −152 / 776 / −0.55 | +2 / 762 / 0.01 | −1,964 ¢ (Aug) |
| day 7 | 328 | 84 | 10.2 | 9.8 | 90.2 | −1.73 | +2.20 | −71 / 610 / −0.33 | +90 / 628 / 0.41 | −1,545 ¢ (Aug) |

Per calendar month (day-2 entry, 1 contract per faded strike): Jan −273, Feb +95, Mar +401, Apr +139,
May −123, Jun −6, Jul +518, **Aug −1,964** (24 of 60 fades lost as BTC/SOL/XRP rallied through their
strikes). Seven months of premium ≈ one bad month. Calibration by implied bucket at day 2: 0–5c strikes
touched 7.8 % of the time (implied 2.8 %) — the cheapest contracts are **under**-priced; 5–30c strikes are
within ±3pp of implied. The favourite side (buy ≥50c YES) loses 15–22 ¢/contract (t −2.1 to −2.7).

Reading: the July "one-touch FLB" was one month (June) of a series that, over eight months, is priced at
or below the realised touch rate. There is no premium to sell; a seller collects ~1–3 ¢ a month per
contract as maker and hands back a year of it in a trending month. The MAX/MIN split does not rescue it:
MIN (downside-touch) fades are the profitable rows in most months, but Jan and Aug hit them too.

### T3 — index close ladders vs a VIX-lognormal fair: the book is sharper (Jul 15 → Sep 18, 48 days each)

The critic caught two defects in the first cut of `index-fair`: 1,344 of the 1,440 markets per series are
25-point **ranges** (`strike_type = between`), which the first version priced as "above floor", and its
"13:45Z" quote resolved to the 13:00Z pre-open candle while the fair used the 09:30 ET open. The corrected
version prices `greater` / `less` / `between` properly, takes the Kalshi book at the **14:00Z** candle (the
first hourly candle after the cash open) and the S&P / Nasdaq-100 and VIX / VXN levels from the Yahoo
30-minute bar opening at that same instant, and scales VIX to the remaining 6 hours of the session times
`sigma_mult`. Brier score of the fair vs the market mid over every two-sided strike is the threshold-free
statistic; trades fire when |fair − touch| > `thr`.

| σ-mult | series | strikes | mean fair / mid / realised | Brier fair | Brier market | thr 3c: trades, win %, taker ¢/ct, maker ¢/ct, per-day t (taker / maker) | thr 6c: same |
|---|---|---|---|---|---|---|---|
| 0.5 | KXINX | 851 | 3.9 / 4.8 / 3.9 | 0.0295 | **0.0288** | 45, 51 %, −1.9, +2.9, −0.30 / +0.48 | 16, 56 %, −6.9, −2.3, −0.60 / −0.20 |
| 0.5 | KXNASDAQ100 | 913 | 4.0 / 5.0 / 3.8 | 0.0309 | 0.0309 | 20, 80 %, +5.6, +10.4, +0.67 / +1.24 | 4, 100 %, +25.1, +30.8, n=4 |
| 0.7 | KXINX | 851 | 4.0 / 4.8 / 3.9 | 0.0312 | **0.0288** | 74, 39 %, −8.9, −4.4, **−2.50** / −1.27 | 34, 62 %, −7.2, −1.8, −0.92 / −0.23 |
| 0.7 | KXNASDAQ100 | 913 | 4.0 / 5.0 / 3.8 | 0.0321 | **0.0309** | 56, 68 %, −10.7, −5.8, **−2.48** / −1.33 | 30, 77 %, −1.8, +3.0, −0.26 / +0.46 |
| 0.9 | KXINX | 851 | 4.0 / 4.8 / 3.9 | 0.0324 | **0.0288** | 112, 39 %, −6.9, −2.7, **−2.80** / −1.10 | 49, 61 %, −8.1, −2.6, −1.61 / −0.54 |
| 0.9 | KXNASDAQ100 | 913 | 4.0 / 5.0 / 3.8 | 0.0331 | **0.0309** | 91, 71 %, −9.3, −4.3, **−3.39** / −1.57 | 53, 72 %, −7.9, −2.9, −1.66 / −0.61 |

The market mid has the lower Brier score in 5 of 6 cells and ties the sixth. The only non-negative cells
are at σ-mult 0.5 — chosen by looking at these same 48 days — and rest on 20–45 trades with t ≤ 1.2. The
ladder as a whole is ~1c rich (mean mid 4.8–5.0c vs 3.8–3.9 % realised), i.e. a small favourite-longshot
tilt that sits inside the 7 % taker fee at these prices. Liquidity confirms who quotes it: the median
strike in these ladders never trades; the volume is in the hourly / up-down products, which are the
speed markets already classed as HFT-gated. A retail VIX-lognormal does not beat an options market-maker's
quote on a 6-hour window, and there is nothing to scale into even if it did.

### Pre-registration — T1 walk-forward (written 2026-09-20 18:03Z, before any March–July commodity candle was analysed)

On the live window (2026-07-15 → 09-17, four complete series) eight cells were examined: {fade, favourite}
× entry_frac {0.5, 0.7} × {taker, maker}. The only cell above t = 2 is **favourite / maker / 0.7**
(+3.07 ¢ per contract, per-day t = 2.51, 47 days). Taker in the same cell is +0.60 ¢ (t = 0.50). This is the
in-sample pick. The disjoint test set is the `/historical/markets` window **2026-03-22 → 07-14** for the
same series (≈ 60 settlement days each), which had not been pulled or looked at when this block was
written. **Pass** = per-day maker mean > 0 with t ≥ 2 on the test window **and** taker mean ≥ 0 (a maker
edge that vanishes at the touch is spread capture, i.e. market-making, not mispricing) **and** worst
test-window day > −3 × mean day. Fade cells are not carried forward: they are ≤ 0 in every live-window
cut. One look; no re-tuning of frac or thresholds on the test window.

### T1 — daily commodity ladders, live window (2026-07-15 → 09-17, six series, 10,246 settled strikes, 46–47 settlement days)

`entry_frac` 0.5 / 0.7 (≈ 03:00 / 10:00 ET on settlement day of a 36-hour market), `max_spread` 10c,
`min_bid` 0 or 1, one contract per strike, pooled **by calendar date** across all six ladders.

| side | frac | min bid | strikes | days | implied % | realised % | win % | taker ¢/ct | maker ¢/ct | per-day taker mean / sd / t | per-day maker mean / sd / t | worst day | losing days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fade <30c | 0.5 | 0 | 4,555 | 46 | 6.7 | 6.8 | 93.2 | −1.62 | +1.13 | −160 / 750 / −1.45 | +112 / 761 / 1.00 | −2,567 | 24 / 46 |
| fade <30c | 0.5 | 1 | 2,759 | 46 | 10.4 | 10.8 | 89.2 | −2.31 | +0.91 | −139 / 695 / −1.35 | +54 / 713 / 0.52 | −2,567 | 24 / 46 |
| fade <30c | 0.7 | 0 | 4,645 | 47 | 5.8 | 5.8 | 94.2 | −1.36 | +1.11 | −135 / 685 / −1.35 | +109 / 695 / 1.08 | −2,428 | 20 / 47 |
| fade <30c | 0.7 | 1 | 2,544 | 47 | 9.8 | 10.1 | 89.9 | −2.05 | +0.90 | −111 / 622 / −1.22 | +49 / 636 / 0.52 | −2,332 | 20 / 47 |
| fav ≥50c | 0.5 | – | 4,155 | 47 | 87.1 | 87.7 | 87.7 | −1.09 | +1.69 | −97 / 985 / −0.67 | +150 / 979 / 1.05 | −2,758 | 21 / 47 |
| fav ≥50c | 0.7 | – | 4,155 | 47 | 88.6 | 90.0 | 90.0 | −0.19 | +2.47 | −17 / 758 / −0.15 | +218 / 762 / **1.96** | −2,093 | 20 / 47 |

**The longshots are not overpriced.** Realised hit rates equal implied to within 0.5pp in every fade cell
(6.7 → 6.8, 9.8 → 10.1). The July "+6–18pp overpricing" per series was one settlement day each, inside this
window. Only the sub-10c slice shows a residual tilt (implied 4.5 %, realised 3.6 %, n = 1,572): there the
maker ceiling earns +2.1 ¢/ct (t 1.86) by collecting a 1–4c gain 96 % of the time, and the taker still
loses (−0.4 ¢). The fade is negative as a taker in every cell and the "maker" line is spread capture, not
mispricing: with the 1.75 % maker-fee stress and a 1c-worse fill it is −0.26 ¢/ct.

Per series at 0.7 / min-bid 1 (taker, maker ¢/ct): fade — copper +1.1 / +3.9, natgas −0.7 / +3.2, silver
−1.8 / +1.1, gold −1.6 / +0.9, brent −4.4 / −1.8, WTI −6.1 / −4.0; favourite — WTI +2.6 / +4.6, silver
+0.2 / +3.2, brent +0.6 / +3.4, gold −0.5 / +1.9, copper −1.3 / +0.9, natgas −4.0 / +0.1. No series is
positive as a taker on both sides; the metals' maker rows are the 1–3c spread.

**Favourites are the one cell above t ≈ 2 — and it is the eighth look.** Buying ≥50c YES at 0.7 of life
as a maker (rest at the bid, zero fee, 100 % fill) earns +2.47 ¢/ct, per-day t 1.96 over 47 days;
+1.31 ¢ (t 1.05) under the fee + slippage stress; the same trade as a taker is −0.19 ¢ (t −0.15).
Split-half on the live window: first 23 days +352 ¢/day (t 2.37), last 24 days +101 ¢/day (t 0.62).
Fill reality: only 15 % of favourite entry hours contain any trade printing at or below the bid
(median 93 contracts when they do), so the assumed fill happens on roughly one strike in seven.
The verdict on this cell is deferred to the pre-registered March–July test above; on the live window it is
consistent with spread capture at a modest fraction of the modelled size.

**Capacity (ceiling arithmetic, live window, 25 % participation in post-entry volume on the traded
strikes).** Favourite cell: ≈ 69k contracts/day across the six ladders → ≈ $1.7k/day *at the ceiling
edge and 100 % fill*; at the observed 15 % fill share ≈ $260/day. Fade <30c: ≈ 50k contracts/day →
≈ $470/day at the ceiling, ≈ $0 after the fee/slippage stress. Fade <10c: ≈ 15k contracts/day →
≈ $310/day at the ceiling. For scale, the Miami weather book is ~500 contracts/signal. The ladders are
bigger than Miami, but the per-contract number being multiplied is a spread, and the worst day in every
cell is 10–20 average days.

### T1 — pre-registered walk-forward result (one look, 2026-03-22 → 07-14, silver / copper / brent / WTI, 8,335 strikes, 80 settlement days)

| criterion | required | observed | result |
|---|---|---|---|
| (i) maker per-day mean > 0 and t ≥ 2 | — | +47 ¢/day, sd 512, **t = 0.82** (+1.18 ¢/ct, 3,180 trades) | fail |
| (ii) taker per-day mean ≥ 0 | — | **−87 ¢/day**, t −1.58 (−2.18 ¢/ct) | fail |
| (iii) worst day > −3 × mean day | > −141 ¢ | **−2,224 ¢** (47 × the mean day); 35 of 80 days negative | fail |

**FAIL on all three.** Implied 87.6 % vs realised 87.4 %: favourites were not underpriced in March–July. With
the maker-fee + 1c-slippage stress the maker line is +0.01 ¢/ct. Per series (taker / maker ¢/ct): silver
−3.2 / +0.9, copper +0.3 / +3.1, brent −1.3 / +2.4, WTI −4.8 / −1.9.

**Full window, exploratory (03-22 → 09-17, same four series, 127 settlement days, 14,211 strikes):**

| cell (frac 0.7, min-bid 1) | strikes | implied % | realised % | taker ¢/ct (t) | maker ¢/ct (t) | maker Mar–Jul ¢/day (t) | maker Jul–Sep ¢/day (t) | worst maker day |
|---|---|---|---|---|---|---|---|---|
| fade <30c | 3,168 | 10.0 | 9.0 | −0.72 (−0.62) | +2.16 (1.82) | +86 (2.58) | −2 (−0.03) | −1,462 |
| fade <10c | 1,916 | 4.5 | 3.0 | +0.23 (0.26) | +2.55 (2.80) | +39 (2.21) | +42 (1.71) | −1,112 |
| favourite ≥50c | 6,056 | 88.8 | 89.7 | −0.86 (−0.94) | +2.06 (2.17) | +50 (0.88) | +184 (2.45) | −2,224 |

The picture is regime-dependent and fill-dependent. March–July is the window the July paper measured, and
there the <30c longshots really were ~1–3pp rich and the fade earned +86 ¢/day as a maker; from mid-July the
same strikes were priced at or below their hit rate and the fade earned nothing. The one line positive in
both halves is resting NO at the ask on **sub-10c** strikes: +2.5 ¢/ct at the ceiling (zero fee, 100 % fill),
+0.2 ¢ as a taker — a 1–4c spread collected 97 % of the time. The defender's strict fill rule (a resting
order counts as filled only if a later candle prints at or through it) turns that cell to **−41 ¢/day**:
the strikes that would have filled resolved YES 6.9 % of the time against 3.8 % implied, the ones that would
not have filled resolved YES 0.0 %. That is adverse selection, and it is the whole of the maker line.




## Critic / defender adjudication
Both agents worked read-only on the same cache with their own scripts (`scripts/analysis/critic_flb.py`,
`scripts/analysis/defender_flb.py`); their write-ups are in `docs/research/`. Points that changed this paper:

- **Critic, accepted:** the first `index-fair` priced 93 % of KXINX strikes (25-point ranges) as "above
  floor" and quoted them 30 minutes before the fair's own input — fixed above, and the corrected result is
  the one reported. One-touch entries at a fraction of each market's own life are outcome-conditioned
  (YES markets close at the touch) — replaced by fixed calendar-day entries. Maker fills on strikes with no
  bid are fiction — `--min-bid 1` added. The July "+6–18pp" regime numbers were one settlement day per
  series. `/historical/markets` exists and extends every window — used for T2 (8 months) and for the T1
  walk-forward.
- **Defender, accepted:** the fee semantics (maker fee 0 on `quadratic` series, per the Kalshi OpenAPI
  spec) — the harness default stands. The pre-registered T1 fade test (18 selection days, 18 configs, one
  held-out look) **failed** on the held-out 41 days: the selected config (0.7 / fade <10c / taker) made
  −59 ¢/day, t = −0.96, worst day −2,099 ¢; on a cache that had since grown to 56 held-out days it still
  failed (−27 ¢/day, t = −0.59). Under the defender's strict fill rule (a resting NO counts as filled only if
  a later candle prints at or above the resting price) the maker fade is **−41 ¢/day**, because fills are
  adversely selected: strikes that would have filled resolved YES 6.9 % of the time against 3.8 % implied,
  strikes that would not have filled resolved YES 0.0 %. Capacity is not the constraint (≈ 12.6k maker /
  9.8k taker contracts per day pooled at the selected config) — the edge is.
- **Where they disagree, and the ruling:** the defender reads the sub-10c and >90c tilts (2.5 → 1.8 %,
  97.3 → 98.3 %) as "FLB real but tiny"; the critic reads the same rows as the market maker's spread. On
  this data they are the same thing: the tilt is smaller than the 1–4c spread plus the taker fee, and it
  is only reachable by resting inside the maker's quote, where the fills that arrive are the ones that lose.
  The defender's one-touch section used only the 2 live months (n = 2, inverse sign); the 8-month
  historical result above supersedes it and reaches the same verdict without the "one regime draw" caveat.
- **Process note.** The historical pull appended older records to the shared cache while the defender's
  split was running, moving its "first 18 dates" boundary; the defender froze a snapshot
  (`data/research/flb_liquid/defender_snapshot_20260920T1828Z.tgz`) and re-ran on both. This paper's live-window
  tables filter on `close_ts ≥ 2026-07-14`, so they are unaffected; the walk-forward uses the disjoint
  March–July slice by construction.

## External Context
- **FLB on Kalshi is real, category-wide, and shrinking.** Bürgi, Deng & Whelan, *Makers and Takers: The
  Economics of the Kalshi Prediction Market* (2025, transaction data 2021 → Apr 2025, markets open ≥ 24 h
  with ≥ $1,000 volume): buyers of contracts under 10c "lose over 60 percent of their money"; the
  price-return coefficient is significant in every category including Financials (0.032) and Crypto (0.058),
  but falls to 0.021 (p < 0.1) in 2025 — "some evidence of a weakening". Makers out-earn takers, yet both
  sides' returns show the same FLB pattern: being the maker does not by itself capture it. Markets open < 24 h
  (hourly crypto / index) are excluded, so the paper says nothing about the intraday ladders. [1]
- **The sign of the longshot return depends on the aggregation unit.** Cardozo & Rivero-Wildemauwe, *The
  Favorite-Longshot Bias in Prediction Markets: Evidence from Polymarket* (Sep 2026): longshots lose 6.3c/$
  equal-weighted but gain 4.1c/$ grouped by parent event; the bias is robust in Crypto and Politics, absent
  in Sports, and in Finance "concentrated in the dollars invested rather than broadly distributed". The same
  effect drives our tables: per-strike ¢/contract hides that a ladder's losses arrive on the same day. [2]
- **The counterparty on index, crypto and commodity ladders is a professional market maker.** Kalshi's
  April 2024 announcement names Susquehanna as committed to two-sided liquidity "starting with indices,
  economics, crypto, FX" at 2–3c spreads and 100,000-contract depth; the Market-Maker Program grants reduced
  fees and adjusted position limits for continuous two-sided quotes, and the Liquidity Provider Program pays
  designated providers per incentivised series. [3][4][5] In our candles: 1–4c two-sided quotes on 92–100 %
  of commodity strikes at 0.5–0.7 of life while only ~17 % of those candles contain a trade — a quote off
  the settlement source (Pyth spot for KXSILVERD / KXNATGASD per `settlement_sources`), not resting retail.
  Retail lottery demand does hit these books (78–79 % of ≤12c volume prints at or above mid), but the
  maker has already priced it into the offer; what is left for a second seller is the tail.
- **Fees.** Kalshi's Fees article: taker fee ⌈0.07·C·P·(1−P)⌉ per order; "in some cases, markets will have
  maker fees" (0.25 × taker). The API series schema maps `quadratic` to the general table with no maker fee
  and `quadratic_with_maker_fees` to the table plus maker fees. Every series tested is `quadratic`. [6][7]
- **Our own priors.** July 2026 fast-market research (42 agents, 0/12 sources survived) and the intraday
  latency / fair-value probes established that the market reprices public information at the first tick;
  the one-touch and ladder results here extend that from "faster" to "structurally cheaper": the FLB-shaped
  *price* the July regime tool found was not a harvestable *premium* once fees, fills and the tail are in.

## Limitations & Threats to Validity
- **Window length.** Live-API history is ≈ 9 weeks; the historical endpoint extends T1 to ≈ 100 settlement
  days and T2 to 8 months. Neither contains a 2022-style commodity shock or a crypto crash; the tail the fade
  is exposed to is *under*-sampled even so. The August 2026 crypto rally is one realisation of it.
- **Independent units.** Metals and energies co-move; the "by date" pooling is the honest unit and the
  per-series rows overstate n. Same-day silver × WTI taker P&L correlation was −0.1 (critic), so energy and
  metal ladders are roughly independent of each other; metal × metal is not yet measured.
- **Fill models bracket, they do not measure.** Taker = pay the touch + 7 % fee (floor). Maker = fill at the
  far touch, zero fee, 100 % fill (ceiling). Reality for a resting favourite bid: only 15 % of entry hours
  show trades printing at or below the bid, median 93 contracts — the maker line should be read as an upper
  bound on a small fraction of the assumed size, with adverse selection on top.
- **Multiplicity.** Eight cells were examined on the live window; the single t > 2 cell is what one expects
  from eight draws. Its status rests entirely on the pre-registered March–July test.
- **T3's σ-mult is fitted in-sample**; the Brier comparison is the threshold-free statistic and the market
  wins it in 5 of 6 cells. Yahoo 30-minute bars cover only 60 days (from 07-22), so 5 index days are lost.
- **Candle semantics.** Kalshi candles carry the resting book forward through idle periods (verified on
  KXSILVERD by the critic), so a candle's close bid/ask is a live quote; the entry quote is the last candle
  at or before the target, never a nearest-neighbour that could straddle it.
- **Volume figures are contracts (`volume_fp`), not dollars**, and lifetime, not at-entry.


## Recommendation
1. **Do not build a fade or favourite harvester on Kalshi commodity, one-touch or index ladders.** No cell
   survives a realistic fill: takers lose in every cut, the maker lines are 1–3c of spread capture at t ≈ 1–2
   with adversely selected fills, the pre-registered fade test failed, and one trending day or month
   repays 7–20 average ones. Volume is not the binding constraint in these products; the price is right.
2. **Retire the "one-touch FLB" and "daily-metals FLB" leads in memory.** They were one-day / one-month
   regime readings; on 8 months and 47 days they are calibrated. Record the `/historical/markets` endpoint
   as the way to get history for any future Kalshi backtest (done in memory today).
3. **Where scalable edge would have to come from, given this and July's results:** not from a structural
   premium retail can see on a professionally quoted ladder. The remaining evidence-backed lever is breadth
   of the weather edge (more stations / venues where our forecast beats the settlement source), and any new
   candidate should first pass the same screen used here — does the market's own Brier beat ours at the
   hour we could trade? — before any harness is built. The only T1 residue worth a *cheap* live look is the
   defender's 1-lot probe (rest 1 NO at the ask on the sub-10c strikes, ≈$65/day max risk, ~15 days) to
   measure the real fill rate and adverse selection; it is a data probe, not a strategy, and the prior from
   the strict-fill simulation is negative.
4. **Config / strategy changes implied: none.** Backlog line added for the retention gotcha so the
   `expansion_scout sync` path is extended with `/historical/markets` if it is ever needed again.


## Sources
1. Bürgi, Deng & Whelan, *Makers and Takers: The Economics of the Kalshi Prediction Market* (2025) — https://www.karlwhelan.com/Papers/Kalshi.pdf (verified against the PDF text by the critic agent).
2. Cardozo & Rivero-Wildemauwe, *The Favorite-Longshot Bias in Prediction Markets: Evidence from Polymarket* (Sep 2026) — https://arxiv.org/abs/2609.12878.
3. Kalshi, *Liquid Prediction Markets are (finally) here* (Apr 2024, Susquehanna commitment) — https://news.kalshi.com/p/liquid-prediction-markets-are-finally-here.
4. Kalshi Help Center, *How to become a market maker on Kalshi* — https://help.kalshi.com/en/articles/13823819-how-to-become-a-market-maker-on-kalshi.
5. Kalshi Help Center, *Liquidity Provider Program* — https://help.kalshi.com/en/articles/15410219-liquidity-provider-program.
6. Kalshi Help Center, *Fees* — https://help.kalshi.com/en/articles/13823805-fees (taker formula; "in some cases, markets will have maker fees").
7. Kalshi API reference, *Get Series* schema (`fee_type`: quadratic / quadratic_with_maker_fees) — https://docs.kalshi.com/api-reference/market/get-series.md. The July-2026 fee-schedule PDF (https://kalshi.com/docs/kalshi-fee-schedule.pdf) returned HTTP 429 from this box.
8. Andrew Courtney, *Maker/Taker Math on Kalshi* (Sep 2025) — https://whirligigbear.substack.com/p/makertaker-math-on-kalshi (fee parabola, MM-quote reading of a symmetric book).
9. Internal: `scripts/analysis/flb_liquid_backtest.py` (`selftest`, `pull`, `pull --historical`, `run`, `index-fair`); cache `data/research/flb_liquid/*.jsonl`; pull logs `data/research/flb_liquid/pull_*.log`. Reviews: `docs/research/critic_flb_liquid.md` (+ `scripts/analysis/critic_flb.py`), `docs/research/defender_flb_liquid.md`. Prior regime numbers: `psql -d weather -c "SELECT * FROM flb_regime"` (July 2026). Public endpoints used: `GET /trade-api/v2/series?category=`, `/markets?series_ticker=&status=settled`, `/series/{s}/markets/{t}/candlesticks`, `/historical/markets?series_ticker=`, `/historical/markets/{t}/candlesticks`, `/events?series_ticker=`; Yahoo Finance chart API (`^GSPC`, `^NDX`, `^VIX`, `^VXN`, 30-minute bars).
