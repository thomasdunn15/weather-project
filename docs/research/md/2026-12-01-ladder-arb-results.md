# Results: Kalshi daily-temperature ladder arbitrage (2026-12-01)

Pre-registration: [2026-12-01-ladder-arb-prereg.md](2026-12-01-ladder-arb-prereg.md), written before the scan.
Code: `scripts/analysis/ladder_arb_scan.sql` (per-day SQL, depth walk plus fees) and
`scripts/analysis/ladder_arb_summarize.py`. This was research only. No orders were placed.

## Verdict: **FAIL**

**0 of 2,856** analysable event-days (0.00%) had a persistent qualifying opportunity, defined as ≥ $1
fee-adjusted at ≥ 5 contracts in ≥ 2 consecutive snapshots. The PASS bar was 10%. The result is FAIL
under both fee-rounding readings (per order and per contract), so the INCONCLUSIVE clause does not
apply. 2,856 event-days is well above the 500 floor.

## Data
- `orderbook_snapshots`: 2026-06-10 to 2026-11-18, every 5 min, with **1,016,039 pre-close
  event-snapshots** across 23 series. 1,016,031 had all 6 tickers present, and 949,568 had YES asks
  on all 6 legs (so arb A was testable).
- Coverage gaps: 2026-07-31 and 08-14/15 are partial. From 11-02 to 11-18 only 14:31–24:00 UTC was
  captured, with one target date per series. 11-19 to 11-30 is missing (host migration). KXLOWT*
  starts around 08-24.
- All 3,102 events since June are clean 6-leg ladders tiling the integers, so exactly one leg pays.

## Counts (taker fee, rounded per order)
| threshold | arb A (buy YES set) | arb B (buy NO subset = sell YES set) |
|---|---|---|
| gross top-of-book arb, pre-fee | 18,727 snaps (2.0%) | 132,611 snaps (13.1%) |
| fee-adjusted profit > 0, any n | 27 snaps | 137 snaps |
| ≥ $1 at n ≥ 5 (qualifying) | 0 | 3 snaps (3 event-days) |
| qualifying in ≥ 2 consecutive runs | 0 | **0** |

- 79 event-days ever showed any fee-adjusted profit > 0, of any size, in any snapshot.
- Size of the 164 profitable event-snapshots (largest profitable grid n): n=1: 13, 5: 55, 10: 46,
  25: 29, 50: 17, 100: 4. The median best profit was **3¢**, the mean 13¢, and the max **$3.35**
  (KXHIGHDEN 2026-08-03 22:01 UTC, B on 3 legs at n=25, for one snapshot only).
- The 3 qualifying snapshots were DEN 08-03 22:01 ($3.35 @25), TDAL 06-11 01:56 ($1.10 @50) and
  TLV 06-11 04:06 ($1.29 @100). Each was isolated, with no qualifying neighbour 5 minutes earlier or
  later. With per-contract fee rounding, only DEN survives.
- **Timing:** 132/164 profitable snapshots are on the target day itself. They cluster at 01–05 UTC
  (evening, local time) and in the first days of collection (06-10/11). These are thin, stale books
  once the day's high is effectively known, not a recurring mispricing.

## Why it is absent
The ladder carries a structural overround of about **+7¢ on the ask side and about −2¢ on the bid
side**. Taker fees on 6 separate legs cost more than any gap that does appear:

- Median sum of YES asks is **106–108¢** for highs and **113–121¢** for lows. Buying the full set
  costs 6–20¢ more than its $1 payout.
- Median sum of YES bids is **96–99¢** for highs and **84–90¢** for lows. Selling the full set raises
  less than $1.
- When the gross sum of bids does exceed 100 (13% of snapshots, almost all in highs), the excess is
  1¢ in 39% of those snapshots, ≤ 3¢ in 88%, and ≥ 6¢ in 0.4%. The fee drag, plus the cost of
  dropping legs that don't pay for their fee, has a **median of 7¢**. The fee is per order with a
  1¢-per-leg floor, so a 6-leg sweep costs ≥ 6¢ before p·(1−p) is applied.
- The gross ask-side gaps (2% of snapshots) are 1–3¢ in 87% of cases, against a median fee drag of
  8¢.
- This is the opposite of Saguillo et al.'s Polymarket finding. Polymarket charges no per-leg taker
  fee, while Kalshi's 7%·p(1−p) charged per leg, rounded up, costs more than the rebalancing gaps.
  Unlike tennis, the sum is not structurally below 1 here: the ladder is exhaustive, so both
  directions were valid tests.

## Leg risk (not modelled; it would only make things worse)
The 6 orders are not atomic, so the snapshot book is an upper bound on what can be filled. The best
single opportunity ($3.35) would have needed 3 simultaneous fills at 25 contracts each, in a book
that is gone 5 minutes later.

## Not re-testing
The verdict holds across both fee readings and every size from 1 to 250. A faster bot would not
change it either: the 79 event-days with any profit, of any size, are only 2.8% of event-days.
A lower fee schedule was not tested, but the gross excess is ≤ 3¢ in 88% of cases, so even a fee-free
sweep would mostly earn pennies.
Only a fee-free venue or maker execution (which is not arbitrage) could change this. Maker
spread-capture is a separate question, covered by `project_weather_market_making_gate_2026-09-20`.
