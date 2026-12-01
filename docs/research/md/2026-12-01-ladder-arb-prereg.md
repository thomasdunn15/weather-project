# Pre-registration — Kalshi daily-temperature ladder arbitrage (2026-12-01)

Written **before** any opportunity scan was run. Research only; no orders.

## Question
Within one Kalshi daily-temperature event (series + target_date, e.g. `KXHIGHMIA` 2026-12-02),
is the bracket ladder ever priced so that a set of taker orders locks in a fee-adjusted,
settlement-independent profit — how often, at what size, for how long?

## Universe and data
- Series `KXHIGH*` and `KXLOWT*`; `orderbook_snapshots` from its first row (2026-06-10) to
  2026-11-30 23:59 UTC (full days only).
- A **snapshot run** = one `snapshot_at` value (the snapshotter stamps every ticker of a run
  with the same timestamp; verified). An **event-snapshot** = (series, target_date, snapshot_at).
- Only rows with `snapshot_at < contracts.last_trading_time` (books after close are not tradeable).
- Ladder exhaustiveness checked from `contracts`: every event since 2026-06 is 6 legs
  (1 `less_than`, 4 `between`, 1 `greater_than`) tiling the integers with no gap/overlap, so
  exactly one leg settles YES (pre-check result: 3,102/3,102 events clean).

## Executable prices
Kalshi books store resting bids on each side. Buying YES at p lifts NO bids at 100−p; buying
NO at p lifts YES bids at 100−p. Size n is filled by **walking the book** level by level.
A leg is executable at size n only if the visible book holds ≥ n on the opposite side.

## Arb definitions (size n contracts per leg)
- **A — buy the full YES set.** Requires all 6 legs present and executable at n.
  Profit_A(n) = 100·n − Σᵢ (cost_i(n) + fee_i(n)). Pays exactly 100·n.
- **B — buy NO on a subset S of legs** (economically = selling the YES set). Payout ≥ (|S|−1)·100·n
  in every outcome. Profit_B(n) = Σ_{i∈S} (100·n − cost_i(n) − fee_i(n)) − 100·n, with S chosen
  as all legs whose term is > 0 (optimal). Missing/illiquid legs are simply excluded from S, so
  B does not need a complete snapshot. Worst-case payout used (conservative).
- Maker/resting variants are **not** arbitrage (no fill guarantee) and are out of scope.

## Fees
Taker, per leg (each leg is a separate order): fee_i(n) = ceil(0.07 · Σ_levels q·P·(1−P)) dollars
rounded up to the cent, i.e. `ceil(7·Σ q·p·(100−p) / 10000)` cents with p in cents. No settlement fee.

## Sizes
Grid n ∈ {1, 5, 10, 25, 50, 100, 250}. Size of an opportunity = largest grid n with profit > 0.

## Opportunity and persistence
- **Qualifying opportunity**: an event-snapshot with Profit_A(n) ≥ 100¢ or Profit_B(n) ≥ 100¢
  for some n ≥ 5.
- **Persistent**: qualifying in ≥ 2 consecutive snapshot runs of the same event (adjacent runs,
  gap ≤ 10 min), same arb type.
- **Event-day hit**: an event (series, target_date) with ≥ 1 persistent qualifying opportunity.

## Decision rule
- **PASS**: persistent-hit event-days ≥ 10% of analysable event-days.
- **FAIL**: < 10%.
- **INCONCLUSIVE**: < 500 analysable event-days (event with ≥ 20 pre-close snapshot runs),
  or the result flips between PASS and FAIL when fees are replaced by `ceil` per contract
  (the conservative catalog `fee_cents` reading) vs per order.

## Reported regardless
Counts at every threshold (any profit > 0 at n = 1, gross pre-fee overround), size distribution,
persistence run lengths, per-series breakdown, time-of-day / days-to-target of any hits.

## Known limits (not tested)
Leg risk: 6 non-atomic orders; the snapshot is an upper bound on what is achievable. 5-min
snapshots cannot see sub-5-min opportunities (they would be HFT-gated anyway).
