# Pre-registration — KXLOWTMIA two-sided market-making, exit cost included

Written 2026-12-01 ~14:25 UTC, BEFORE any exit-cost result was computed. Nothing below
may be loosened after the data is seen; it may only be tightened (and any tightening is
logged in the results doc with its reason).

## Question
The 2026-09-20 replay (`scripts/analysis/mm_adverse_selection.py`) put KXLOWTMIA maker
P&L at +2.33c/contract on a 15-min mark-to-MID. Mid is not an exit price. Does a
two-sided maker on Miami daily-LOW contracts still make money once the inventory it is
left holding has to be **exited at a real price** (crossing the observed book, with
depth, with taker fees), on a realistic fill assumption, out of sample?

## Data
- `orderbook_snapshots` (full depth, every 5 min) for `KXLOWTMIA-*`. Coverage
  2026-08-24 15:41 → 2026-11-18 23:56 UTC.
- Public Kalshi trade prints (read-only GET, `/historical/trades` before the
  2026-10-02 cutoff, `/markets/trades` after; union, de-duplicated by `trade_id`).
  Used ONLY to decide whether a resting quote would have been hit. No orders, no
  authenticated calls.
- Settlement: `observations.low_temp_f` for KMIA, resolved with the inclusive bracket
  semantics of `evaluation.contract_resolved_yes`.
- `contracts` for bracket metadata and `last_trading_time`.

**Sample window:** contracts with `target_date` 2026-08-25 .. 2026-11-17 (full book
coverage over each contract's life).
**Split (chronological, by target_date):** H1 = 2026-08-25..2026-10-06 (43 days),
H2 / OOS = 2026-10-07..2026-11-17 (42 days).
There are no fitted parameters — the quoting policy below is fixed before looking — so
"walk-forward" reduces to: everything is out of sample, and H2 is the pre-declared
holdout that carries the t-test. H1 must agree in sign.

## Quoting policy (fixed ex ante)
At every orderbook snapshot `s_k` of a contract (before `last_trading_time`) with both
sides of the book present:
- best YES bid `B` = max price on side `yes`; best YES ask `A` = 100 − max price on
  side `no`.
- Quote only if `A − B ≥ 3` (so improving both sides by 1c leaves a non-crossed quote).
- Post YES bid `b = B+1` and YES ask `a = A−1`, **2 contracts each** (lerugi clip size).
- The quote lives for the interval `(s_k, s_{k+1}]`; skip the epoch if the next
  snapshot is > 7 min away.
- No fair-value skew (we quote around the market's own book). This tests pure spread
  capture; an EMOS skew would only be added if this passes.

## Fill assumption (the load-bearing one)
- **F-TRADE (primary):** bid filled iff a public trade in `(s_k, s_{k+1}]` had a
  taker SELLING YES (`taker_side='no'`) at `yes_price ≤ b`; ask filled iff a taker
  BUYING YES (`taker_side='yes'`) at `yes_price ≥ a`. We were alone at the improved
  level, so a taker reaching it hits us first. Fill qty = min(2, Σ qualifying count).
  Fill price = our quote.
- **F-THROUGH (strict sensitivity):** same, but the trade must print strictly
  THROUGH our level (`< b` / `> a`) — proof of fill regardless of queue position.
- **F-BOOK (snapshot-only sensitivity):** bid filled iff the next snapshot's best ask
  `≤ b` (book crossed to our level); ask symmetric. No trade data used.

## P&L definition (per contract, cents)
Entry fee: maker, per order, Kalshi rounding: `ceil(0.0175·C·p·(1−p)·100) / C` cents
per contract (C = contracts in the order, p = price in dollars).
Taker fee: same with 0.07. No settlement fee.

If BOTH sides fill in the same epoch, the paired quantity is a round trip:
`(a − b) − maker fee(bid) − maker fee(ask)`, no exit needed.
Unpaired inventory is exited by one of:
- **X-CROSS (primary):** at `s_{k+1}` (the first snapshot after the fill) cross the
  observed book walking depth: long YES sells into `yes` bids, short YES buys YES by
  walking `no` bids (YES price = 100 − no price). Taker fee on the exit order. If that
  side of the book is empty / too thin, take what is there and retry the remainder at
  each following snapshot up to 30 min; anything still open is held to settlement.
  Justification: this is the conservative, assumption-free exit — it needs no second
  fill, so it cannot be flattered by the fill model.
- **X-HOLD:** hold to settlement (100/0). Reported because it is the zero-exit-cost
  alternative; prior replay found it noise.
- **X-PASSIVE (realistic-maker sensitivity):** leave the opposite-side quote resting
  at the entry epoch's level; it fills under the same fill model in later intervals;
  exit there with a maker fee; if not filled within 60 min, X-CROSS at the 60-min
  snapshot.
Each fill is treated as its own position (no cross-epoch inventory netting except
via X-PASSIVE).

## Statistic
Headline = pooled net ¢/contract = Σ net P&L / Σ contracts filled.
Significance = clustered by target_date: per-day net ¢/contract
(Σpnl_d / Σq_d) over days with ≥1 fill; t = mean / (sd/√n_days).

## PASS rule (primary = F-TRADE × X-CROSS)
PASS iff ALL of:
1. H2 pooled net ≥ **+1.0 ¢/contract**;
2. H2 day-clustered **t ≥ 2.0**;
3. H1 pooled net **> 0**;
4. (tightening vs the suggested default) F-THROUGH × X-CROSS H2 pooled net > 0 —
   if this fails while 1-3 pass, the verdict is **INCONCLUSIVE**, not PASS (edge would
   then depend on the queue-position assumption).
INCONCLUSIVE also if H2 has < 20 days with any fill.
Otherwise **FAIL**.
X-HOLD, X-PASSIVE and F-BOOK are reported for interpretation; they cannot rescue a
FAIL on the primary.

## Known limits (stated now)
- 5-min book snapshots: the exit book is up to 5 min after the actual fill.
- We would be a participant: our improved quotes change the flow and the spread.
- Trade prints do not tell us whether a taker would have traded with a quote that was
  not there; F-TRADE assumes the same taker flow.
- This is gross of model/infra cost and of capital lock-up (T+1).
