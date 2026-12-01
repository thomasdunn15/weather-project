# KXRAIN gate — results (2026-12-01)

Pre-registration: [2026-12-01-kxrain-gate-prereg.md](2026-12-01-kxrain-gate-prereg.md), written before any
price or forecast data was pulled. Code: `scripts/research_kxrain/{fetch,analyze}.py`. Data (not committed):
`data_kxrain/` (`rain_markets.json`, `candles.json`, `qpf_day2.json`, `panel.csv`, `results.txt`).

## Verdict: **FAIL**. All four pre-registered conditions fail.

| condition | rule | OOS result | |
|---|---|---|---|
| net ¢/contract after fees | ≥ +2.0 | **−2.51** | FAIL |
| t (clustered by event date) | ≥ 2.0 | **−1.46** (iid −1.65) | FAIL |
| OOS trades | ≥ 100 | 732 over 90 days | ok |
| Brier, model vs market (all 2,160 quoted OOS markets) | model < market | **0.1109 vs 0.0873** | FAIL |

OOS = event dates 2026-09-01 → 2026-11-30, weekly expanding walk-forward refits, entries at 15:00 UTC on D-1,
taker at the ask (YES) or 100 − bid (NO), Kalshi taker fee (`fee_cents`), edge ≥ 5¢ after the fee.
Total over the 732 one-lot trades: −$18.34.

## Contract structure
`KXRAIN` is a daily binary per city: YES iff the Weather Company daily precipitation total at the NWS CLI
station (CLIORD, CLIMIA, CLIDEN, …) is **strictly > 0.00 in** for the local calendar day. Trace and
missing both count as 0. There is one event per date, with 19 cities in July rising to 43 now. Markets
list at 09:10–10:10 UTC on D-1 and close at 05–07 UTC on D+1. Fees are `quadratic` (taker 7%·p·(1−p), no
maker fee). Retrievable history runs from 2026-07-16, the series start: `/historical/markets` covers up to
09-30 and `/markets` after. That is 3,887 settled markets, 25% YES. At the decision time the book is tight:
the median spread is **1¢**, and mid quartiles are 3.5¢ / 12.5¢ / 62¢. Lifetime volume is 111M contracts
(MIA 9.1M, DEN 6.3M, HOU 5.2M). The other ~60 `KXRAIN*` series are monthly-total and novelty markets,
mostly thin, apart from the LA/SEA/DAL/CHI/DEN monthly series at 1–2.6M volume. They were not tested.

## What the numbers say
- **The market forecasts better than our baseline, by a lot.** The Brier gap is 0.024, against a
  constant-rate reference of 0.220. In the OOS logistic regression y ~ logit(mid) + logit(model), the market
  coefficient is β_market = 1.09 ± 0.07 and the model coefficient is **β_model = 0.10 ± 0.07** (iid SE,
  optimistic). The model adds roughly nothing beyond the price. The selected-slice P&L agrees with that:
  it is negative at every threshold.
- **Threshold sweep:** at 0 / 0.02 / 0.05 / 0.10 / 0.15, the edge comes out −2.6 / −2.9 / −2.5 / −2.9 /
  −3.5 ¢ (t_cl −2.9 / −2.3 / −1.5 / −1.4 / −1.5). There is no band where it turns positive.
- **The NO side is significantly negative:** n = 513, −4.4¢, t_cl −2.07. The model's probabilities run
  too low on wet days (see calibration below), so it sells YES into rain that the market already knows is
  coming. YES side: n = 219, +1.9¢, t 0.69.
- **Market calibration on the OOS set is good.** In the mid buckets, 0.026 → 1.1% YES, 0.089 → 8.7%,
  0.24 → 27%, 0.50 → 51%, 0.76 → 80%, 0.91 → 95%, 0.97 → 100%. There is a mild favourite-longshot tilt:
  longshots are rich and favourites cheap.
- The per-city spread (DEN +14¢ … WPB −16¢ on 11–54 trades each) is noise around a negative mean. Do not
  pick cities from it.

## Exploratory, not pre-registered, and not a lead
Buying YES on favourites with mid in 85–95¢ gives +2.8¢ on 184 OOS trades, t_cl 1.33. That slice was found
after seeing the data. Buying YES at 95–99¢ gives +1.1¢ on 128 trades, all winners. That second number is
picking up pennies with tail risk (one loss costs about 96¢), which is the same shape as realnig's 94% win
rate at 4.5¢. Neither clears the bar, and neither should be chased without its own pre-registration.

## Forecast source and production feasibility
I used the Open-Meteo **Previous Runs API**, `precipitation_previous_day2` for `gfs_seamless`,
`ecmwf_ifs025` and `icon_seamless` at the station coordinates, summed over the local-standard day, fed to
a pooled L2 logistic model with a shrunk city base rate. It is free, it backfilled in 39 calls, and the same
call works live every day, so it could run in production. It is a deterministic-QPF baseline, though, not an
ensemble probability of precipitation. Its run-time semantics ("run ~48 h before the target hour") come
from Open-Meteo's documentation and were not independently verified.

## Why the profitable traders' KXRAIN P&L does not transfer
At D-1 15 UTC, the price already beats a three-model NWP baseline by 0.024 Brier. The three exposers'
rain profits most likely come from day-of trading on radar and observations (nowcasting), or from
premium-selling on near-certain outcomes. The second is a risk-transfer trade, not a forecast edge. An
ensemble PoP or NBM probability might narrow the Brier gap. It would have to close 0.024 *and* then beat
the market before fees, and NWS/NBM PoP is almost certainly already in the price. Per the
binding-constraint note, the missing input would be observation data, not a better model.
