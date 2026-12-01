# LIP gate: results (2026-12-01)

The pre-registration is `2026-12-01-lip-gate-prereg.md`. Code is in `scripts/lip/`; data is in `data_lip/`. This was research only and no order endpoint was touched.

## Verdict: **FAIL (lifetime), economics pass (marginal)**

| Leg | Rule | Result | |
|---|---|---|---|
| 1. Share of stratum-S markets with net > 0 | ≥ 60% | 15/15 = 100% | pass |
| 2. Stratum-S aggregate net | ≥ +$0.50/day per $100 | **+$0.524** | pass, by 2.4¢ |
| 3. Runway | ≥ 90 days | **30 days**: the LIP ends 2027-01-01, and no program is scheduled past 2026-12-31 04:59Z | **FAIL** |
| INCONCLUSIVE trigger | verdict flips under the sensitivity check | +$0.524 → +$0.524 | no flip |

## Program end dates (the headline)
- **The help page says "Program end: January 1, 2027"** and adds that Kalshi can end or modify the program at any time.
- **Zero of the 7,551 active and 3,381 upcoming liquidity programs end after 2026-12-31T04:59Z.**
- New program dollars peaked in Oct 2026 at $8.68M by start month and fell to $4.62M in November. Only $0.35M is scheduled for December.
- Whatever this test finds, there is at most one month left to collect.

## Net $/day per $100 of capital (Q = 100/side at the reference price, 1-min re-quote, 24h markout)

| Stratum | n | Reward | Fill cost (markout + fees) | **Net** | Median market | With $1 minimum payout | Without the top market |
|---|---|---|---|---|---|---|---|
| S: slow/weather (gating) | 15 | 0.524 | 0.000 | **+0.524** | +0.37 | +0.507 | +0.363 |
| N: news/event | 13 (2 empty books) | 0.397 | 0.027 | **+0.371** | +0.11 | +0.357 | +0.248 |

- **Sensitivity** (quotes one tick more aggressive, at-level fills counted in full): S +0.524, N +0.154.
- **At the 1h horizon:** S +0.524, N +0.361.
- **Absolute scale:** all 15 S markets together are about $1,473 of capital earning about $7.7/day. The ceiling over the remaining 30 days is roughly $230, before any of the caveats below. The Christmas and NYE markets also close within the month.

## What the numbers say
- **Reward is small because the books are already crowded with LIP farmers.** Every S book has 2,500 to 23,000 contracts resting at the reference price, which is almost always the best bid (k = 0). That leaves 100 contracts with a 0.8% to 3.7% share.
  - The exception is KXSNOWDAYS-STL: its pool is $28.6/day and its depth is about 700 to 1,400, giving a 9.6% share and $2.74/day.
- **That one market carries leg 2.** Drop it and S falls to +$0.36. Apply the documented $1.00 minimum payout per program period and S falls to +$0.507, because two markets earn less than $1 per period. The pass is real but holds by a hair.
- **The fill cost in S is unmeasured, not measured small.** The 15 weather markets printed **0 to 4 trades** in their whole 4-day windows (most opened 11-26).
  - "No adverse selection" here means nobody traded, not that our quotes survived informed flow.
  - The cost this does not see is a forecast jump (a snow or rain event) that sweeps the 1¢ wall. We would sit at the back of the queue and be filled in full.
  - The 2026-12-01 lows market-making gate (−5.7¢/contract, 95% of fills stale-quote adverse selection) is the precedent for what happens when flow does arrive.
- **In stratum N, flow exists and the cost shows up.**
  - KXCPIYOY: 116 fills/day, −0.21 $/day markout, 0.12 $/day maker fees. Net is only +0.11.
  - With full at-level fills N falls to +0.15.
  - KXRT is the one high-volume market where markouts happened to be favourable.

## Main failure mode
The program runs out of runway. LIP rewards end 2027-01-01, so there is no time to run a live check (about 30 days) and then deploy.

The economics are only a thin pass on top of that:
- Crowding holds our share to about 1 to 4%.
- One market carries the aggregate.
- The adverse-selection cost in weather is untested, because those markets barely trade.

## Method notes and limits
- **Reward model.** We took 12 book snapshots over about 1h (2026-12-01 15:51–16:47Z) and assumed the competing depth stays where it was. Reward/day = pool × mean (yes_share + no_share)/2.
  - The /2 is needed because the scores of all users sum to 2 per snapshot.
  - Both sides reached Target in 100% of snapshots in every usable market.
- **Fill model.** Fills come from public prints in the window max(open, 11-23) to 11-30, with our quote at the previous minute's best bid minus the median snapshot k. Prints at our level are pro-rated by Q/(Q + D_ref); prints strictly through our level fill us in full. Markouts are against the forward-filled 1-min candle mid.
- **Ticks in the discount** use the `price_ranges` step at each level's price. This is exact within a single range, which covers every market in the sample.
- **Not modelled:** time-priority queue position for rewards (the program scores pro rata, so this does not matter), capital tied up in filled inventory, and a possible early end before 2027-01-01.
- **Post-hoc addition (not pre-registered):** the $1.00 minimum payout per program period. It is reported, but not used in the verdict.
