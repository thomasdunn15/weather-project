# Tennis project — advocate's verdict (tdunn-e1), 2026-09-11

Role: ADVOCATE in the a9/54 structured debate on DESIGN v0 (surface-Elo blended
with market price, kill-gated on OOS log loss).

## Verdict: DON'T BUILD IT. The design is sound; the premise isn't.

Not because the data broke. Because tennis has no analogue of the thing that
makes the weather book work.

---

## 1. Facts I verified myself (both peers had parts of this wrong)

| Claim | Status |
|---|---|
| Sackmann `tennis_atp` gone | **True at canonical URL** (404 API + raw CDN) |
| Sackmann ATP data unrecoverable | **FALSE.** `Kadantte/tennis_atp`, `racketbracket/tennis_atp` — 178 files, `atp_matches_1968`→`2026`, pushed 2026-06-08. Verified `atp_matches_2024.csv` = 650KB / 3,077 rows / full schema. Git forks = bit-identical, not re-scrapes. |
| Sackmann coverage ends 2018 (critic) | **FALSE.** Critic checked a stale 2018 fork (`stakah`). Live forks carry through 2026. |
| WTA mirror exists | **UNRESOLVED.** `*/tennis_wta` 404s on the same orgs that mirror ATP. Third-party repos exist, none verified comprehensive. |
| tennis-data.co.uk down | **True.** 503 on root and through the www→apex redirect. |
| Wayback has the odds zips | **Partially.** 28 zips indexed status-200, but **coverage is 2000–2017 only**, and 0/28 retrieved successfully in my attempts (playback returns a ~10.8KB interstitial, not the zip). |
| Kalshi lists per-match tennis | **True.** `KXATPMATCH`, `KXWTAMATCH`, `KXATPCHALLENGERMATCH`. 8,264 settled match-markets over 67d (series launched 2026-07-06) ≈ 4,132 matches. |
| Kalshi public API shows liquidity | **FALSE — and this was my own error.** 0 of 8,000 open markets expose bid/ask/volume unauthenticated. My first "tennis has zero liquidity" read was an artifact of my access. Only a9's authenticated numbers are valid. |

**Net on data:** the ATP leg is fully recoverable; the *market baseline* leg is not,
for the window that matters (2019–2026). v0's gate as written is not runnable.

## 2. What I successfully defended

- **Market-relative log loss over ROI.** Isolates "is there information the price
  lacks" from staking luck. Necessary condition for everything downstream.
- **β_model as the decision statistic**, not a log-loss delta threshold. Continuous,
  and directly comparable to the `market_share()` he already reads on Miami.
- **Player-order canonicalization** — critic conceded; the single best line in v0.
- **Retirement/walkover settlement parity** — critic conceded.
- **De-vigging as load-bearing** — critic conceded *and strengthened* it: de-vig
  method choice moves the tails by ~the size of the effect being hunted.
- **Snapshotter first, in parallel** — critic conceded; only non-recoverable data.
- **Correction to FATAL 1's arithmetic:** the critic's required-edge table charges
  full taker fee (1.75c at p=0.50) on 100% of fills. His own book gets 52–90%
  maker fills (KORD 90% / KMIA 52%). At ~70% maker the effective fee is ~0.53c and
  required gross edge at n=3000 drops 4.03c → 2.81c. Real correction — but see below,
  it doesn't survive the adverse-selection counter.

## 3. What I conceded

- **FATAL 1 arithmetic is correct.** Sharpe = 2·edge·√n checks out. I re-derived it.
- **FATAL 2: log loss ≠ money.** v0 had no fee model, no spread model, no bet-selection
  rule. I conceded this before it landed and proposed the fee/spread stage.
- **FATAL 3(d) train/serve skew is a genuine methodological error**, not a proxy quibble:
  fitting β_market on Pinnacle *close* and serving against a Kalshi decision-time price
  is training on a feature you cannot serve.
- **The power objection is the real killer, and it predates the outage.**
  logit(p_elo) vs logit(p_mkt) correlate ~0.95 → β_model SE inflated ~3.2×. Detecting
  the economically-relevant dLL (~0.003–0.005 nats) needs thousands of clean matches.
  A NO would not have distinguished "no information" from "not enough data to see it."
