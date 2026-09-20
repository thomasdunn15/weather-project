# Tipster log (#4) + thin-tier tennis singles calibration (#1) — pre-registration

Adjudicated 2026-09-17 by tdunn-5c from the critic (tdunn-95) and defender (tdunn-4a) finals —
both GO-WITH-CHANGES, converged. **T_start for #4 = the commit time of this file.** Nothing about
outcomes has been analysed for either test. Do not change thresholds after seeing data.

Context: the user's Kalshi settlements 09-06→09-16 — parlays 17 bets +$3,180 (exact luck p = 0.011,
two long shots = all of it), tennis singles −$469, other singles −$419. The broad parlay-mispricing
study was ruled NO (liquid independent-leg combos fill at Π(leg mids), ratio 0.999, n=60).

---
## #4 — Tipster log: is the tailed flow beating its own prices?

**Label:** "user discretionary edge". The user does not tail every pick, so this measures the bets
the user chose and executed. It becomes a test of the tipster only if the user logs every tipster
pick (taken or not) externally, starting before those picks settle.

**Cohort:** the first **60 markets** whose first filled order has `created_time ≥ T_start`, in the
user's Kalshi account, series ≠ KXHIGH*. Orders on one market are aggregated (they share an outcome).
Fills are counted by `fill_count_fp`. Markets exited before settlement are excluded and counted.
Void/scalar results are excluded and counted. The 09-06→T_start selection period is REPORTED ONLY,
never pooled.

**Primary statistic:** the constant-ROI score S = Σ (y − p)/(1 − p) over cohort markets. This is the
score test of true win probability q = p(1 + r) at r = 0. One-sided Monte Carlo p-value (≥200k draws)
under the null.

**Null probability p per market (the no-skill price):**
- Singles: the market's own two-sided candlestick mid at the fill minute. For thin-tier tennis series,
  calibrate with #1's pooled (α, β) if #1 runs, taking the CI edge most generous to no-skill for that
  bet's side.
- Combos: simulate at LEG level. Each leg is Bernoulli(leg mid at the fill minute, two-sided quote
  required), so combos sharing a leg are dependent in the null. Legs without a usable quote are
  simulated jointly via connected components of combos sharing those legs, with p = the combo's own
  fill price.

**Reported alongside:** the probability-point version Σ(y − p), gross and net P&L from settlements,
and parlays-only / singles-only splits.

**Single look:** when the 60th cohort market settles, or on 2026-11-30 with whatever has settled.
**SKILL-EVIDENCE** iff p < 0.05 AND realised net P&L > 0. Otherwise **NOT-DISTINGUISHABLE**.

**Power, stated before any cohort data (reviewers' computation; to be re-verified by simulation from the
selection-period price/stake profile and appended):** N=60 gives ~80% power only at roughly **+50% ROI**
on the score (the gross-P&L statistic had ~27% at +50%). **+10% ROI needs N ≈ 876 (~10 months).** A
NOT-DISTINGUISHABLE at N=60 therefore rules out only a very large edge.

### #4 AMENDMENT (2026-09-20, pinned before any cohort outcome was examined)

Debate: critic tdunn-b0, defender tdunn-25, adjudicated tdunn-23. Proposal was a closing-line-value
secondary. **CLV as proposed is REJECTED; two leg-level secondaries are adopted in its place.**

**Why CLV-vs-fill is dead (critic, measured).** Combo markets have no independent quote stream —
candles exist only where trades happened (22 randomly sampled resolved combos: 0 trades, 0 candles,
bid=ask=0; 4 traded combos: 1–2 trades → 1–2 two-sided candles). So the "last pre-match mid" on a
combo is either absent or *is the print from the tipster's own fill hour* — circular. CLV would have
scored only singles, which are the losing half, and been silent on the parlays that are 100% of the
profit.

**What survives: both reviewers independently moved to the LEG level, which also dissolves the
self-impact objection** — the tipster trades the combo, not the leg markets, so leg statistics carry
no footprint from his own order. Both are computed from data the primary's null already requires.

