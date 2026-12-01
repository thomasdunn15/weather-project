# KXRAIN gate — pre-registration (2026-12-01)

Written at ~14:30 UTC on 2026-12-01, **before** any market price history or forecast data was
pulled. Only the market list (tickers, rules, results, volumes) had been read. Research only, no orders.

## Contract (from the API, `series=KXRAIN`)
Daily binary: "Will it rain in <city> on <date>?" YES iff the Weather Company daily total
precipitation at the NWS CLI station (CLIORD, CLIMIA, …) is **strictly > 0 in**; Trace and
missing count as 0. One event per date, 19–43 cities. Opens 09:10/10:10 UTC on D-1, closes
05–07 UTC on D+1. Fee type `quadratic` (taker 7%·p·(1−p), no maker fee). Retrievable history:
event dates 2026-07-16 → present (`/historical/markets` ≤ 09-30, `/markets` after).

## Universe
All KXRAIN markets with result ∈ {yes, no}, event date 2026-07-16 → 2026-11-30.

## Decision time
**15:00 UTC on D-1** (≈6 h after listing). Market quote = last hourly candle close at or before
15:00 UTC D-1 (no older than 3 h). Need both a YES bid ≥ 1¢ and a YES ask ≤ 99¢, else the market is skipped.

## Forecast (what we could run daily)
Open-Meteo **Previous Runs API**, `precipitation_previous_day2` (runs initialised ~48 h before each
target hour, so every run used is initialised ≤ ~07 UTC D-1 and published before 15 UTC D-1 — no
lookahead) for `gfs_seamless`, `ecmwf_ifs025`, `icon_seamless`, at the settlement station's coordinates,
summed over the **local-standard-time** calendar day D (CLI convention). Free, archived, and the same
call works live every day.

Features per market: for each model, log1p(daily total mm) and number of hours ≥ 0.1 mm; plus
the city's training-window YES rate (shrunk to the pooled rate with 10 pseudo-days).
Model: L2 logistic regression (C=1.0), pooled across cities.

## Walk-forward split
- Train: event dates < 2026-09-01 initially. **OOS: event dates 2026-09-01 → 2026-11-30.**
- Expanding window, refit every 7 days on all event dates strictly before the refit date minus 2 days
  (results must have settled). Each OOS market is scored only by a model fit before its D-1.

## Entry rule (taker, 1 contract per qualifying market)
- Buy YES at ask `a` if `p_model − a − fee(a) ≥ 0.05`.
- Buy NO at `100 − bid` if `(1 − p_model) − (1 − b) − fee(100 − b) ≥ 0.05`.
- `fee` = `weather_markets.expansion.catalog.fee_cents(price, "kalshi", maker=False)` (7%·p·(1−p), ceil, min 1¢).
- P&L per contract = payout (100 or 0) − price − fee.

## PASS rule (all must hold, OOS only)
1. Net P&L ≥ **+2.0 ¢/contract** after fees.
2. **t ≥ 2.0**, with standard errors **clustered by event date** (weather is correlated across cities
   on the same day; an un-clustered t would overstate significance).
3. **≥ 100** OOS trades.
4. Model Brier < market Brier on **all** OOS markets with a valid quote (not just traded ones), where
   market p = YES mid at the decision time.

Reported alongside (not part of the verdict): un-clustered t, threshold sweep 0.02–0.10, per-city
split, YES-side vs NO-side split, and the OOS logistic regression of outcome on
[logit p_market, logit p_model] (β_model ≈ 0 ⇒ the selected-slice P&L is model-error selection, per
the selection-amplifies-error note).

FAIL = any of 1–4 fails with n ≥ 100. INCONCLUSIVE = fewer than 100 OOS trades.
Thresholds may be tightened, never loosened, after seeing data.
