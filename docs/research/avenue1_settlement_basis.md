# Avenue 1 — settlement-source divergence: advocate's brief (tdunn-e1, 2026-09-12)

## 1. The basis is REAL — three independent measurements agree

| source | measurement | one-sided? |
|---|---|---|
| **His own code**, [forecastex.py:18](../../src/weather_markets/forecastex.py#L18) | 63 ForecastEx events, KMIA: **mean −0.71F**, 41% equal / 46% −1F / 13% −2F | "**NEVER above** our CLI high" |
| **a9**, public Polymarket | mean(CLI − bracket mid) **+0.76F**, t=27.3, n=928 | CLI below WU **0% at every station** |
| **me**, same harvest, interval estimator | 33% of CLI highs fall **outside** the WU-resolved bracket; best per-station offset **−1.0F** | **362 of 363** disagreements negative |

Two different WU-settled venues (ForecastEx, public Polymarket) and three estimators
converge on **WU ≈ CLI − 0.7 to −0.8F, strictly one-sided.** a9's mechanism is right and
explains the 0%: CLI takes the max of continuous 1-/5-min ASOS, WU's daily summary comes
from hourly METARs, and a max over sparser samples is **≤** a max over denser ones. That is
one-directional *by construction*.

Stability: monthly mean gap ranges −0.23F (Dec) to −0.52F (Aug) over 9 months — mild
seasonality consistent with the same mechanism (bigger diurnal swings → bigger sampling
advantage), no regime change. After a per-station constant, the residual is roughly
two-sided (871 inside / 89 above / 142 below), i.e. **the bias is largely removed by a
constant** and what remains is noise.

## 2. Strong form or weak form? — HONEST ANSWER: weak, and he already does it

a9 asked which this is. It is **"correct the basis or your existing edge leaks"**, not
"the market prices the basis at zero and I can harvest it."

And the decisive point against the strong form is in his own repo: **he already corrects
it.** `rolling_offset()` (45d) is live in `live_trade_forecastex.py`, and
`implied_settlement_highs()` recovers ForecastEx's own settled value from the strike
ladder — the *correct* fix, since it never touches CLI at all. The BASIS WARNING has been
in the module docstring since August. This is **already-managed risk, not undiscovered
edge.** Avenue 1 as "settlement divergence = new alpha" does not survive contact with the
code.

## 3. The genuinely new finding — the contradiction resolves, and it implicates LAX

`rolling_offset` computes `mean(settled − model_mu)` — **WU minus MODEL**, not WU minus CLI.
So it measures `basis + model_bias` in one number. Since the basis is **uniform**, every bit
of city-to-city variation in that offset is **model bias**, not basis.

The memory's own heading ("THE CLI→WU OFFSET IS CITY-SPECIFIC") is **mislabeled** — line 34
of that same note says the measured quantity is "the naive *model's* bias against the WU
settlement." Decomposing, with basis ≈ +0.76F uniform:

    model_mu − WU  =  (model_mu − CLI)  +  0.76
    KMIA:  +1.02   =>  model runs  +0.26F WARM vs CLI
    KLAX:  +0.02   =>  model runs  −0.74F COOL vs CLI

**So his KLAX EMOS is ~0.74F cool-biased against CLI while KMIA is ~0.26F warm** — a ~1.0F
spread between cities on the same source.

⚠️ **And that may explain the LAX ForecastEx edge — as two errors cancelling.** The memory
says ForecastEx LAX "prices 0.65F cool; we capture it by accident." If his LAX model is
~0.74F cool vs CLI and WU settles ~0.76F below CLI, his model's own bias very nearly
*cancels the basis* at LAX. That is not edge; it is two mistakes pointing opposite ways.
It predicts the LAX edge would **evaporate if he fixed the model bias**, and could **flip
sign on a CLI-settled venue**. Stated as a hypothesis consistent with the numbers — I have
not measured model-vs-CLI directly, and that is the measurement to run (§6).

## 4. The venue question — right economics, wrong venue

a9 asked me to press zero-maker-fee hardest. The economics are right and the conclusion
(this is a **venue** finding, not a settlement finding) is right. But it is pointed at a
venue he probably cannot use, and the same economics already exist on one he trades:

- The backtest targets **polymarket.com** (Gamma/CLOB) — the offshore venue.
- His live client is **`api.polymarket.us`** ([polymarket.py:32](../../src/weather_markets/polymarket.py#L32)) — QCX LLC, CFTC DCM+DCO, US retail. A different entity. US persons have historically been geo-blocked from polymarket.com. **This needs his confirmation before any of the backtest numbers mean anything.**
- **polymarket.us already pays makers a REBATE of −0.0125** — strictly better than zero — and **settles NWS CLI**, so it has *no basis problem at all*. Known since 2026-08-09.

So: the fee insight is real and important, but it is not news and not on the venue a9 measured. The Kalshi cost floor (~2.25c) versus a maker rebate is the single biggest lever in the book — and it is already available on a venue he is already live on.

## 5. Non-decay — true, but it cuts both ways

a9's framing is right that a definitional difference does not decay like a forecast edge.
But **non-decaying ≠ unexploited.** The same permanence that stops it decaying also means
every other participant has unlimited time to find it, and his own repo found it in August.
A structural constant is the *easiest* thing for a market to price. Permanence is a reason
to trust the *correction*, not a reason to expect the *market* to keep missing it.

## 6. Cheapest decisive measurement

**Measure `model_mu − CLI` per city, directly, from `forecasts` + `observations`.**
One query over data he already has. It resolves everything above at once:
- If KLAX ≈ −0.74F and KMIA ≈ +0.26F, the decomposition holds, the memory heading is wrong,
  and **the LAX edge is two errors cancelling** — which changes what he should trade.
- If both are ~0, then my uniform-basis number is the contaminated one (the bracket-midpoint
  proxy assumes WU is uniform within `[lo,hi]`, which it is not) and I concede.

Second, nearly free: **re-run a9's public-Polymarket backtest with the +0.76F correction
applied.** If results barely move, the backtest was already basis-clean (it uses market
resolutions as truth, so it should be) and the basis story is irrelevant to those numbers.

---

# Avenue 2 — venue breadth / maker economics (tdunn-e1)

## Q2 (the serious one): there is NO maker fill history on ANY Polymarket venue

| venue | maker fill evidence |
|---|---|
| Kalshi | KORD 90% / KMIA 52% / Dallas 0% (`project_fill_rate_forward_test`) |
| ForecastEx | **zero fills, ever** |
| polymarket.us | live probe 2026-08-20..27: 10 orders, 8 filled, **1,450 ordered → 917 filled (63%)** — but **all IOC marketable limits = TAKER** ([polymarket.py:145](../../src/weather_markets/polymarket.py#L145), `live_trade_polymarket.py:5`) |
| polymarket.com | never traded; access unconfirmed |

So the 63% is a *crossing* rate with a 2c slippage allowance, not a maker fill rate. **The
entire POST column rests on a fill assumption never tested on this venue, in either
direction.** His only maker evidence is Kalshi, where it ranges 0% to 90% *by city* — and
KMIA, the one city that passes halves here, is the 52% one.

POST is an **upper bound**; CROSS is the floor. True P&L lies between, and where it lands is
exactly the unmeasured number. Concede this fully: it is the weakest link in Avenue 2.

**But it is cheap to fix.** Flip the TIF from IOC to a resting non-marketable limit on the
existing live probe and measure. Weeks, not quarters — and it is the only input that matters.

## Q1: t=1.24 on 60 days — what's actually needed

    implied annualised Sharpe = 1.24 / sqrt(60/365) = 3.06
    SE(Sharpe) ~ 1/sqrt(years)  = 2.47      95% CI ~ [-1.8, +7.9]
    to reach t=2.0: 156 days | t=2.5: 244 days | 80%-power confirm of S>2.5: ~1.25 yr

The point estimate clears his bar; the interval contains zero comfortably. By the
confirmation invariant it is ~1.25 years — same answer as tennis.

**But that is the wrong bar here, and this is the advocate's real point.** That invariant
prices confirming a *new* edge from scratch. This is not new: Miami is already validated on
Kalshi, and transfer is already measured — `project_polymarket_us_venue_finding` found
same-bracket hourly mids tracking Kalshi within 0.5c median / p90 <2c, i.e. **edge transfers
1:1**. Signal: validated. Transfer: measured. The *only* unvalidated input is the maker fill
rate — one number, measurable in weeks. Don't pay 1.25 years to re-confirm what is already
known.

## Q3: is POST-beats-CROSS an edge? No — largely an accounting artifact. Concede.

POST and CROSS differ by the fee (0 vs 0.05·p(1−p) = 1.25c) and the half-spread (earned vs
paid). "Not paying costs beats paying costs" is tautological, and it would hold for a
strategy with no edge at all.

**The non-tautological content is the size of the gap**, which measures *cost-boundness*.
Chicago swinging −$960 → +$617 means ~$1,577 of cost over 60 days against a gross edge of
roughly the same size. That says these strategies are **cost-bound, not signal-bound** —
which is the one condition under which a maker rebate is transformative rather than
incremental. That reframing is worth more than the POST number itself.

## Q4: same-city second venue — genuine capacity, NOT diversification

Both, precisely:
- **Capacity: real.** Miami caps ~500 contracts on Kalshi on book depth; polymarket.us shows
  ~10,000 within 10c on all 5 stations. More total capital at the same validated edge.
- **Diversification: none.** Same city, same signal, same weather — returns ~perfectly
  correlated. Sharpe does not improve from spreading; it improves only if per-venue edge
  survives at larger size.

**His principle survives** — "two venues @500 beats one @1000" was always a *capacity* claim
about book depth, never a diversification claim, so the same-city objection doesn't reach it.

⚠️ **But concentration risk rises with capacity.** Same signal on two venues means correlated
drawdowns: if the Miami edge decays — and `project_weather_edge_decay_2026-07-29` says
Chicago and Seattle already did — both venues fail together, at double the size, on a
$3,050 book. Capacity gained is single-point-of-failure exposure gained.