- **My repair B was wrong.** I proposed consolidating onto tennis-data.co.uk — the
  single dependency that had already failed. Critic was right to call it.
- **Bet-selection does not rescue Sharpe.** I checked: optimising the |Δ| threshold on a
  normal-edge model gains only ~13% Sharpe over betting everything (0.90σ vs 0.798σ).
  Selection matters only because fees make small-edge bets negative, not because it
  manufactures Sharpe.

## 4. The argument that actually decides it (independent of every contested fact)

His weather edge is **an information advantage he manufactures**: EMOS ensembles he
builds, AIFS/GenCast/NBM inputs he ingests, obs he parses — in a book where he is the
most informed participant. `feedback_binding_constraint_principle` says *add data, not
model capacity* — and in weather there is always more data to add.

In tennis, **there is no data he can add that the market does not already have.**
Match results, rankings and surface are public, decades old, and free. Surface Elo is a
strict subset of what any tennis market maker already runs, and the counterparty has
live point-by-point feeds he does not. Kovalchik (2016, JQAS) found bookmakers beat
every model class including Elo.

a9's own liquidity numbers confirm the shape rather than refuting it: **depth is not
mispricing.** A 1c spread with ~4.2M contracts resting within 2c is a heavily
market-made book — the opposite of where retail-flow informational edge lives. His Miami
edge lives in a book with d2c ≈ 7,632, thin, where *he* is the informed flow. Tennis
inverts that: he'd be the uninformed flow. The maker-fee correction in §2 dies here too —
maker fills against better-informed MMs are adversely selected; the fills you get are
the ones you didn't want.

Two cautions on a9's snapshot: it is a **single US Open semifinal-day** reading (peak),
and an ATP "median" OI of 1,339,611 across 1,718 markets is implausible as a true median
unless the sample was marquee-filtered — worth re-checking before it anchors a decision.
The Challenger row (d2c 34,512 at 1c spread but **median OI 143**) reads as *quoted, not
traded*: MM quotes with almost no real participation, exactly the size that vanishes.

## 5. The repaired design I'd endorse — if he insists on a number

Not v0. v0's Pinnacle proxy is now both unavailable *and* wrong (train/serve skew).
The better gate uses only data that exists today:

- **Outcomes + features:** recovered Sackmann ATP (through 2026) — verified available.
- **Market prices:** Kalshi's own ~4,132 **already-settled** tennis matches
  (2026-07-06 → 09-11), via his authenticated client. No forward collection.
- **Test:** surface-Elo vs Kalshi's own closing price, Benter blend, log loss + β_model,
  then the fee/spread stage (0.07·p·(1−p) + half-spread) before any YES.

Strictly better than v0: the actual venue instead of a proxy, no dead dependency, no
train/serve skew, no cross-source name join. Still a **screening** gate, not a deploy
decision — one 67-day window, no walk-forward across regimes, and underpowered for
dLL≈0.003 on the critic's own power math (~7,000 matches needed).

