-- Ladder-arb scan for one time window. Read-only (temp objects only). Usage:
--   psql -d weather -v a=2026-06-10 -v b=2026-06-11 -v out=/path/prefix -f ladder_arb_scan.sql
-- Writes <out>_cand.csv (fee-adjusted depth-walk for every event-snapshot whose top-of-book is
-- gross-arbitrageable — a necessary condition, since deeper levels and fees only cost more) and
-- <out>_events.csv (per-event snapshot counts + gross overround stats).
-- Prereg: docs/research/md/2026-12-01-ladder-arb-prereg.md
\set ON_ERROR_STOP on
SET work_mem = '64MB';

CREATE TEMP TABLE ob AS
SELECT o.snapshot_at, o.ticker, o.side, o.price_cents p, o.qty q, c.series, c.target_date
FROM orderbook_snapshots o JOIN contracts c USING (ticker)
WHERE o.snapshot_at >= :'a' AND o.snapshot_at < :'b'
  AND (c.series LIKE 'KXHIGH%' OR c.series LIKE 'KXLOWT%')
  AND o.snapshot_at < c.last_trading_time AND o.qty > 0;

-- top of book -> per event-snapshot gross sums
CREATE TEMP TABLE evg AS
SELECT snapshot_at, series, target_date,
       COUNT(DISTINCT ticker) n_tickers,
       COUNT(*) FILTER (WHERE side = 'no') a_legs,                  -- legs with a YES ask
       SUM(100 - best) FILTER (WHERE side = 'no') sum_ask,           -- cost of 1 YES set
       COALESCE(SUM(best) FILTER (WHERE side = 'yes'), 0) sum_bid    -- proceeds of 1 YES set sold
FROM (SELECT snapshot_at, series, target_date, ticker, side, MAX(p) best
      FROM ob GROUP BY 1,2,3,4,5) t
GROUP BY 1,2,3;

CREATE TEMP TABLE lv AS
SELECT ob.snapshot_at, ob.series, ob.target_date, ob.ticker,
       CASE WHEN side = 'no' THEN 'Y' ELSE 'N' END leg,   -- buying YES lifts NO bids, and v.v.
       100 - p AS cost, q,
       COALESCE(SUM(q) OVER (PARTITION BY ob.snapshot_at, ticker, side ORDER BY p DESC
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) cum_before
FROM ob JOIN evg e USING (snapshot_at, series, target_date)
WHERE (e.a_legs = 6 AND e.sum_ask < 100) OR e.sum_bid > 100;

CREATE TEMP VIEW legn AS
SELECT snapshot_at, series, target_date, ticker, leg, n,
       SUM(f) filled, SUM(f * cost) cost_c,
       CEIL(SUM(f * cost * (100 - cost)) * 7 / 10000.0) fee_order,          -- per-order rounding
       SUM(f * GREATEST(1, CEIL(cost * (100 - cost) * 7 / 10000.0))) fee_pc  -- per-contract rounding
FROM (SELECT l.*, g.n, LEAST(q, g.n - cum_before) f
      FROM lv l CROSS JOIN (VALUES (1),(5),(10),(25),(50),(100),(250)) g(n)
      WHERE cum_before < g.n) x
GROUP BY 1,2,3,4,5,6;

\set candf :out '_cand.csv'
\set evf :out '_events.csv'
COPY (
SELECT snapshot_at, series, target_date, n,
  COUNT(*) FILTER (WHERE leg='Y' AND filled=n) a_legs,
  SUM(cost_c) FILTER (WHERE leg='Y' AND filled=n) a_cost,
  100*n - SUM(cost_c + fee_order) FILTER (WHERE leg='Y' AND filled=n) a_profit,
  100*n - SUM(cost_c + fee_pc)    FILTER (WHERE leg='Y' AND filled=n) a_profit_pc,
  SUM(100*n - cost_c) FILTER (WHERE leg='N' AND filled=n) b_gross_bids,
  SUM(GREATEST(0, 100*n - cost_c - fee_order)) FILTER (WHERE leg='N' AND filled=n) - 100*n b_profit,
  SUM(GREATEST(0, 100*n - cost_c - fee_pc))    FILTER (WHERE leg='N' AND filled=n) - 100*n b_profit_pc,
  COUNT(*) FILTER (WHERE leg='N' AND filled=n AND 100*n - cost_c - fee_order > 0) b_legs
FROM legn GROUP BY 1,2,3,4 ORDER BY 2,3,1,4
) TO STDOUT CSV HEADER \g :candf

COPY (
SELECT series, target_date, COUNT(*) runs,
  COUNT(*) FILTER (WHERE n_tickers = 6) runs_6tickers,
  COUNT(*) FILTER (WHERE a_legs = 6) runs_full_a,
  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY sum_ask) FILTER (WHERE a_legs = 6) med_sum_ask,
  MIN(sum_ask) FILTER (WHERE a_legs = 6) min_sum_ask,
  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY sum_bid) med_sum_bid,
  MAX(sum_bid) max_sum_bid,
  COUNT(*) FILTER (WHERE a_legs = 6 AND sum_ask < 100) gross_a_runs,
  COUNT(*) FILTER (WHERE sum_bid > 100) gross_b_runs
FROM evg GROUP BY 1,2 ORDER BY 1,2
) TO STDOUT CSV HEADER \g :evf
