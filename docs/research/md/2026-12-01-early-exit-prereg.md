# Early-exit GATE — pre-registration (2026-12-01)

Written BEFORE any exit path was computed. Research only: no orders, no config changes.

## Question
For Miami daily-high trades (KXHIGHMIA, Kalshi), does an intraday early-exit rule beat
hold-to-settlement, and does it make LOWER entry-edge thresholds profitable?

## Theory (what we expect, and the only channel that can work)
Current P&L is sunk. Exiting is +EV only if `bid − exit_fee > E[settlement value | info now]`.
The prior gate (intraday fair-value, 2026-07-05) found the market predicts Miami settlement far better
than our intraday fair, so we cannot out-forecast the bid. The only channel is a *predictable bias in
the market's own intraday price* for the contracts we hold (e.g. overreaction / longshot bias), which a
mechanical exit rule could harvest. Prior: exits lose (they pay a second taker fee + half-spread and
throw away the residual edge of the entry). The diagnostic below measures this directly.

## Data
- Entry signals: production config "B0 combined" (GEFS+IFS 00Z members, flat pool, rolling 45-day
  EMOS, min 30 training days, walk-forward — trains only on days < target), reused from
  `/home/tdunn/wt-aifs-nbm/scripts/analysis/aifs_nbm_isolation.py`. Edge = p_model − mid.
- Entry & exit prices: `orderbook_snapshots` (Kalshi, ~5-min). NOT the `prices` table (it only has
  ~14:30–15:00Z data). Entry = last snapshot in [15:00, 15:30]Z on the target date; YES ask =
  100 − best NO bid, YES bid = best YES bid. BUY_YES pays ask; BUY_NO pays 100 − YES bid.
- Exit: position-side bid (YES bids for a YES holding, NO bids for a NO holding) at each later snapshot
  of the target date's trading session (through 05:00Z next day). Size = 1 contract (matches the
  harness); also report the 10-contract depth-walked exit as a robustness column.
- Fees: `fee_cents(price, "kalshi", maker=False)` on entry AND on exit (taker both ways). Hold pays
  entry fee only. Settlement = `contract_resolved_yes` on observed KMIA high (`trade_net_cents` rule).
- Venue scope: Kalshi only (163 days with books). Polymarket left for follow-up.

## Entry thresholds
|edge| ≥ {0.05, 0.075, 0.10}.

## Exit-rule family (16 rules, grids fixed here)
- HOLD (baseline).
- TP(X): exit at first snapshot with position bid ≥ entry + X; X ∈ {5, 10, 15, 20, 30}¢.
- SL(Y): exit at first snapshot with position bid ≤ entry − Y; Y ∈ {10, 20, 30, 40}¢.
- TIME(H): exit at first snapshot at/after H:00Z; H ∈ {17, 19, 21, 23}.
- EDGEGONE(k): exit at first snapshot where position-side mid ≥ entry fair − k (market has converged
  to our entry fair value: fair = p for YES, 1 − p for NO); k ∈ {0, 5, 10}¢. Exit at the bid.
A rule that never triggers holds to settlement. A snapshot with no bid on the position side cannot exit.

## Walk-forward split
Evaluation days sorted by date; first half = selection, second half = OOS. For each threshold, the rule
with the highest first-half mean net ¢/trade is selected (HOLD is eligible; if HOLD wins, the exit
improvement is 0 by construction → FAIL for that threshold).

## Statistics
Paired difference d = net(rule) − net(hold), summed per day (day-clustered, since same-day trades are
correlated); t = mean(daily d)/se. Multiple-testing correction: one selected rule per threshold, 3
thresholds → Bonferroni, two-sided α = 0.05/3 → critical **t = 2.39**. All 16×3 OOS cells are reported
descriptively; any non-selected cell would need t ≥ 3.3 (α = 0.05/48) to be noted, and cannot PASS.

## PASS rule (numeric)
PASS iff, for some threshold, the first-half-selected rule on the second half:
1. beats HOLD by ≥ +1.5¢/trade net, with day-clustered paired t ≥ 2.39; AND
2. either (a) the threshold is 0.10, or (b) the threshold is < 0.10 and the exit-managed strategy is
   itself net positive OOS with day-clustered t ≥ 2.39 (the user's claim: "exits let us take lower-edge
   trades").
INCONCLUSIVE iff the point estimate clears +1.5¢ (and, for (b), net > 0) but the t-bar is missed.
FAIL otherwise. Even a PASS is a paper-test trigger only — the deploy bar (OOS Sharpe > 2.5) is separate.

## Diagnostic (reported regardless)
Market-bias test on held positions: at each hour h after entry, mean of
`settle_value − (bid_h − exit_fee)` (positive ⇒ holding beats exiting at h), overall and split by
whether the position is up or down vs entry (overreaction would show as a sign flip between them).