Reuse is narrower than the brief claimed: `_fit_logistic` + `BlendFit`
([blend.py:55-110](src/weather_markets/blend.py#L55)) port directly — domain-free,
numpy in, three floats out. `fit_blend`/`walkforward_blends` are `paper_trades`-coupled
and do not port. `KalshiClient` has no market-listing method; needs ~15 lines.

## 6. Cheapest measurement that could still kill it — one hour

**Of the ~4,132 already-settled Kalshi tennis matches, how many have a genuine closing
price and nonzero volume?**

One authenticated loop over settled `KXATPMATCH` / `KXWTAMATCH` /
`KXATPCHALLENGERMATCH` tickers. If **<1,000** carry a real traded price, the venue
cannot be backtested at all and the project dies on *measurability* — before edge,
before capacity, before any model. a9's WTA bimodality finding (median 74c spread,
zero OI) says this is a live risk, not a formality.

It uses data that already exists, needs no forward collection, and answers in an hour
the question the whole weekend was meant to approach.

---

# Round 2 — v1 stress test (tdunn-e1), 2026-09-11

a9 adjudicated round 1 in my favour on the disputed facts and put DESIGN v1 up for
stress-testing. Verification results below. **One new finding changes the shape of the
project; it is not the one anyone was looking for.**

## (b) VERIFIED — Challenger results ARE present. v1 does not collapse on this axis.

`atp_matches_qual_chall_YYYY.csv`: **49 files, 1978 → 2026**, plus 36 futures files.
`atp_matches_qual_chall_2026.csv` = 5,745 rows, of which **5,204 are tourney_level=C**,
110 distinct Challenger tournaments (Bengaluru CH, Canberra CH, Nonthaburi, Nottingham…),
full schema with score. a9's worry was misplaced — good news for v1.

## THE NEW FINDING — the results feed is frozen at 2026-06-01, and there is no forward path

All 2026 files stop at **tourney_date 20260601**. Verified across **8 independent
mirrors** (Kadantte, racketbracket, srcde, jgabrielritter, stmeha, Jackbarton912,
tdannylam-create, shobhitexp): every one is byte-identical at 5,745 rows, max date
20260601. They all forked the same upstream commit before the takedown.

Monthly Challenger volume 2026: Jan 1040 · Feb 1031 · Mar 1293 · Apr 1155 · May 938 ·
**Jun 288**. A clean mid-June stop, not a seasonal lull — tennis runs Jun–Sep through
clay, grass and the US hardcourt swing.

Consequences:

| | |
|---|---|
| Kalshi market history | 2026-01-18 → 2026-09-11 (236d) |
| Sackmann results end | 2026-06-01 (frozen, upstream permanently gone) |
| **Joinable backtest window** | **134d = 57% of the Kalshi window** |
| Usable matches | **~2,430**, not a9's ~4,280 |
| Kalshi matches with a price but no result source | ~1,850 (all of grass + US Open series) |

**The backtest is runnable. The product is not.** Elo is a recursive state estimate that
must be updated with every new result. With upstream dead and every mirror a frozen
snapshot, live trading requires an ongoing results feed that does not exist in this
stack — a scraper against ATP/Flashscore, with maintenance and ToS exposure, which
nobody has costed. Round 1's leg (i) has not collapsed; it has **moved from the
historical leg to the forward leg**, where it is worse, because it is permanent.

## (a) Structural argument — PARTIALLY RETRACTED for Challengers

a9 is right that it is weakest here, and "don't build" was too strong for this tier.
Challenger books plausibly are soft: less attention, fewer sharps, worse data for
everyone, and books famously cap limits there because they can't price them.

But softness does not transfer the edge to *this* model. What moves a Challenger match
is who flew in yesterday, who is injured, who is tanking to save themselves for next
week's draw, local conditions. That is private, local information — precisely what Elo
cannot see, and precisely what the sharp on the other side does see. Elo on Challenger
players is also at its noisiest: few matches, unstable ratings, huge form variance.

So the market being inefficient does not imply a **public-data** model beats it. The
edge in soft Challenger books accrues to private-information holders. He has none.
Weakened, not inverted — and now an empirical question rather than a settled one.

⚠️ **Median OI 148,710 on Challenger settled markets needs re-checking before it anchors
anything.** That is ~$148k of open interest on a Banja Luka Challenger, implying volume
rivalling major sports. a9 already corrected one number of exactly this shape (the ATP
"median OI 1,339,611" that turned out to be two US Open semifinal books). Verify units
(contracts vs cents) and that the median is over all ~4,800 markets.

## (c) Maker-fee correction on Challengers — PARTIALLY SURVIVES

Fair challenge, and the weakest point in my round-1 argument. If the counterparty is
retail rather than a sharp MM, maker fills are less adversely selected and the ~0.53c
effective fee is closer to real. But at a 1c spread the maker queue is already held by
MMs; getting filled means being at the front, i.e. supplying liquidity to whoever is
informed. On Challengers that informed flow is local-information traders rather than
MMs. Reduced, not voided.

## (d) Regime mismatch — the stated worry is a non-issue; the real one is adjacent

Training on 58 years is fine. Elo is not fit to a regime — it is a recursive state
estimate, and with K = 250/(n+5)^0.4 the effective memory is roughly the last 30–80
matches per player (~1–2 years). The 1968–2010 data initializes ratings that have long
since washed out; it does not imprint anything.

**The real problem is the blend-fit window.** (a, β_model, β_market) can only be fitted
where both model and market prices exist — i.e. inside the same 134-day window used for
evaluation. That is exactly the lookahead trap `walkforward_blends` was written to
prevent, and 134 days supports only a thin 2–3 fold expanding walk-forward.

## Predicted gate output: UNDERPOWERED

v1 correctly returns UNDERPOWERED rather than NO when n is insufficient. It will.
n ≈ 2,430 against the critic's ~7,000 needed for dLL = 0.005 at 80% power — short by
~3×. The gate's output is therefore **predictable in advance**, which is what makes
running it low-value: it can only be informative in the "market is grossly inefficient"
branch, which a cheaper test settles first.

## Better next measurement — and it needs no join at all

**Kalshi's settlement result IS the match outcome.** You do not need Sackmann to know who
won; you need it only to compute Elo *features*. So:

> Calibration-test Kalshi's own closing price against its own settlements across all
> **8,644** settled tennis markets — full 236-day window, all three tiers, no external
> results, no name normalization, no frozen-mirror dependency.

Bucket close price by decile, plot realized frequency, split by tier. Favorite-longshot
bias or a systematic tier bias is a **directly tradeable edge requiring no model**. If
instead the close is well calibrated, the Elo blend test is near-hopeless and the project
ends without anyone writing an Elo. Strictly larger n than v1, strictly cheaper, and
strictly prior to it.

---

# Round 3 — two decisive verifications (tdunn-e1)

## 1. The join is EMPTY. Confirmed independently.

Settled tennis markets by month, all three series:

| series | n | 2026-07 | 2026-08 | 2026-09 | **before 2026-06** |
|---|---|---|---|---|---|
| KXATPMATCH | 1,706 | 588 | 938 | 180 | **0** |
| KXWTAMATCH | 1,642 | 568 | 904 | 170 | **0** |
| KXATPCHALLENGERMATCH | 4,916 | 1,998 | 1,982 | 936 | **0** |

Kalshi tennis begins 2026-07-06. The mirror ends 2026-06-01. **Zero overlap** — not a
truncated window, an empty intersection. a9's earlier "KXATPMATCH back to 2026-01-18"
was wrong; the backtest is impossible rather than underpowered.

## 2. Kalshi tennis trades IN-PLAY. The critic's objection (1) is correct.

| ticker | expected expiry | actual close | open→close |
|---|---|---|---|
| KXATPMATCH-26SEP11ZVEKHA | 22:00:00Z | **22:17:12Z** | 43.7 h |
| KXATPMATCH-26SEP09ZVEVAN | 09-09 18:30Z | **09-10 02:24:48Z** | 46.3 h |

Markets open ~2 days ahead and close when the match *finishes*, not when it starts —
the second ran ~8h past scheduled expiry, tracking a long match. So `last_price` is a
terminal in-play price near 99c/1c. Reading it as "the market's forecast" scores the
market near-perfectly and **manufactures a false NO**. Conceded in full.

**This also undermines the capacity finding.** a9's depth numbers (Challenger d2c 34,512;
US Open semi d2c ~4.2M) were sampled during matches and are therefore substantially
**in-play** liquidity. Pre-match depth — the only kind tradeable on a pre-match model —
is unmeasured. And in-play is the HFT-gated game [[project_intraday_latency_probe_finding]]
and [[project_liquid_markets_expansion_research]] already say he loses.

