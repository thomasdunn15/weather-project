# Results: the AIFS-ENS and NBM isolation gate for Miami daily highs

Pre-registration: [2026-12-01-aifs-nbm-isolation-prereg.md](2026-12-01-aifs-nbm-isolation-prereg.md), written before any P&L was computed.
Script: `scripts/analysis/aifs_nbm_isolation.py`. It is read-only and ran under `flock` at 15:32 UTC.
Raw output is in the session scratchpad, `iso_run.log`.

## Verdict: FAIL

No candidate meets the pre-registered rule. None comes close on any single criterion: the best gain over the
baseline is +0.65¢/trade against the required +2¢, the best paired t is 1.17 against the required 2.64, and the
best OOS Sharpe is 0.90 against the required 2.5.

## Sample
- **Common dates:** 331 days, 2025-07-15 to 2026-06-18. On every one of these days GEFS (31 members), IFS (50),
  AIFS-ENS (50), NBM (3 pseudo-members) and the KMIA observation all exist.
- **Evaluation days:** 300, 2025-08-14 to 2026-06-18. These are the days where all 8 configs have a walk-forward
  EMOS fit and a price is available. The second half starts 2026-01-12.
- **Dropped days:** C1 had 1 EMOS fit fail with an optimizer ABNORMAL error. That day is skipped for all configs,
  which is how the P1 harness also handles it.

The one implementation detail decided after the data was seen is this skip of failed fits. It is consistent with the
pre-registered rule that every config needs a prediction on an evaluation day, and it removed 1 day.

## Per-config table
Settings: 1 contract per signal, taker fee, |edge| ≥ 0.10, quote taken at or before 15:30Z.

| config | n | days | net ¢/tr | win % | total $ | OOS Sharpe | CRPS | Δ¢/tr vs B0 | paired t vs B0 | Δ by half (H1 / H2) | Δ¢/tr vs B1 | t vs B1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B0 combined (prod) | 495 | 237 | +1.27 | 45.1 | +6.27 | 0.60 | 0.778 | — | — | — | +0.14 | 0.09 |
| B1 gi_mw (control) | 506 | 247 | +1.13 | 46.4 | +5.72 | 0.54 | 0.780 | −0.14 | −0.09 | +1.46 / −1.44 | — | — |
| C1 cae_mw (P1 config) | 465 | 223 | +1.85 | 48.2 | +8.62 | 0.83 | 0.768 | +0.59 | 0.30 | −0.27 / +1.41 | +0.72 | 0.38 |
| C2 cae_flat | 462 | 222 | +1.86 | 46.8 | +8.59 | 0.85 | 0.767 | +0.59 | 0.30 | −0.25 / +1.48 | +0.73 | 0.31 |
| C3 cnbm_flat | 482 | 230 | +1.92 | 45.9 | +9.25 | 0.90 | 0.775 | +0.65 | 1.17 | +0.87 / +0.48 | +0.79 | 0.60 |
| C4 cnbm_mw | 497 | 241 | +0.38 | 45.3 | +1.88 | 0.18 | 0.784 | −0.89 | −0.53 | +2.71 / −4.40 | −0.75 | −0.59 |
| C5 aifs_ens alone | 561 | 243 | −2.21 | 37.1 | −12.39 | −1.26 | 0.897 | −3.48 | −1.52 | −4.02 / −2.83 | −3.34 | −1.41 |
| C6 nbm alone | 529 | 236 | −0.40 | 41.6 | −2.10 | −0.22 | 0.825 | −1.66 | −0.76 | −0.43 / −2.46 | −1.53 | −0.73 |

Full-sample diagnostics over all priced brackets on the evaluation days:

| config | Brier, model | Brier, market | β_model | β_market |
|---|---|---|---|---|
| B0 combined | 0.0963 | 0.0891 | 0.26 | 0.94 |
| C1 cae_mw | 0.0957 | 0.0891 | 0.17 | 1.00 |
| C2 cae_flat | 0.0952 | 0.0891 | 0.26 | 0.93 |
| C3 cnbm_flat | 0.0960 | 0.0891 | 0.27 | 0.93 |
| C5 aifs_ens alone | 0.1055 | 0.0891 | 0.10 | 1.11 |
| C6 nbm alone | 0.0987 | 0.0891 | 0.20 | 1.01 |

Every config's Brier is worse than the market's, and β_model stays small, between 0.1 and 0.27.

## Reading it
1. **The skill gain is real but small, and it does not reach P&L.**
   - Adding AIFS-ENS improves CRPS from 0.778 to 0.767–0.768, about 1.4%. That matches the P1 finding.
   - It adds about +0.6¢/trade, with t = 0.3. The two halves disagree in sign.
   - NBM flat-pooled gives the most consistent gain: positive in both halves, t = 1.17. It is still a third of the
     required margin, and its CRPS gain is only 0.4%.
2. **The P1 confound mostly resolves in AIFS-ENS's favour, but the gain is too small to matter.**
   - The flat-pooled version (C2) does as well as the model-weighted one (C1). So the CRPS gain belongs to AIFS-ENS,
     not to the weighting change.
   - The weighting control B1 is no better than the baseline B0 (CRPS 0.780 vs 0.778).
   - Model weighting hurts NBM (C4 is worse than C3) and is not a lever for either model.
3. **Neither new model works alone.** AIFS-ENS alone (CRPS 0.897) and NBM alone (0.825) are both worse than GEFS+IFS
   and lose money.
4. **The baseline is far below the bar in this window.** Production `combined` makes +1.27¢/trade with Sharpe 0.60.
   Lifting it by under 1¢ cannot reach 2.5. Brier and β show the market beating the model on every bracket. The
   binding constraint is that the market already prices what these forecasts know, not the choice of NWP inputs.
   This is consistent with `project_paper_6week_recheck` (Miami decaying).

## What the end of forward collection in June means
- **Nothing collects these models now.** The AIFS and NBM ingest code exists only on the unmerged branches
  `research/p1-aifs` and `research/p1-nbm`. No cron line exists in `docs/crontab.txt` or the live crontab.
- **The data simply stops.** The DB has AIFS-ENS through 2026-06-18 and NBM through 2026-06-19, which is where the
  backfills stopped. There was no outage.
- **A production path would need four things:**
  1. merging the ingest code;
  2. a daily cron;
  3. a live readiness check, since AIFS-ENS 00Z lands around 07Z and live_trade's `EXPECTED_MEMBERS` gate would
     need entries for it;
  4. a backfill of the ~5½-month gap from Jun 19 to now, which the 45-day EMOS window needs before it can fit.
- **The gap is probably recoverable.** Per the P0 probe, NBM (AWS) and AIFS-ENS (cloud mirrors) can be backfilled.
  That was not attempted here because downloads were out of scope.
- **Given this FAIL, none of that should be built for Miami trading.** The most a resumed feed could buy is about
  +0.6¢/trade on a baseline that is itself near zero edge.
- **The test was not handicapped by stale data.** It covers only what was collected, and both halves agree that there
  is nothing tradeable.

## Caveats
- Prices before about April 2026 are hourly snapshots; after that they are 5-minute. This affects all configs equally.
- The test uses top-of-book prices only.
- The sample is 300 days of one city, so power to detect +2¢ is limited. Even so, no point estimate came within a
  factor of 3 of the margin, and none came within a factor of about 3 of the Sharpe bar.
- NBM entered as a fitted EMOS covariate was out of scope; it is a different method. Given these Brier and β numbers,
  it would need a large gain to matter.
