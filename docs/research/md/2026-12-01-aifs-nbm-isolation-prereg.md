# Pre-registration — AIFS-ENS / NBM isolation gate for Miami daily highs

Written 2026-12-01 ~14:35 UTC, **before any P&L was computed**. Only data-coverage queries
(row counts, date ranges, price-snapshot coverage) had been run when this was written.
Branch `research/aifs-nbm-isolation` (worktree `/home/tdunn/wt-aifs-nbm`), research only.

## Question
Does adding AIFS-ENS and/or NBM to the Miami (KMIA, `KXHIGHMIA`) daily-high model produce
**walk-forward out-of-sample trading edge after taker fees** that the production model
(EMOS on flat-pooled GEFS+IFS = `combined`, 00Z, rolling 45-day window) does not?

## The P1 confound, and how this design removes it
`project_p1_aifs_finding` (2026-06-20) reported `combined_aifs_ens` as the first config to
clear the skill kill-bar, but flagged it as **confounded**: in the harness
(`scripts/analysis/forecast_model_skill.py`, branch `research/p1-aifs`) `combined_aifs_ens`
was the only config built with `weighting="model"` — its EMOS inputs were the mean and the
**stdev of the three per-model means** (GEFS, IFS, AIFS-ENS) — while the baseline it was
compared to, `combined`, is a **flat 81-member pool** (mean and ensemble stdev of all members).
So the comparison changed two things at once: (1) the input set (+AIFS-ENS) and (2) the
predictor construction (flat member pool → equal-weight model means with inter-model spread
as the variance predictor). The gain could come from either. A secondary issue: each harness
config was scored on its own available dates (`combined` on the full window, `combined_aifs_ens`
self-restricted to the AIFS-ENS sub-window), so baseline and candidate were not on identical
training/eval samples.

This design removes both:
1. **Weighting control.** Add `gi_mw` = GEFS+IFS with the *same* `model` weighting as P1
   (mean and stdev of the two per-model means). AIFS-ENS's marginal contribution under that
   construction is `cae_mw − gi_mw`. A flat-pooled `cae_flat` (GEFS+IFS+AIFS-ENS, 131 members)
   is also scored, so AIFS-ENS is tested with no weighting change at all vs production.
2. **Identical samples.** Every config is trained and evaluated on one common date set: dates
   where GEFS, IFS, AIFS-ENS and NBM 00Z runs **and** the KMIA observation all exist
   (2025-07-15 → 2026-06-18). EMOS training windows draw only from that set too, so configs
   differ only in their input forecasts.

## Configs (all scored identically)
EMOS = production `fit_emos` (CRPS-minimising `N(a+b·m, c+d·s²)`), calendar window
`[D−45, D−1]` restricted to common dates, `min_train_days = 30` (production defaults; the
window is **not** re-tuned, per `project_rolling_emos_finding`). Daily high = per-member
`MAX(tmax_f)` over the local (America/New_York) day from the **00Z init on D** (production
`compute_daily_highs` semantics). Brackets from production `KXHIGHMIA` contracts;
`gaussian_to_bracket_probs`.

| name | inputs | construction | role |
|---|---|---|---|
| `B0 combined` | gefs+ifs | flat member pool | **production baseline** |
| `B1 gi_mw` | gefs+ifs | mean / stdev of model means | weighting control (not a candidate) |
| `C1 cae_mw` | gefs+ifs+aifs_ens | mean / stdev of model means | P1's config |
| `C2 cae_flat` | gefs+ifs+aifs_ens | flat member pool | +AIFS-ENS, no weighting change |
| `C3 cnbm_flat` | gefs+ifs+nbm | flat member pool (3 NBM pseudo-members) | P1-NBM's config |
| `C4 cnbm_mw` | gefs+ifs+nbm | mean / stdev of model means | NBM with a non-diluted weight |
| `C5 aifs_ens` | aifs_ens | its own 50 members | AIFS-ENS alone |
| `C6 nbm` | nbm | 3 pseudo-members (μ, μ±σ) → mean μ, stdev σ | NBM alone |