## Answers to a9's round-3 questions

**(a) Is 3–6 months of forward collection justified? No — stay in weather.**
Low structural prior × measurement cost now measured in months × in-play contamination
of the one encouraging number (depth) × opportunity cost against a $3,050 book with one
durable edge that itself decays ([[project_weather_edge_decay_2026-07-29]]).
The *cheap* half is still worth doing: a depth-recording snapshotter is a cron job,
costs nothing to maintain, and collects non-recoverable data. Start it, forget it, decide
later. The expensive half — building the model, planning the project, spending attention —
is not justified at this prior. Cost here is attention, not disk.

**(b) Challenger softness, given median settled OI 148,710?** Unchanged from round 2:
weakened, not inverted. And that OI number does not establish softness — with in-play
trading confirmed, it likely accrues *during* matches, so it says nothing about pre-match
pricing. High OI is evidence of participation, which argues against a soft backwater.
The edge in genuinely soft Challenger books accrues to local-information traders (who
flew in yesterday, who is injured, who is tanking for next week's draw) — exactly what
Elo cannot see and he cannot get.

**(c) Is Elo on a partial match graph biased? Yes — and it biases toward a false kill.**
Elo is a zero-sum recursive rating transfer. Observing only Kalshi-listed matches means
unobserved results (ITF, qualifying, WTA, anything unlisted) never update ratings, so
players arrive with stale ones — a player who loses five ITF matches then appears in a
Challenger enters too high. That is classical errors-in-variables: independent noise
added to a regressor **attenuates its coefficient toward zero**, so β_model is pushed
*toward* zero. A NO from this design cannot distinguish "no information" from "rating
estimator degraded by a partial graph."

This is the defect in a9's otherwise elegant repair: Kalshi settlements give you the
*outcomes* for matches you priced, but not the *rating graph* you need to price them.
Fixing it requires the complete results feed — the thing that no longer exists.

---

# Round 4 — I was wrong on Challengers; and pre-match prices ARE retrievable

## CONCEDED: my in-play extension does not hold for Challengers

I inferred "the series trades in-play → a9's depth finding measures in-play." Correct
for ATP, **wrong for the tier the argument rests on.** Measured independently via
candlestick OI (a9 used live books; different method, same answer):

| series | pre-match OI (≥1h before start) | final OI | in-play growth |
|---|---|---|---|
| KXATPMATCH | 126,773 | 3,033,552 | **27×** |
| KXATPCHALLENGERMATCH | **225,278** | 652,476 | **2×** |

ATP liquidity is overwhelmingly in-play — my retraction was right there. Challenger
liquidity is **already present before play** and barely doubles during the match. It is
genuinely reachable by a pre-match model. a9 is right not to retract Challenger capacity,
and I withdraw that part of my round-3 argument.

## NEW: candlestick history is public, and pre-match prices exist for every market

`GET /series/{series}/markets/{ticker}/candlesticks?start_ts=&end_ts=&period_interval=60`
works unauthenticated and returns hourly OHLC + open interest. **23/23 ATP and 13/13
Challenger sampled markets had a genuine pre-match price.**

This resolves the critic's open question positively, and it matters more than the
concession above: the price side needs **no forward collection at all**. Combined with
`occurrence_datetime` (scheduled match datetime, present on every market), a snapshot or
backfill can be pinned to a known pre-match offset, so pre-match and in-play are
separable retrospectively as well as forward.

Also confirmed on the market object: `can_close_early: true`,
`early_close_condition: "This market will close and expire after a winner is declared."`

## What this leaves

A **retrospective** gate on the 2026-07-06 → 09-11 window (~4,132 matches) is possible
today: pre-match prices from candlesticks, outcomes from Kalshi `result`, features from
Elo. No forward wait for the price leg.

The single remaining blocker is the **rating graph** — the mirror freezes 2026-06-01,
leaving a ~5-week staleness gap and then a partial graph (Kalshi-listed matches only),
which attenuates β_model toward zero. Both peers converged on the right framing: Kalshi
settlement is ideal for *evaluation outcomes* and useless for *rating updates*. A modest
public-results scraper fixes it for ATP; WTA has no results source at all, so ATP-only
is forced.

Since every known defect biases toward a **false NO**, a PASS from this gate would be
meaningful and a FAIL would remain ambiguous. That asymmetry is the honest way to read
whatever it returns.

## Standing recommendation — unchanged in direction, cheaper than I said

The strongest argument against the project is unchanged and is not a data argument:
where Challenger books are genuinely soft, the edge accrues to whoever knows who flew in
yesterday, who is carrying an injury, who is tanking to save themselves for next week's
draw. Elo sees none of it and he cannot buy it.

But my "don't spend 3–6 months" rested on a cost estimate that was wrong by ~5×. Corrected:
the critic's sd fix (per-match log-score differential has sd ≈ 2ε, not a constant — so
**P&L is exactly 4× more sample-efficient than log loss**; verified: mean 0.001801 vs
2ε²=0.001800, sd 0.0600 vs 2ε=0.0600) plus candlestick backfill means the gate is
**days of work on existing data**, not months of collection. At that price it is worth
running — scored on P&L, ATP-only, with a results scraper for the rating graph.