- **SECONDARY-A — leg outcome score (critic).** S_leg = Σ over legs (y_i − p_i)/(1 − p_i), p_i = the
  leg's two-sided candle mid at the ticket's fill minute, y_i the leg's own settlement. Every leg
  settles regardless of whether the ticket won. Inference by bootstrap **clustered by ticket**, with
  legs shared across tickets resolved by connected component as in the primary null. Gives 2–16×
  the observations, measures realised money rather than a proxy, and is directly actionable: if his
  legs beat their own prices, the executable trade is the legs, skipping the stacked combo fee.
- **SECONDARY-B — leg drift (defender).** D_leg = (leg mid at detected match start) − (leg mid at the
  ticket's fill minute), signed in the direction the ticket needs. Mid-to-mid, so no entry-side
  half-spread bias. Measured variance on 53 thin-tier markets: sd 6.03¢ at a 3h lead vs sd(outcome)
  34.9¢ — **9–34× less variance**. This is the information test: if his edge is local knowledge the
  market absorbs before start, D_leg sees it while outcomes are still noise.

**D_leg is scored against a measured control, never against zero** (defender's condition; adopted).
Pre-registered controls: (i) matched contemporaneous fills in thin-tier markets he did not pick,
matched on series, price decile and time-to-start bucket; (ii) a placebo window on his own legs
*before* the pick was published. Drift, entry-side bias and follower flow each produce positive raw
drift with zero information, and the user's own tailing is part of that flow.

**Start detection** uses #1's OI-inflection detector with the 6h staleness cap. Measured detection
rate on the #1 universe: KXITFMATCH 92.8%, KXITFWMATCH 97.5%, **KXWTACHALLENGERMATCH 93.5%** — this
resolves the reviewers' factual dispute; the critic's "0 detections on Challenger" was the old ATP
gate's KXATPCHALLENGERMATCH, a different series. Cohort detection rate is reported and undetected
legs are dropped and counted. Book depth at start is reported alongside D_leg, since information
without depth is not realisable.

**Both secondaries are NON-DECISIVE.** The SKILL-EVIDENCE / NOT-DISTINGUISHABLE verdict remains the
ticket-level primary alone. Joint rule, pinned now: a secondary may only ever downgrade confidence
(primary positive + both secondaries null → report as **SKILL-EVIDENCE, UNCORROBORATED**), never
create it. Secondary thresholds: p < 0.01 each (guarding family-wise error across three endpoints).

**Honest power (defender's own computation).** The secondaries do NOT rescue +10% ROI at N=60 — that
still needs ~223 tickets even at 6¢. They move the detectable band from ~+96% ROI (outcome test at
10¢) to roughly **+19–39%**: from "a preposterous tipster" to "an exceptional but possible one".

**Known asymmetry, stated not hidden:** if his edge is private analysis the market never absorbs,
D_leg stays flat while outcomes would still pay. A positive D_leg is informative; a null one is weak
evidence. **Blindness caveat (critic):** the user sees his own running P&L daily, so analyst-level
outcome-blindness is attested only for the analyst, not the account holder — this amendment is
outcome-blind by construction (quotes only) and pinned before the look, which is the best available
mitigation, not a perfect one.

### #4 AMENDMENT ROUND 2 (2026-09-20) — structural finding + endpoint hardening

**STRUCTURAL: combo markets are RFQ, not order books, and CANNOT BE EXITED (defender, measured).**
Ten traded settled combos each have exactly one candle (their trade hour) and zero two-sided quote
candles. The cause is stronger than a thin quote stream — the market shuts minutes after the fill:

    open_time  2026-09-20T16:43:36Z
    close_time 2026-09-20T16:52:26Z    <- 9 minutes of market life
    expiration 2026-10-04T14:10:00Z    <- settles two weeks later

Consequences, pinned: (i) ticket-level CLV is **undefined**, not merely noisy — there is no market
open at match start; (ii) every parlay is held to settlement **by construction**, so #4's "exited
before settlement, excluded and counted" branch reads zero for parlays; (iii) **this permanently
retires any "sell the overpriced parlay" or parlay-exit strategy** — there is no resting book and no
open market to sell into. Do not re-propose it.

**Endpoint hardening (critic round 2, adopted):**
1. **Pin the ACTION, not just the label.** A positive secondary under a failed primary licenses
   *continuing the log at unchanged stake* and nothing else — explicitly **not** a size increase, and
   not a new strategy. Gaming happens at the stake, not the wording.
2. **One SIMULTANEOUS look across all three endpoints**, at the primary's trigger (60th cohort ticket
   settles, or 2026-11-30). SECONDARY-A accumulates far faster than the primary — a 5-leg ticket
   yields 5 observations as its legs settle, regardless of the ticket — so an unshared look would
   reinstate optional stopping through the secondary.
3. **SECONDARY-A clusters, never drops.** Use every leg; cluster the bootstrap by connected component
   AND by ticket. (Connected components were the *primary's* fallback for an infeasible leg-level
   null; at leg level the null IS feasible, and dropping to one ticket per component would discard
   the power gain that motivated the statistic.)
4. **PRECONDITION for SECONDARY-B's placebo control:** it requires a recorded publication/observation
   timestamp per pick. If the user does not log when each pick was seen, the pre-publication placebo
   window cannot be constructed and SECONDARY-B falls back to the matched-control arm alone, with
   reduced protection against follower-flow contamination. Stated now, not discovered at the look.

**Resolving power (defender, measured; ranking robust, absolute numbers are order-of-magnitude).**
Per leg, drift-vs-outcome SNR ratio is φ·√(p(1−p))/σ_clv, giving SECONDARY-B roughly 2–4× SECONDARY-A
at φ=0.5 — but only over the portion of edge the market absorbs before start. **If the two disagree,
**[WITHDRAWN — see ROUND 4 CORRECTION 2.** A leg-level vs ticket-level SNR table stood here
(L=3 @50¢ 1.4×; L=4 @30¢ 3.1×; L=5 @15¢ 17.7×). Its rows fix the LEG price, implying a ticket at
0.000076 on the last row — a 1-in-13,169 parlay that does not exist. **SNR is dropped from this
pre-registration entirely**; the justification for leg-level scoring is expected informative events
(60 tickets @2.3¢ → 1.4 expected wins vs ~300 leg observations), not an SNR multiple.**]** The
surviving qualitative point: a five-leg longshot ticket is nearly always zero at ticket level while
its legs each carry real information — precisely the shape of this tipster's book.

**CAVEAT, carried deliberately:** σ_clv = 6.03¢ comes from 49 thin-tier singles at a 3h lead using a
rough start detector, not the pinned one. Treat the implied MDE (~5–11% ROI at ~200 legs for
φ = 0.5–0.25, against the primary's ~+50%) as order-of-magnitude only.

### #4 AMENDMENT ROUND 3 (2026-09-20) — ESTIMANDS PINNED, DEBATE CLOSED

Critic argued SECONDARY-A "can never raise confidence above what the primary alone supports".
Adjudicator argued the leg data is a strict refinement of the ticket data (ticket = AND of legs), so
the primary is the lossy statistic and the cap is backwards. **Defender resolved it: the refinement
claim is right about the DATA and wrong about the STATISTIC, because the two endpoints estimate
DIFFERENT PARAMETERS.**

- Ticket estimand: E[Π yᵢ] − p_ticket — a functional of the **joint** law.
- Leg score Σ(yᵢ−pᵢ)/(1−pᵢ) — a functional of the **marginals** only.

These coincide only under (i) p_ticket = Π(leg mids) and (ii) conditional independence of legs.
**Neither holds here.** (i) The 0.999 product-of-mids ratio was measured on *liquid independent*
legs; it does NOT extend to thin-tier legs, which is what this tipster trades — so **ticket markup
must be MEASURED per ticket, never assumed to be 1**. (ii) Conditional independence fails outright
for same-event legs. With dependent legs, marginal edge can be zero while ticket edge is negative
(negative dependence makes the AND rarer than the product), or the reverse.

**PINNED — cap by ESTIMAND, not by confidence level:**
- **Primary → ticket profitability.** The ONLY endpoint that may support a claim about whether the
  tailed flow makes money. SKILL-EVIDENCE / NOT-DISTINGUISHABLE is its verdict alone.
- **SECONDARY-A → pick skill (marginal).** The BEST evidence about whether he picks well, and it may
  support that claim at its own strength. It may NOT raise confidence about ticket profitability.
- **SECONDARY-B → the absorbed portion of information (φ).**
- **No p-multiplication and no "two of three endpoints agree"** — the statistics share data and are
  strongly correlated under any alternative. This half of the critic's cap stands.

**PINNED — the decomposition, so divergence is measured rather than narrated:**

    ticket edge  ≈  leg edge  −  markup  −  fee          markup = p_ticket / Π(leg mids at fill minute)

Both inputs are already captured. **"The stacked combo fee is eating the edge" must be evaluated as
this number, never asserted as the reading of a divergence.**

**PRE-STATED: "SECONDARY-A positive, primary negative" is the EXPECTED pattern, not an anomaly** —
the primary needs ~+50% ROI at N=60 while SECONDARY-A needs far less, so any true edge between the
two detection thresholds produces exactly that split, and it implies nothing about fees. Honest
readings, enumerated now so none is fitted post hoc: (1) a real but modest edge sitting between the
thresholds; (2) negative dependence among same-draw / same-event legs driving a wedge between
marginal and joint edge; (3) stake–edge correlation — bigger tickets carrying worse legs, so picks
win while money loses; (4) markup plus fee exceeding the leg edge, **iff the decomposition shows it**.

**Round-1 rulings stand; round-2 hardening stands; this supersedes the round-1 pin on SECONDARY-A's
status.** Two statistical corrections follow in round 4; no further amendment after those.

---
## #1 — Thin-tier tennis singles: favourite-longshot calibration at executable prices

**Series.** Confirmatory, never examined: KXITFMATCH, KXITFWMATCH, KXWTACHALLENGERMATCH.
Exploratory only: cached KXATPCHALLENGERMATCH (partly seen via the tennis gate's log loss).

**Data.** Settled markets via cursor paging (never `status=finalized`, which returns 400). Keep
result ∈ {yes, no}; count the rest. Drop markets closed <24h before the fetch (candle lag). Exclude
events the user bet on in the selection period (singles and combo legs).

**Match start.** The OI-acceleration inflection, as in the tennis gate. Report the detection rate.
Failures are DROPPED. Nominal `occurrence_datetime` is never used.

**Pre-match quote.** Hourly candlestick `yes_bid`/`yes_ask` close at the last hour before the
inflection: two-sided, spread ≤ 10¢, and |mid − 0.5| ≤ 0.45 (blocks 1¢/94¢ placeholder books). Mid is
used for the fit; the ask for execution.

**Feasibility gate per series, first:** report detection rate, quote availability and the spread
distribution. A series is used only with ≥ 300 usable events.

**Model.** One pooled logistic fit, outcome ~ α + β·logit(mid), with both legs and clustering by event.
β is REPORTED; P&L gates. Split by close-date order: first half of usable events = fit, second
half = test.

**Trading rule (the only one):** in the test half, buy YES at the ask wherever
p̂(α, β) − ask − fee > 0. Fee per order at C = 100 contracts:
ceil(0.07 · C · P(1−P) · fee_multiplier) cents / C (series: quadratic, multiplier 1).

**Gate:** test-half net P&L per contract, event-cluster bootstrap (2,000) 95% CI lower > 0, AND
≥ 100 trades, AND capacity: on a live sample of open markets in these series, the median top-of-book
ask size in the rule's price region ≥ 100 contracts.

**Power check FIRST, on prices only, before outcomes.** Simulate with noisy mids drawn from the real
spread distribution and execution at the real asks, and report P(gate) at β ∈ {1.1, 1.2, 1.3, 1.4}.
*Amended before any power number was computed (critic's correction + defender's labelling):* on ITF's
measured median 2¢ spread, breakeven for 70–90¢ favourites is β ≈ 1.09–1.14, so β = 1.2 IS the
tradeable bias.
- **Target: P(gate | β = 1.2) ≥ 80%.** Met → run; a FAIL reads "no tradeable bias ≥ 1.2".
- **Target missed, but some β80 ≤ 1.4 reaches 80%** → still run. A PASS stands as is. A non-PASS is
  recorded as **"no evidence of bias ≥ β80 at 80% power; underpowered below"** — never "thin tier is
  efficient", and never cited as "don't re-test".
- **Not even β = 1.4 reaches 80%** → UNDERPOWERED, not run.
- **Size check (critic; pinned while the power sim runs, before its output is read):** β = 1.0 is the
  gate's false-positive rate. **P(gate | β = 1.0) ≤ 10/200 is REQUIRED** before anything is licensed;
  report the Clopper–Pearson upper bound. If it fails, the gate is invalid at this design and #1 does
  not run, whatever the power at β = 1.2.
- Also report P(≥ 100 trades | β) and P(CI lower > 0 | β) separately, so a power shortfall from too
  few trades can be told apart from a CI that is too wide.
Feasibility also REPORTS the hours between the quote candle and the detected start (candle staleness).

**Feasibility result (prices only, 2026-09-17):** all three confirmatory series feasible.
ITF men 4,744 usable events (8,582 legs; start detection 92.8%; spread q10/50/90 = 1/3/7¢),
ITF women 4,270 (7,783 legs; 97.5%; 1/3/7¢), WTA Challenger 465 (908 legs; 93.5%; 1/1/2¢).
114 selection-period events excluded. Quote staleness q50 = q90 = 1h.
**Staleness cap (critic):** drop a leg whose quote candle is >6h before the detected start, counted.
*Disclosure:* the critic proposed the 6h cap without seeing the data, but the message arrived after
the feasibility run had printed staleness (q90 = 1h). Adopted anyway: staleness carries no outcome
information, and the cap value was set blind.

## #1 power result (2026-09-17, prices only — no real outcome read)
17,273 legs, 9,479 events, 8,490 test legs. 200 reps per β (seed 20260917), noisy mids within real
spreads, execution at real asks + per-order fee at C = 100.

    beta   gate     >=100 trades   CI lower > 0   beta_hat (median)   trades (median)
    1.0    0/200     44/200          0/200          0.984                 0
    1.1   10/200    169/200         10/200          1.079             1,028
    1.2  109/200    200/200        109/200          1.179             2,566
    1.3  194/200    200/200        194/200          1.285             3,225
    1.4  200/200    200/200        200/200          1.375             3,487

- **Size check PASSES:** P(gate | β = 1.0) = 0/200 (one-sided 95% CP upper bound 1.49%) ≤ 10/200.
- **β = 1.2 target MISSED (54.5%).** The shortfall is CI width (≥100 trades in 200/200), not trade count.
- **β80 ∈ (1.2, 1.3]; the pinned grid reports 1.3.** Per the rule, #1 RUNS. A PASS stands. A non-PASS is
  recorded as "no evidence of bias ≥ 1.3 at 80% power; underpowered below" — the profitable band
  ~1.12–1.3 on 3¢ books cannot be ruled out.
- Fitted β is attenuated ~1–2% by quote noise (errors-in-variables), as expected.

## #1 label split + β̂ CI (critic; pinned before any real outcome is read)
- β̂ CI = event-cluster bootstrap (2,000) of the pooled logistic fit on the FIT half, 95% percentile.
- **PASS** → as gated.
- **non-PASS with β̂ CI lower > 1.0** → "calibration bias detected (β̂ = x [lo, hi]); not profitable under
  the pinned rule at this n". Never a null, never "don't re-test".
- **non-PASS otherwise** → "no evidence of bias ≥ 1.3 at 80% power; underpowered below".
- Confirmed by code: the power simulation couples legs — one draw per event (`ev_out[e]`), the other leg
  is the exact complement — so the power claim is not inflated by independent leg draws.

## #1 RESULT (2026-09-17) — FAIL
Pooled fit on the first half (by close date): α = 0.027, **β̂ = 1.039, 95% event-cluster CI [0.976, 1.105]**.
Pinned rule on the test half (8,490 legs): **0 trades** — p̂ − ask − fee never > 0. Gate fails; capacity
not reached.
**Pinned label:** "no evidence of bias ≥ 1.3 at 80% power; underpowered below". (β̂ CI lower 0.976 ≤ 1.0,
so not the "calibration bias detected" branch.)
**Reading of the pre-registered interval (reported):** breakeven on these 3¢ books is β ≈ 1.12–1.17 for
70–90¢ favourites, and the CI upper bound is 1.105, so the fit half itself argues against a tradeable
favourite-longshot bias. Pooled ITF + WTA Challenger singles look close to calibrated at pre-match quotes.
**Per-series (REPORTED only, one of three splits, not a finding):** ITF men β̂ 1.025, ITF women 1.029,
WTA Challenger 1.361 (smallest series, ~450 fit-half legs). A hypothesis for forward data at most.

### Reading refinements (defender, after the result)
- **Qualified reading:** the fit half argues against a tradeable FLB, *except possibly on the tightest-quoted
  (≈2¢) 80–90¢ favourites*, where breakeven β ≈ 1.09–1.10 lies inside the CI [0.976, 1.105]. Any edge there
  would be near zero net of costs.
- **WTA Challenger subgroup (REPORTED):** β̂ 1.361, event-cluster 95% CI **[1.026, 1.758]** (509 fit-half legs,
  259 events), about five times wider than pooled. It is the largest of three subgroup estimates, so it is
  biased upward, and with three subgroups a multiplicity-adjusted interval very likely includes 1. **Hypothesis only.**
  The sole legitimate follow-up is a FRESH pre-registered forward test on new WTA Challenger data (this sample
  generated the hypothesis), preceded by a volume/capacity check — the series has only 1,072 settled markets
  in its whole history.

### Critic notes on the result (adjudicated)
1. **Mechanism:** "FAIL — 0 trades: the fitted β̂ never cleared ask + fee." A model-side null; test-half P&L
   was never scored. Not an execution-side loss.
2. **Reading, attenuation-adjusted (supersedes the qualified reading above):** the simulation ran β̂ ~0.02 low,
   so the fit-half CI is ≈ [0.997, 1.126] on the true scale. A tradeable bias is excluded for ~70¢ favourites on
   median books, but not for 80–90¢ favourites even at 3¢. Best case at the CI edge (90¢ favourite, 1¢ book):
   +1.13¢/contract after ask and fee, ≈0 at the point estimate. **Wording: "No material tradeable FLB; at most ~1¢/contract on
   the tightest heavy-favourite books at the CI's upper edge, ≈0 at the point estimate."**
3. **#4 null branch — the critic proposed the raw-price null (β̂ CI includes 1.0); NOT adopted.** The pinned #4 text
   says calibrate with #1's pooled fit "if #1 runs", taking the CI edge most generous to no-skill per bet side.
   #1 ran, so that applies — to THIN-TIER TENNIS SINGLES ONLY (ITF men/women, WTA Challenger): α = 0.027 (point),
   β = 1.105 (CI upper) for favourite-side bets, β = 0.976 (CI lower) for longshot-side bets. Every other market
   uses the raw fill-minute mid. This is the more conservative branch for SKILL-EVIDENCE.
4. **WTA Challenger 1.361 [1.026, 1.758]:** the largest of three splits on the smallest sample, so winner's-curse
   inflated. A confirmatory CI half-width of 0.10 needs ~7,300 legs ≈ 1.6 years at ~88 legs/week. **Recorded as
   "not testable at useful power in a reasonable horizon; never re-test on this data."**
   **Critic conceded (3).** Do NOT swap the attenuation-adjusted CI into #4: the fitted (α, β) with its UNADJUSTED
   CI is the correct map from a noisy observed mid to an outcome probability, and #4 applies it to noisy
   fill-minute mids. The adjustment is only for reading the true β economically (and the two differ by ~0.4¢
   on a 70¢ favourite anyway).

### #4 AMENDMENT ROUND 4 (2026-09-20) — two statistical corrections (critic, self-caught; verified)

**CORRECTION 1 — SECONDARY-A's statistic is changed to Σ(y − p).** The constant-ROI score
Σ(y−p)/(1−p) tests the alternative q = p(1+r), which requires **p ≤ 1/(1+r)**. Verified:

    r=+10% -> p <= 0.909 | r=+25% -> p <= 0.800 | r=+50% -> p <= 0.667 | r=+100% -> p <= 0.500

Parlay legs are favourites **by construction** — a 37¢ ticket implies equal legs at 0.608 (2 legs) /
0.718 (3) / **0.820 (5)**; a 15¢ ticket implies 0.684 at 5 legs. So at the power table's ROI values
the leg-level alternative **does not exist** for most of his legs, and the power simulation cannot be
run as specified. The *statistic* and the *null* are fine; the alternative, the power simulation and
the "ROI" framing break.

**Adopted:** SECONDARY-A uses the log-odds shift logit q = logit p + δ, whose score is **Σ(y − p)** —
well-defined at every p and the natural parameterisation of pick skill. **SECONDARY-A's power is
reported in δ, never in ROI.** The ticket-level primary keeps constant-ROI framing, since p_ticket
(0.15–0.37) satisfies the domain.

**Knock-on, not previously noted: the PRIMARY's power statement inherits the same limit for cohort
SINGLES priced above 1/(1+r)** (e.g. any single above 0.667 at r=+50%). The primary's test at r=0 is
unaffected and remains valid; only the ~+50%-ROI power claim is undefined for those markets, and the
power re-verification must report how many cohort markets fall outside the domain.

**CORRECTION 2 — the 17.7× SNR figure is withdrawn, and SNR is dropped as the framing entirely.**

*(This correction was itself corrected once. The first diagnosis — "it held leg and ticket ROI equal,
ignoring compounding" — was WRONG, adopted from the critic without checking it against the defender's
original labels, which read "legs at 50¢/30¢/15¢". The formula did compound. Recording the real
diagnosis, because the wrong one invites someone to re-introduce the table with compounding and
believe it repaired.)*

**Real diagnosis: parameterisation.** The table fixed the LEG price and let the ticket price fall out,
landing far outside any realistic book:

    legs 0.50 x3 -> ticket 0.125000  ratio  1.38x   (1-in-8)
    legs 0.30 x4 -> ticket 0.008100  ratio  3.12x   (1-in-123)
    legs 0.15 x5 -> ticket 0.000076  ratio 17.66x   (a 1-in-13,169 parlay that does not exist)

**Parameterise by TICKET price.** Verified over this tipster's actual range — his two winners were
2.3¢ and 6.5¢, BELOW the 15–50¢ rows an earlier draft of this correction used:

    ticket 0.023 L=5 -> legs 0.470   ratio 2.25x  (n-equiv 5.1x)
    ticket 0.065 L=5 -> legs 0.579   ratio 1.63x  (n-equiv 2.7x)
    ticket 0.150 L=5 -> legs 0.684   ratio 1.28x  (n-equiv 1.6x)
    ticket 0.370 L=5 -> legs 0.820   ratio 1.02x  (n-equiv 1.0x)

So the honest multiple across his book is **~1.6–2.2×**, not 17.7× and not the ~1.0–1.3× of the
first correction.

**But SNR is the wrong measure here and is dropped from the doc.** It is a mean/sd ratio resting on a
normal approximation that fails outright on cheap tickets. **The quantity that actually justifies leg
level is expected informative events:**

    60 tickets @ 2.3c ->  1.4 expected ticket wins   <- the test is decided by whether one hit lands
    60 tickets @ 6.5c ->  3.9 expected ticket wins   <- same
    60 tickets @ 15c  ->  9.0 expected ticket wins
    60 tickets @ 37c  -> 22.2 expected ticket wins
    60 five-leg tickets -> 300 LEG observations, regardless of ticket price

**That is the effective-n-of-2 problem stated exactly** — the same pathology that made the selection
period's +$3,180 rest on two tickets. Leg-level scoring earns its place because 60 cheap tickets carry
one or two informative events while their legs carry ~300. **No SNR figure is carried in this
pre-registration.** The other three justifications (no self-impact; directly actionable; SECONDARY-B
only computable at leg level) stand unchanged. "The primary is nearly uninformative" stays withdrawn
as a slogan, though at 2.3¢ with 1.4 expected wins it is close to literally true.

**Debate closed for real.** No further amendment before the single simultaneous look.
