# LIP gate: pre-registration (2026-12-01)

Written before any markout or fill number was computed. At this point only program metadata had been examined: the listing, end dates, series counts and market titles.

**Question.** If we rest two-sided depth in Kalshi Liquidity Incentive Program (LIP) markets, do the rewards exceed what we lose to fills (adverse selection plus maker fees)?

This is research only. No order endpoint is touched.

## Facts fixed before the test
- **Program sunset.** The help page says "Program end: January 1, 2027" and "Kalshi can end or modify the program at any time." The `GET /incentive_programs` pull at 2026-12-01 returned 444,618 programs, of which 422,256 are liquidity programs.
  - 7,551 are active and 3,381 are upcoming.
  - The latest `end_date` among active and upcoming programs is 2026-12-31T04:59Z. No program ends after 2027-01-01.
- **Program terms.**
  - Every active program has Target 1,000 and discount factor 0.5 (`discount_factor_bps` 5000).
  - Periods are 1 to 7 days long; 72% run 7 days.
  - `period_reward` is in centi-cents ($1 = 10,000).
  - The median daily pool is $14.3/market. The total across all active programs is about $124k/day.
- **Weather coverage.** Daily temperature markets (KXHIGH*/KXLOW* city dailies) have no active program. The active weather programs are KXPRECIPDAYSWEEKDAYS (33 markets) and KXSNOWDAYS (1). These are slow, long-dated count markets that close 2027-04 to 2027-06.

## Market sample (30 markets, seed 20261201)
- **Universe.** Liquidity programs active at 2026-12-01 12:00Z. The market must have `status=active` and `open_time ≤ 2026-11-27 00:00Z`, which guarantees at least 3 days of history before the fill window ends.
- **Stratum S (slow/weather), the gating stratum.** 15 markets drawn at random from active weather-series programs (regex `^KX(RAIN|SNOW|PRECIP|LOW|HIGH|TEMP|HURR|TORNADO)`, KXMODELHIGH excluded because it is an AI leaderboard). This means KXPRECIPDAYSWEEKDAYS plus KXSNOWDAYS. KXSNOWDAYS is always included if eligible.
- **Stratum N (news/event-driven), reported but not gating.** 15 markets drawn at random from all other active programs, at most one per series. KXYTVIEWS* is counted as news.

## Our quote policy
- We hold Q = 100 contracts per side: a YES bid and a NO bid.
- Each bid sits at the current **reference price** for its side, so it earns the 1.0× multiplier.
- We re-quote every **1 minute**, which is the fastest we can do without low-latency infrastructure. Each re-quote moves the bid back to the reference price and tops it back up to Q.
- Capital = Q×(yes_bid + no_bid) in dollars, which is about $100. Results are scaled to $ per $100 of capital.

## Reward model (from current books)
- **Snapshots.** 12 order-book snapshots per market, 5 minutes apart, taken over about 1 hour on 2026-12-01.
- **Scoring per snapshot and side:**
  1. Insert our Q at that side's reference price, then recompute the reference price. It is the first level, walking down from the best bid, where cumulative size reaches Target/5 = 200.
  2. Weight each level by 1.0 at or better than the reference price, and by DF^ticks below it. Ticks come from the market's `price_ranges` step.
  3. Our share on that side = our weighted size ÷ total weighted size.
  4. If the total resting size on either side (including ours) is under Target, the snapshot is excluded and earns 0.
- **Reward/day** = daily pool × mean over snapshots of (yes_share + no_share)/2. The division by 2 is needed because the scores of all users sum to 2 per snapshot.
- This assumes the competing depth stays where it was during the snapshot hour.

## Fill model (historical, from public prints)
- **Window.** Market-specific: from max(open_time, 2026-11-23 00:00Z) to 2026-11-30 00:00Z. The 24h markouts therefore end before now.
- **Where our quote sits.** Our YES bid in minute t is the previous minute's best YES bid (from 1-minute candles) minus k_yes. k_yes is the median distance from best bid to reference price in that market's snapshots. The NO side is handled the same way, using the best NO bid = 1 − yes_ask.
- **Which prints fill us.** A print with taker_side=no at yes price p sells YES into bids.
  - If p < our bid, the print went strictly through our level and fills us, up to the Q we have left that minute.
  - If p equals our bid, we fill print size × Q/(Q + D_ref), where D_ref is the median resting size at the reference level in the snapshots.
  - The NO side is symmetric, using taker_side=yes prints with p_yes ≥ 1 − our NO bid.
- Q is replenished every minute.

## Markouts and fees
- **Markouts.** For each fill we measure the markout at 1h and 24h against the later mid, taken from 1-minute candles with the last value carried forward. For a YES buy at b it is mid − b; for a NO buy at n it is (1−mid) − n.
  - We also measure markout to settlement where the market has settled. No stratum-S market settles inside the window, so this is n/a for weather.
  - **The primary horizon is 24h.**
- **Maker fees.** Taken from the series `fee_type`. For `quadratic_with_maker_fees` it is ceil(1.75%·p·(1−p)) per order-fill, using `catalog.fee_cents(maker=True)`. For `quadratic` it is 0.
- **Per-day cost** = fills/day × max(0, −mean 24h markout) + fees/day. Favourable markouts get no credit. This is conservative and follows the "|markout|" wording.
- **Net/day** = reward/day − cost/day, scaled to $ per $100 of capital.

## PASS rule (numeric)
**PASS** requires all three of the following:
1. Net/day > 0 in **≥ 60%** of the stratum-S markets that have usable data.
2. Stratum-S aggregate net ≥ **+$0.50/day per $100 of capital**. The aggregate is the sum of net over the sum of capital ×100.
3. **Lifetime:** at least **90 days** of announced or scheduled program runway remain from 2026-12-01. That is what a live check (about 30 days) plus a meaningful run of deployment needs.

**FAIL** if 1 or 2 fails, or if 3 fails. If 1 and 2 pass but 3 fails, the verdict is reported as "FAIL (lifetime), economics pass" so the test can be reopened if Kalshi extends the program.

**INCONCLUSIVE** if fewer than 10 stratum-S markets have usable snapshot data, or if the verdict flips under the k/D_ref sensitivity check: quotes one tick more aggressive, and at-level fills counted in full.