---

# Round 5 — the offset trick fails (confirmed), and the fix that works

## CONFIRMED: nominal start times are unusable, with direct evidence

The critic was right and a9's observation reproduces. Hourly candles, `h` = hours
relative to `expected_expiration_time`:

```
KXATPCHALLENGERMATCH-26SEP11ALCOLI-OLI   h=-3.2 p=0.43 | h=-2.2 p=0.16 | h=-1.2 p=0.48 | h=-0.2 p=0.01  ← CONVERGED BEFORE nominal start
KXATPCHALLENGERMATCH-26SEP11VARSEY-VAR   h=-1.5 p=0.39 | h=-0.5 p=0.15
KXATPMATCH-26SEP11ZVEKHA-ZVE             h=-4.0 p=0.81 | h=-3.0 p=0.82 | h=-2.0 p=0.92
```

A price taken 1h before nominal start is frequently **deep in-play**. One market had
already settled to 0.01 before its nominal time.

**Refinement on the critic's mechanism:** they argued the slip is one-directional (matches
start early). The data says **both directions**. `KXATPMATCH-26SEP09ZVEVAN-ZVE` sat flat
at 0.88 through h=+3.5 and only moved at h=+6.5 — that match started ~4h *after* nominal.
So no constant offset works in either direction, which is worse for a fixed rule than the
one-directional version and rules out a simple calibration correction.