K = 6 candidates. (NBM-as-EMOS-covariate is a different EMOS method and is out of scope.)

## Trading rule (identical for every config = production KMIA)
- Decision time **15:30 UTC on D**; market = latest `prices` snapshot per ticker with
  `snapshot_at ≤ 15:30Z` (and ≥ 13:30Z, so stale quotes are excluded).
- `edge = model_P − (bid+ask)/200`; fire every bracket with `|edge| ≥ 0.10` (raw, no blend,
  no top-N cap — production KMIA config).
- Taker entry at the recorded quote: YES @ ask, NO @ 100−bid; entries ≤0 or ≥100 skipped.
- 1 contract per signal, held to settlement; net = payout − entry − taker fee
  (`trade_net_cents` rule: `contract_resolved_yes(round(obs))`, `catalog.fee_cents(entry, kalshi, maker=False)`).

## Walk-forward OOS
EMOS is refit every day on strictly-earlier data, the threshold (0.10), window (45), decision
time and fee rule are fixed a priori, and the config list is fixed above — so **every evaluated
day is out-of-sample**; nothing is fit on the evaluation period. Evaluation days = common days on
which **all eight** configs produce an EMOS prediction and prices exist. Split for robustness:
first half / second half of the evaluation days (chronological).

## Metrics
- n trades, net ¢/trade, total ¢, win rate.
- Δ¢/trade vs B0 (and C1/C4 also vs B1).
- **Paired test**: per evaluation day, `diff_d = P&L_cand(d) − P&L_base(d)` (0 on no-trade days);
  t = mean/(sd/√n) over all evaluation days.
- **OOS Sharpe**, repo convention (`diagnostic_city_params.py`): daily P&L over days with ≥1
  trade, `mean/sd × √(trading-days per year)`.
- **CRPS**: mean closed-form Gaussian CRPS of the EMOS forecast vs observed high, evaluation days.
- Full-sample diagnostics (per `project_selection_amplifies_model_error`): all-bracket Brier
  of model vs market, and a logistic fit `logit(y) = α + β_m·logit(P_model) + β_k·logit(P_mkt)`
  on all priced brackets. Reported, not gating.

## PASS rule (numeric; may be tightened after seeing data, never loosened)
A candidate PASSES only if **all** hold on the evaluation days:
1. Δ net ¢/trade vs B0 ≥ **+2.0¢**;
2. paired daily-P&L t vs B0 ≥ **2.64** (one-sided α = 0.025 Bonferroni-corrected for K=6;
   tightened from the suggested 2.0 because six candidates are tested);
3. candidate OOS Sharpe ≥ **2.5**;
4. candidate mean CRPS < B0 mean CRPS;
5. Δ¢/trade vs B0 > 0 in **both** halves (sign robustness, tightening);
6. for model-weighted candidates (C1, C4) **also** Δ¢/trade ≥ +2.0 and paired t ≥ 2.64 vs the
   weighting control B1 — otherwise the gain is attributed to the weighting, not the new model.

Verdict:
- **PASS** — at least one candidate meets 1–6.
- **INCONCLUSIVE** — no candidate passes, but one meets every point-estimate criterion
  (1, 3, 4, 5, 6-point-estimate) and fails only on the t threshold(s).
- **FAIL** — otherwise.

Even a PASS is not a deploy decision: it would be ~290 days of one city on partly hourly
(pre-April-2026) price snapshots, and forward collection of AIFS-ENS/NBM stopped in June
(see results doc).

## Known limitations stated up front
- Prices before ~2026-04 are ~hourly snapshots (≈35/ticker), 5-minute after; the ≤15:30Z quote
  can be up to ~1h old in the early period. Applies equally to all configs.
- Top-of-book only; no depth / size impact (1 contract per signal).
- ~290 evaluation days, one city: low power for a +2¢ difference.