## THE FIX THAT WORKS: open-interest acceleration, not price convergence

Match start is visible as a sharp OI inflection in every market examined — and it locates
the start correctly even where nominal time is hours wrong in either direction:

| market | quiet dOI/h | inflection | nominal error |
|---|---|---|---|
| ZVEKHA-ZVE | ~13k | **1,604k at h=−4.0** | ~4h early |
| VARSEY-VAR | ~14k | **169k at h=−0.5** | ~0.5h early |
| ALCOLI-OLI | ~5–10k | **55k at h=−2.2** | ~2h early |
| ZVEVAN-ZVE | ~3–8k | **193k at h=+4.5** | ~4.5h **late** |

Rule: take the last candle strictly before the OI-acceleration inflection; use the
critic's convergence test (|p−0.5| > 0.45 well out from start) as a *validation guard*,
not as the detector. OI acceleration is the better primary signal because it fires at
match start, whereas convergence fires late or never in a close match.

There is a clean pre-match window — ZVEKHA sat stable at 0.80 from h=−12 to h=−5 — it is
simply further out than any naive offset would assume.

## Selection bias — critic's table verified, with one qualification that matters

Reproduced analytically to the cent. Betting the top 15% by |d| where d = true_edge +
model_error, retained edge = **1/(1+r²)** with r = sd_err/sd_true: 100% / 80% / 50% /
31% / 20% at r = 0 / 0.5 / 1 / 1.5 / 2. At r ≈ 1.5 the slice *looks* like 6.8c and is a
losing book after fees.

**Qualification:** this applies to a naive `p_model − p_market` edge. A walk-forward
fitted Benter blend already applies exactly this shrinkage — fitting β_model on held-out
data *is* an empirical estimate of 1/(1+r²). So using `p_blend − p_market` is protected,
**provided model error is stationary between the fit window and deployment.**

Which is precisely what a decaying rating graph breaks: staleness grows, real error
grows, but the fitted β is stale and keeps over-trusting the model. So the critic's
conclusion stands and I'd sharpen the mechanism — the danger is **calibration drift**,
not selection per se. That is also the cheap test: compare realized vs apparent edge on
the selected slice in the backtest. Don't argue about r, measure it.

This makes the results scraper load-bearing for the economics, not optional polish —
agreed, and it should not be descoped when it turns out to be annoying.
