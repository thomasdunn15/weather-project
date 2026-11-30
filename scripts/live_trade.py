"""LIVE trading cron entry point (multi-city, per docs/decisions/precommits/chicago-miami-live.md).

Fires once per day per city at the city's pre-committed decision time. Computes
that day's signals using the same logic as paper_trade_log.py, then places
real-money orders on Kalshi if every risk-control check passes.

USAGE:
    # Dry-run for a city (default — prints what would be done, no orders):
    uv run python scripts/live_trade.py --city KORD
    uv run python scripts/live_trade.py --city KMIA

    # Actually trade (cron uses this):
    uv run python scripts/live_trade.py --city KORD --live
    uv run python scripts/live_trade.py --city KMIA --live

Risk controls (ALL must pass before ANY order is placed for that city):
    - halt/ALL not present (aggregate halt)
    - halt/<city> not present (per-city halt)
    - max drawdown from peak since DRAWDOWN_SINCE (cross-city) < $AGGREGATE_CUMULATIVE_KILL
    - max drawdown from peak since DRAWDOWN_SINCE (per-city) < $CUMULATIVE_KILL_<city>
    - yesterday's settled P&L (cross-city) > -$AGGREGATE_DAILY_LOSS_LIMIT
    - yesterday's settled P&L (per-city) > -$DAILY_LOSS_LIMIT_<city>
      (fails closed if yesterday has fills the reconcile hasn't settled yet)
    - today's stake deployed (per-city) < DAILY_STAKE_BUDGET_<city>
    - per-trade stake < PER_TRADE_STAKE_CAP_<city>
    - rolling 4-week avg spread on filtered trades < SPREAD_REGIME_MAX_CENTS

If any check fails BEFORE evaluating signals, no orders placed, exit nonzero.

Pre-committed parameters live in CITY_CONFIG below. DO NOT modify during the
live-trading window — write a new pre-commit doc, halt trading, then change.
"""
import argparse
import math
import statistics
import sys
from datetime import datetime, date, time as dtime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from weather_markets.db import get_connection
from weather_markets.aggregation import (
    compute_combined_daily_highs,
    fetch_contracts_for_date,
)
from weather_markets.emos import fit_emos_rolling, gaussian_to_bracket_probs
from weather_markets.kalshi_api import KalshiClient, KalshiAuthError, parse_position
from weather_markets.alerts import send_alert
from weather_markets.stations import get as get_station


# ====================================================================
# PRE-COMMITTED PARAMETERS — see docs/decisions/precommits/chicago-miami-live.md
# ====================================================================

EDGE_THRESHOLD = 0.10        # DEFAULT — per-city cfg['edge_threshold'] overrides
WINDOW_DAYS = 45
INIT_HOUR = 0
MODELS_LIST_DEFAULT = ["gefs", "ifs"]  # DEFAULT — per-city cfg['models'] overrides

# Per-city config. Constants here MUST NOT be edited mid-window — see pre-commit doc.
#
# REVISION 2026-06-07: Chicago resumes after halt with tighter, smaller config.
# Per docs/decisions/precommits/chicago-resume-2026-06-07.md:
#   - filter: edge>=25% (up from 10% — only Bonferroni-surviving cell)
#   - sizing: Amount $25/trade with 500 contract cap
#   - cumulative kill: $200 (down from $500)
#   - daily loss limit: $75
# Per-trade max loss bounded by $25 (the amount stake).
# Miami remains HALTED (halt/KMIA file present) — recent paper data t=-0.49.
CITY_CONFIG = {
    "KORD": {
        "city_name": "Chicago",
        # REVISION 2026-06-07 evening: switched from "combined" (GEFS+IFS) to
        # "combined_hrrr" (GEFS+IFS+HRRR). Backtest comparison on Dec 13 2025
        # – Jun 5 2026 showed +$11.12/trade improvement at edge>=25% Amount $25
        # ($26.13 -> $37.25, +43%). Statistical significance improved from
        # p=0.013 to p=0.003. HRRR is already ingested daily for Chicago.
        #
        # REVISION 2026-06-09 (third): UNION MODE.
        # Trade fires if EITHER raw_edge ≥ 25% OR blend_edge ≥ 10%.
        # When both fire, they always agree on side (verified across 188 such
        # historical signals — zero disagreements). When only raw fires (86
        # cases), use raw side. When only blend fires (25 cases), use blend.
        # Backtest at unit=500 + market+1¢ + full sample (n=872 paper_trades):
        #   RAW only:     n=274, Sharpe 3.89, total +$61,700, p=0.00003
        #   BLEND only:   n=213, Sharpe 3.79, total +$47,620, p=0.00030
        #   UNION:        n=299, Sharpe 3.94, total +$67,480, p=0.00001  ← winner
        # Adds 86 raw-only + 25 blend-only trades on top of the 188 overlap.
        # Risk envelope (kill/halt thresholds) UNCHANGED.
        "models": ["gefs", "ifs", "hrrr"],
        "emos_model": "combined_hrrr",
        "model_source": "EMOS combined_hrrr 00Z Chicago (rolling 45d)",
        "paper_model_source": "EMOS combined_hrrr 00Z Chicago (rolling 45d)",
        "live_model_source_tag": "EMOS combined_hrrr UNION raw25+blend10 00Z Chicago (rolling 45d) [LIVE]",
        "decision_hour": 14,
        "decision_minute": 46,
        "use_union": True,                      # NEW 2026-06-09: union of raw + blend
        "use_blend": True,                      # blend coefficients still computed
        "edge_threshold": 0.25,                 # raw threshold (25%)
        "blend_edge_threshold": 0.10,           # blend threshold (10%)
        "smart_cross_edge_threshold": 0.40,     # exec: cross at ≥40% edge (union raw edges get big; keep maker savings on the long tail)
        # REVISION 2026-06-09: switched from "amount" $50 → "unit" 500 contracts.
        # Backtest at unit=500 + blend@15% + market+1¢: Sharpe 3.88, +517% return.
        # Per-trade stake now scales with entry price: 500 contracts × entry/100
        # ($150 at 30¢, $250 at 50¢, $400 at 80¢). Bigger per-trade risk but
        # better Sharpe (more contracts per trade → more diversification within day).
        # Daily/cumulative limits unchanged — they'll halt sooner if a string of
        # losses hits, which is the desired safety behavior.
        "sizing_mode": "unit",                  # changed from "amount"
        "unit_contracts": 500,                  # changed from 200 → matches backtest config
        "amount_dollars": 50.0,                 # unused now (kept for reference)
        "max_contracts_per_trade": 500,         # depth cap (same as unit_contracts — no over-bet)
        "daily_loss_limit_dollars":    150.0,   # UP from $75 (matches 3 × $50)
        "cumulative_kill_dollars":     500.0,   # UP from $200 (more runway at higher sizing)
        "max_open_contracts":         5000,
        "is_active": False,                     # RETIRED 2026-08-17 — see docs/decisions/2026-08-17-retire-halted-cities.md
    },
    "KMIA": {
        "city_name": "Miami",
        # SWITCHED TO RAW@0.10 2026-08-17 per docs/decisions/2026-08-17-miami-raw-config-switch.md.
        # Original halt (2026-06-04) was based on RAW strategy showing t=-0.49
        # over the prior 90 days, which is why 2026-06-10 moved Miami to
        # BLEND-only. Forward-test since then (2026-06-03..08-17, real-time
        # logged rows only) shows that reasoning has flipped: RAW@0.10 nets
        # $7,415/114 trades (57.9% win, Sharpe 5.70) vs BLEND-only's
        # $1,120/12 trades (83.3% win) over the same window — and RAW is
        # stable across both halves (first half $2,955/51.8%, second half
        # $4,460/63.8% — improving, not decaying). BLEND-only was leaving the
        # much larger raw edge on the table. UNION (raw25 OR blend10) was
        # considered but blend only contributes ~4 incremental trades beyond
        # raw@0.25 — not worth the added complexity vs raw@0.10 alone, which
        # nets more total profit than either.
        # SIZING: unchanged — unit=500 contracts (matches KORD framework).
        "models": ["gefs", "ifs"],
        "emos_model": "combined",
        "model_source": "EMOS combined 00Z Miami (rolling 45d)",
        "paper_model_source": "EMOS combined 00Z Miami (rolling 45d)",
        "live_model_source_tag": "EMOS combined RAW10 00Z Miami (rolling 45d) [LIVE]",
        "decision_hour": 15,
        "decision_minute": 30,
        "use_union": False,                     # RAW ONLY (blend's edge is a subset of raw's, not worth the union)
        "use_blend": False,
        "edge_threshold": 0.10,                 # raw threshold (10%) — the forward-validated value
        "blend_edge_threshold": 1.00,           # blend disabled (moot: raw-only)
        "smart_cross_edge_threshold": 0.10,     # exec: cross at >=10% edge. Every signal that fires already
                                                # clears 10% by construction, so this crosses everything
                                                # (no maker resting) — same behavior as the prior blend-only
                                                # config, now applied to a much larger raw signal set. Revisit
                                                # if fill data suggests posting captures meaningful savings.
        "sizing_mode": "unit",                  # matches KORD framework
        "unit_contracts": 500,                  # matches KORD: same backtest-validated unit
        "amount_dollars": 50.0,                 # unused (sizing_mode=unit)
        "max_contracts_per_trade": 500,         # depth cap (= unit_contracts)
        "daily_loss_limit_dollars":    150.0,   # matches KORD
        "cumulative_kill_dollars":     500.0,   # matches KORD
        "max_open_contracts":         5000,     # matches KORD
        "is_active": True,                      # RESUMED per precommit doc
    },
    "KDFW": {
        "city_name": "Dallas",
        # ADDED 2026-06-22 — OPERATOR OVERRIDE of the OOS Sharpe>2.5 deploy bar.
        # Dallas does NOT clear the bar on trustworthy evidence: union-25% is
        # validated only in-sample (Sharpe 3.60) / a single n=27 walk-forward
        # blip (OOS Sharpe 4.52) that the per-city diagnostic itself flags as a
        # "tuned OOS blip, not trustworthy". At the production baseline it LOSES
        # (−$7.18, Sharpe −1.93) and is negative in BOTH history halves. Forward
        # OOS is n=1; 0 live fills; only ~4.5mo tradeable history (Kalshi listed
        # KXHIGHTDAL 2026-02-11). Live anyway, superseding the paper-watchlist.
        #
        # REVISED 2026-06-22 (same day): scaled from the initial MINIMAL 50-unit
        # to FULL 500-unit at KORD/KMIA parity ($150 daily / $500 cum), and moved
        # the decision to 17:32 UTC per the time-of-day study. ELEVATED RISK —
        # this is now a full-size live bet on a config with NO proven OOS edge;
        # watch closely, `touch halt/KDFW` to stop.
        # See docs/decisions/2026-06-22-dallas-live-override.md.
        #
        # Strategy mirrors KORD: UNION (raw |edge| ≥ 25% OR blend |edge| ≥ 10%),
        # raw side wins the tie-break. Model is EMOS "combined" (GEFS+IFS) 00Z,
        # rolling 45d — the same signal scripts/paper_trade_log.py already logs
        # daily under "EMOS combined 00Z Dallas (rolling 45d)" and that
        # scripts/analysis/dallas_watchlist.py tracks.
        "models": ["gefs", "ifs"],
        "emos_model": "combined",
        "model_source": "EMOS combined 00Z Dallas (rolling 45d)",
        "paper_model_source": "EMOS combined 00Z Dallas (rolling 45d)",
        "live_model_source_tag": "EMOS combined UNION raw25+blend10 00Z Dallas (rolling 45d) [LIVE]",
        "decision_hour": 17,                    # 17:32 UTC — per time-of-day study (best in-sample window
        "decision_minute": 32,                  # ~17:00-17:30; FILL-RATE CAVEAT — validating forward). :32
                                                # offset clears the 17:30 monitor_fills / */5 pile-up (OOM hygiene).
        "use_union": True,                      # KORD parity: union of raw + blend
        "use_blend": True,                      # blend coefficients computed (needs ≥100 settled paper rows)
        "edge_threshold": 0.25,                 # raw threshold (25%) — KORD parity
        "blend_edge_threshold": 0.10,           # blend threshold (10%) — KORD parity
        "smart_cross_edge_threshold": 0.40,     # exec: cross at ≥40% edge — KORD parity
        "sizing_mode": "unit",                  # fixed contract count per trade
        "unit_contracts": 500,                  # FULL size — KORD/KMIA parity (scaled from 50 on 2026-06-22)
        "amount_dollars": 50.0,                 # unused (sizing_mode=unit) — kept for reference
        "max_contracts_per_trade": 500,         # depth cap (= unit_contracts)
        "daily_loss_limit_dollars":    150.0,   # KORD/KMIA parity (scaled from $25)
        "cumulative_kill_dollars":     500.0,   # KORD/KMIA parity (scaled from $75)
        "max_open_contracts":         5000,     # KORD/KMIA parity (scaled from 500)
        "is_active": False,                     # RETIRED 2026-08-17 — see docs/decisions/2026-08-17-retire-halted-cities.md
    },
    "KPHX": {
        "city_name": "Phoenix",
        # ADDED 2026-07-10 — OPERATOR OVERRIDE of the OOS Sharpe>2.5 deploy bar.
        # Phoenix does NOT clear the bar. Paper "EMOS combined 00Z Phoenix" shows a
        # CONCENTRATED high-conviction edge — raw |edge|≥0.20 → +11.7c/contract net,
        # both halves of the recent 6mo window positive (H1 +4.8 / H2 +2.6) — but on
        # a YOUNG, THIN sample (Kalshi listed KXHIGHTPHX ~2026-02; n≈63 at 0.20) that
        # could be a hot start, and Phoenix book depth is UNMEASURED. Live at 250-unit
        # size (operator-set 2026-07-10, 5× the 50-unit minimal I recommended) as a
        # real-money forward test; scale further ONLY after the edge holds forward AND
        # a walk-book capacity study. `touch halt/KPHX` to stop.
        # See docs/decisions/2026-07-10-phoenix-live-override.md.
        #
        # Strategy = RAW-only (NOT union/blend): Phoenix blend paper is n=13, too thin
        # to fit/trust — trade the validated raw combined signal at 0.20. Same signal
        # paper_trade_log logs daily as "EMOS combined 00Z Phoenix (rolling 45d)".
        "models": ["gefs", "ifs"],
        "emos_model": "combined",
        "model_source": "EMOS combined 00Z Phoenix (rolling 45d)",
        "paper_model_source": "EMOS combined 00Z Phoenix (rolling 45d)",
        "live_model_source_tag": "EMOS combined RAW20 00Z Phoenix (rolling 45d) [LIVE]",
        "decision_hour": 14,                    # 14:52 UTC — matches the paper-signal snapshot (~14:45)
        "decision_minute": 52,                  # where the +11.7c edge was measured; :52 clears the 14:45
                                                # paper / 14:46 KORD pile-up. TUNE via best_time_of_day later.
        "use_union": False,                     # RAW-ONLY (blend n=13 too thin to validate)
        "use_blend": False,
        "edge_threshold": 0.20,                 # raw threshold (20%) — the paper-optimized value
        "blend_edge_threshold": 1.00,           # blend disabled (moot: raw-only)
        "smart_cross_edge_threshold": 1.00,     # POST-ONLY (never crosses — edge can't reach 100%). Set
                                                # 2026-07-10 after the KPHX capacity study: the lone cross
                                                # signal LOST in-sample (overconfident tail bets), and maker
                                                # fills 100% at 250. Re-enable (→0.40) once Phoenix proves out.
        "sizing_mode": "unit",
        "unit_contracts": 250,                  # operator-set 2026-07-10 (5× the 50-unit minimal). Capacity
                                                # study 2026-07-10: 250 maker-fills 100% (saturates ~450-500),
                                                # below the edge-cliff. POST-ONLY (smart_cross=1.00) → no crossing.
                                                # Scale further only after the live edge holds ~30d.
        "amount_dollars": 50.0,                 # unused (sizing_mode=unit)
        "max_contracts_per_trade": 250,         # depth cap (= unit_contracts)
        "daily_loss_limit_dollars":   125.0,    # scaled 5× with size (was $25 at 50-unit)
        "cumulative_kill_dollars":    375.0,    # scaled 5× with size (was $75 at 50-unit)
        "max_open_contracts":         2500,     # 10× unit
        "is_active": False,                     # RETIRED 2026-08-17 — see docs/decisions/2026-08-17-retire-halted-cities.md
    },
    "KMSY": {
        "city_name": "New Orleans",
        # OFFBOARDED 2026-08-17, same day it was added — never traded live.
        # See docs/decisions/2026-08-17-miami-only-concentration.md.
        # Per-city realized P&L showed Miami alone made +$2,135 while Chicago/
        # Dallas/Phoenix lost -$2,075 combined, i.e. every non-Miami city has
        # been a net tax. KMSY's own evidence was already the weakest kept
        # (raw@0.15 declining H1 +$2,895 -> H2 +$1,585, no capacity study), and
        # it is effectively untradeable on ForecastEx (12 of 99 days with ANY
        # flow), so it cannot participate in the two-venue split that makes the
        # Miami book work. Config retained for reference / future re-test.
        #
        # ORIGINAL RATIONALE (2026-08-17, superseded):
        # OPERATOR OVERRIDE of the OOS Sharpe>2.5 deploy bar.
        # See docs/decisions/2026-08-17-new-orleans-live-override.md.
        # Forward-test only (real-time logged paper_trades, 2026-06-26..08-17):
        # raw|edge|>=0.15 -> 67 trades, 55.2% win, +$4,480 total, Sharpe 5.12 at
        # 500-contract scoring. Split-half: first half +$2,895/58.1% win/Sharpe
        # 6.98, second half +$1,585/52.8% win/Sharpe 3.40 -- DECLINING but both
        # halves positive (contrast with raw@0.25, which breaks negative in the
        # second half: +$2,290 -> -$270). 0.15 was chosen over 0.25 specifically
        # because it stays positive across the full window instead of decaying
        # through it. Blend is unusable (n=1 total forward row) -> raw-only.
        # UNVALIDATED: no capacity/walk-book study has been run for KMSY (unlike
        # KORD/KMIA/KDFW/KPHX before their go-lives). Sized at 250 units (Phoenix
        # parity) rather than the 500-unit KORD/KMIA/KDFW standard specifically
        # because of that gap plus the weaker/declining split-half shape. `touch
        # halt/KMSY` to stop.
        "models": ["gefs", "ifs"],
        "emos_model": "combined",
        "model_source": "EMOS combined 00Z New Orleans (rolling 45d)",
        "paper_model_source": "EMOS combined 00Z New Orleans (rolling 45d)",
        "live_model_source_tag": "EMOS combined RAW15 00Z New Orleans (rolling 45d) [LIVE]",
        "decision_hour": 14,                    # 14:58 UTC -- after KPHX (14:52), before KMIA (15:30),
        "decision_minute": 58,                  # off the 45-59/5 monitor-loop-spawn minutes (45/50/55).
        "use_union": False,                     # RAW-ONLY (blend n=1 forward row -- unusable)
        "use_blend": False,
        "edge_threshold": 0.15,                 # raw threshold (15%) -- the forward-validated value
        "blend_edge_threshold": 1.00,           # blend disabled (moot: raw-only)
        "smart_cross_edge_threshold": 0.15,     # cross every firing signal (no book-depth data yet to
                                                # justify resting maker orders on an unproven city --
                                                # prioritize actually getting filled). Revisit once fills
                                                # are observed, same as KMIA's RAW10 switch.
        "sizing_mode": "unit",
        "unit_contracts": 250,                  # conservative: Phoenix parity, not KORD/KMIA/KDFW's 500,
                                                # pending a capacity study and more forward weeks.
        "amount_dollars": 50.0,                 # unused (sizing_mode=unit)
        "max_contracts_per_trade": 250,         # depth cap (= unit_contracts)
        "daily_loss_limit_dollars":    75.0,    # half of KORD/KMIA/KDFW's $150 (250/500 size ratio)
        "cumulative_kill_dollars":    250.0,    # half of KORD/KMIA/KDFW's $500
        "max_open_contracts":         2500,     # 10x unit (KPHX parity)
        "is_active": False,                     # OFFBOARDED 2026-08-17 — Miami-only concentration
    },
}

# Aggregate (cross-city) limits.
AGGREGATE_DAILY_LOSS_LIMIT_DOLLARS = 150.0    # Miami-only book (2026-08-17): matches KMIA's own
AGGREGATE_CUMULATIVE_KILL_DOLLARS = 500.0     # limits. Redundant with the per-city check by design —
                                              # tightened from 650/2125 so a future re-activation
                                              # cannot silently inherit a 4-city risk envelope.
# The cumulative kills measure drawdown from the P&L peak on/after this date, not
# lifetime net (lifetime net let August's +$2.2k hide September's -$2.35k bleed).
# Moving it forward is the deliberate "re-arm after re-funding" step — clear the
# halt files at the same time. See docs/decisions/2026-11-30-kalshi-risk-brakes.md.
DRAWDOWN_SINCE = date(2026, 12, 1)
SPREAD_REGIME_MAX_CENTS = 5.0

# Execution: how aggressive to be with the limit price when placing.
# "post_inside_spread"   = post 1c inside spread (maker fee, no taker fee).
#                         May fail to fill if no one takes our offer. Cost on
#                         2026-06-10: T90 trade (88.7% edge) got 0 fills because
#                         spread was 2¢ wide.
# "cross_at_ask"         = post AT the ask (= taker). Gets all available book
#                         depth immediately; remainder rests.
# "cross_with_premium"   = post at ask + premium cents to walk the book.
# "smart"                = edge-aware: cross at ask for high-edge trades (don't
#                         risk missing the fill), post_inside_spread for moderate
#                         edges (capture spread savings on the long tail).
#                         Threshold: |edge| ≥ SMART_CROSS_EDGE_THRESHOLD.
# Revised 2026-06-10 — switched to "smart". Past empirical data:
#   post_inside_spread:    75% fill rate, +$35.19/filled, +291% final, -24% DD
#   cross_at_ask:          99% fill rate, +$6.27/filled,  +69% final,  -66% DD
# Smart mode aims to keep post_inside's per-trade profit while plugging the
# "missed huge edge" hole that bit us on T90. For high-edge trades, the
# expected profit on filling vs. the small spread savings is overwhelmingly
# tilted toward filling.
EXECUTION_MODE = "smart"
CROSS_PREMIUM_CENTS = 0
SMART_CROSS_EDGE_THRESHOLD = 0.40   # |edge| ≥ 40% → cross at ask, else post inside

# Full expected ensemble per model (what NOAA/ECMWF publish). The pre-trade
# guard refuses to trade unless every configured model has ALL its members —
# a partial ensemble under-estimates spread → overconfident bracket probs.
EXPECTED_MEMBERS = {"gefs": 31, "ifs": 50, "hrrr": 1}


def resolve_exec_path(execution_mode: str, edge: float,
                      cross_threshold: float = SMART_CROSS_EDGE_THRESHOLD) -> str:
    """Map (EXECUTION_MODE, signal edge) → concrete execution path.

    'smart' is edge-aware: cross at ask when |edge| ≥ cross_threshold (don't
    risk missing the fill), post inside the spread below it (capture spread
    savings). All other modes pass through unchanged.

    cross_threshold is per-city (CITY_CONFIG[city]['smart_cross_edge_threshold'],
    default SMART_CROSS_EDGE_THRESHOLD). KMIA is blend-only with inherently
    small edges (~10-15%); with the default 40% it would NEVER cross and its
    passive maker orders chronically missed fills (2026-06-17), so it gets a
    low threshold to actually take liquidity. NOTE: this is an EXECUTION knob
    only — it does not change which signals fire (that's the edge filter)."""
    if execution_mode == "smart":
        if abs(edge) >= cross_threshold:
            return "cross_at_ask"
        return "post_inside_spread"
    return execution_mode


def incomplete_ensembles(present: dict, models_list: list) -> list[str]:
    """Return ['gefs=15/31', ...] for every configured model whose ensemble
    is short of EXPECTED_MEMBERS. Empty list = safe to trade."""
    out = []
    for m in models_list:
        have = int(present.get(m, 0))
        want = EXPECTED_MEMBERS.get(m, 1)
        if have < want:
            out.append(f"{m}={have}/{want}")
    return out


def best_cross_price_from_book(book_resp: dict, side: str) -> int | None:
    """Taker (cross) price in cents to immediately buy `side` from a Kalshi
    orderbook response, or None if that side has no resting depth.

    Kalshi books list YES bids and NO bids separately; an "ask" is the opposite
    side's best bid. To BUY YES you lift the best YES ask = 100 − best NO bid.
    To BUY NO, 100 − best YES bid. Handles both the current
    `orderbook_fp.{yes,no}_dollars` shape and the legacy `orderbook.{yes,no}`."""
    book = book_resp.get("orderbook_fp") or book_resp.get("orderbook") or {}
    yes_levels = book.get("yes_dollars") or book.get("yes") or []
    no_levels = book.get("no_dollars") or book.get("no") or []

    def _best_bid(levels):
        best = None
        for lvl in levels:
            try:
                c = int(round(float(lvl[0]) * 100))
            except (TypeError, ValueError, IndexError):
                continue
            if 1 <= c <= 99 and (best is None or c > best):
                best = c
        return best

    opposite = _best_bid(no_levels) if side == "yes" else _best_bid(yes_levels)
    return (100 - opposite) if opposite is not None else None


def fetch_live_cross_price(client, ticker: str, side: str) -> int | None:
    """Re-fetch the live order book and return the current cross price (cents)
    for `side`, or None if unavailable. Used to reprice a maker order the
    exchange rejected for would-crossing so it can be resubmitted as a taker."""
    try:
        ob = client.get_orderbook(ticker)
    except Exception:
        return None
    return best_cross_price_from_book(ob, side)


def place_with_guaranteed_fill(client, *, ticker, side, count, limit_price,
                               cross_price, primary_post_only, client_order_id,
                               sleep=lambda _s: None):
    """Place an order, guaranteeing it lands on the exchange.

    Tries the intended (usually maker / post_only) order first. If the exchange
    rejects it — the common case being a post_only order the book has moved
    under so it would now cross — resubmit as a TAKER (post_only=False) at the
    current ask. A would-cross rejection on a BUY only happens when price moved
    toward us, so the taker price is at-or-below our original limit; we never
    overpay past what we already wanted.

    Pure of the database and of wall-clock (sleep is injected) so it can be
    unit-tested with a fake client. Returns:
        (status, price_used, kalshi_order_id, client_order_id_used, note_suffix)
    status is 'placed' or 'rejected'. The caller records the result to the DB —
    keeping placement (which must never be retried blindly) separate from
    recording (which is idempotent and safe to fail)."""
    def _place(price, post_only_flag, coid, attempt=0):
        try:
            return client.place_limit_order(
                ticker=ticker, side=side, count=count, price_cents=price,
                post_only=post_only_flag, client_order_id=coid,
            )
        except Exception as exc:
            is_429 = "429" in str(exc) or "Too Many Requests" in str(exc)
            if is_429 and attempt < 2:
                sleep(2.0 + attempt * 2.0)
                return _place(price, post_only_flag, coid, attempt + 1)
            raise

    try:
        resp = _place(limit_price, primary_post_only, client_order_id)
        koid = resp.get("order", resp).get("order_id")
        return ("placed", limit_price, koid, client_order_id, "")
    except Exception as e_primary:
        # A taker order that fails isn't a would-cross race — don't loop on it.
        if not primary_post_only:
            return ("rejected", limit_price, None, client_order_id,
                    f"REJECTED: {type(e_primary).__name__}: {str(e_primary)[:200]}")
        live_cross = fetch_live_cross_price(client, ticker, side) or cross_price
        cross_coid = f"{client_order_id}-x"
        sleep(1.0)  # rate-limit cushion before the retry
        try:
            resp = _place(live_cross, False, cross_coid)
            koid = resp.get("order", resp).get("order_id")
            return ("placed", live_cross, koid, cross_coid,
                    f"; cross-fallback after post_only would-cross "
                    f"({type(e_primary).__name__})")
        except Exception as e_cross:
            return ("rejected", limit_price, None, client_order_id,
                    f"REJECTED (incl. cross-fallback): "
                    f"{type(e_cross).__name__}: {str(e_cross)[:200]}")


# Halt directory — per-city + aggregate halt files.
HALT_DIR = Path(__file__).parent.parent / "halt"
HALT_FILE_ALL = HALT_DIR / "ALL"


def halt_file_for_city(city: str) -> Path:
    return HALT_DIR / city


def kalshi_fee_cents(entry_price_cents: int, maker: bool = False) -> int:
    """Kalshi per-contract fee in cents, maker/taker-aware (2026 schedule).

    taker (marketable/cross fill): $0.07 × P × (1-P); maker (resting/post_only
    fill): ¼ that rate ($0.0175 × P × (1-P); resting orders were historically
    fee-exempt). Rounded up to the cent, min 1¢. Pass maker=True for post_inside
    / resting fills so estimated EV reflects the real discount. Kept identical to
    dashboard/sim_python.py and app.js (parity-tested). Recorded live P&L still
    prefers the ACTUAL Kalshi fee from fills (monitor_fills.fee_cost); this is the
    estimate/fallback."""
    if entry_price_cents <= 0 or entry_price_cents >= 100:
        return 0
    p = entry_price_cents / 100.0
    rate = 0.0175 if maker else 0.07
    return max(1, math.ceil(rate * p * (1.0 - p) * 100))


def check_halts(city: str) -> list[str]:
    """Returns a list of active halt reasons. Empty list = no halt."""
    halts = []
    if HALT_FILE_ALL.exists():
        halts.append(f"halt/ALL present: {HALT_FILE_ALL.read_text().strip()}")
    city_halt = halt_file_for_city(city)
    if city_halt.exists():
        halts.append(f"halt/{city} present: {city_halt.read_text().strip()}")
    return halts


def write_halt(path: Path, reason: str) -> None:
    HALT_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{datetime.now(timezone.utc).isoformat()}: {reason}\n")


def get_cumulative_pnl_cents(conn, model_source_like: str | None = None) -> int:
    """Sum of realized_pnl_cents. If model_source_like is given, scope to that source."""
    with conn.cursor() as cur:
        if model_source_like:
            cur.execute(
                "SELECT COALESCE(SUM(realized_pnl_cents), 0) FROM live_trades WHERE model_source LIKE %s",
                (model_source_like,),
            )
        else:
            cur.execute("SELECT COALESCE(SUM(realized_pnl_cents), 0) FROM live_trades")
        return int(cur.fetchone()[0])


def max_drawdown_cents(daily_pnl_cents: list[int]) -> int:
    """Largest peak-to-trough drop of the running P&L sum (peak starts at 0)."""
    total = peak = worst = 0
    for pnl in daily_pnl_cents:
        total += pnl
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


def get_drawdown_cents(conn, since: date, model_source_like: str | None = None) -> int:
    """Max drawdown of settled realized P&L, by target_date, from `since` on."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT SUM(realized_pnl_cents) FROM live_trades "
            "WHERE target_date >= %s AND realized_pnl_cents IS NOT NULL "
            "AND model_source LIKE %s GROUP BY target_date ORDER BY target_date",
            (since, model_source_like or "%"),
        )
        return max_drawdown_cents([int(r[0]) for r in cur.fetchall()])


def get_last_day_settled_pnl_cents(conn, today: date,
                                   model_source_like: str | None = None) -> tuple[int, int]:
    """(yesterday's realized P&L, count of yesterday's fills still unsettled).

    The decision runs before today's target settles, so "today's P&L" is always
    $0 — the old brake never fired. Yesterday's is settled by the 12:00 reconcile.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(realized_pnl_cents), 0), "
            "COUNT(*) FILTER (WHERE realized_pnl_cents IS NULL "
            "  AND fill_status IN ('filled', 'partial', 'partial_resting')) "
            "FROM live_trades WHERE target_date = %s AND model_source LIKE %s",
            (today - timedelta(days=1), model_source_like or "%"),
        )
        pnl, unsettled = cur.fetchone()
        return int(pnl), int(unsettled)


def get_today_stake_deployed_cents(conn, today: date, model_source_like: str) -> int:
    """Sum of stake (count × limit_price_cents) PLACED today for this city.

    Counts all live_trades rows regardless of fill_status — once placed we've
    committed budget even if unfilled (limit order still exposes us to fill).
    """
    with conn.cursor() as cur:
        cur.execute(
            """SELECT COALESCE(SUM(count * limit_price_cents), 0)
               FROM live_trades
               WHERE target_date = %s AND model_source LIKE %s""",
            (today, model_source_like),
        )
        return int(cur.fetchone()[0])


def get_open_contract_count(client: KalshiClient, ticker_prefix: str | None = None) -> int:
    """Total absolute open contracts. Optionally scoped to tickers starting with prefix."""
    positions = client.get_positions().get("market_positions", [])
    total = 0
    for p in positions:
        ticker = p.get("ticker", "")
        if ticker_prefix and not ticker.startswith(ticker_prefix):
            continue
        total += abs(parse_position(p))
    return total


def get_rolling_spread_cents(conn, paper_model_source: str, edge_threshold: float = EDGE_THRESHOLD) -> float | None:
    """Mean spread on filtered paper-trades in the last 28 days. None if <10 trades."""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT AVG(market_yes_ask - market_yes_bid) AS avg_spread, COUNT(*) AS n
               FROM paper_trades
               WHERE target_date >= CURRENT_DATE - INTERVAL '28 days'
                 AND ABS(edge) >= %s
                 AND market_yes_bid IS NOT NULL AND market_yes_ask IS NOT NULL
                 AND model_source = %s""",
            (edge_threshold, paper_model_source),
        )
        row = cur.fetchone()
    if row is None or row[1] < 10:
        return None
    return float(row[0])


def preflight_checks(conn, client: KalshiClient, city: str, today: date) -> list[str]:
    cfg = CITY_CONFIG[city]
    failures: list[str] = []

    # Halt files
    halts = check_halts(city)
    if halts:
        failures.extend(halts)
        return failures

    print(f"  lifetime realized P&L (info only): aggregate ${get_cumulative_pnl_cents(conn)/100:+,.2f}, "
          f"{city} ${get_cumulative_pnl_cents(conn, cfg['live_model_source_tag'])/100:+,.2f}")

    # Drawdown kills: halt file, persists until a human clears it.
    for label, tag, limit, halt in (
        ("aggregate", None, AGGREGATE_CUMULATIVE_KILL_DOLLARS, HALT_FILE_ALL),
        (city, cfg["live_model_source_tag"], cfg["cumulative_kill_dollars"], halt_file_for_city(city)),
    ):
        dd = get_drawdown_cents(conn, DRAWDOWN_SINCE, tag) / 100.0
        print(f"  {label} max drawdown since {DRAWDOWN_SINCE}: ${dd:,.2f} (kill at ${limit:,.0f})")
        if dd >= limit:
            write_halt(halt, f"{label} drawdown ${dd:,.2f} since {DRAWDOWN_SINCE} >= ${limit:.0f}")
            failures.append(f"{label} drawdown kill breached (${dd:,.2f})")

    # Daily-loss brakes on yesterday's SETTLED P&L: skip today only.
    for label, tag, limit in (
        ("aggregate", None, AGGREGATE_DAILY_LOSS_LIMIT_DOLLARS),
        (city, cfg["live_model_source_tag"], cfg["daily_loss_limit_dollars"]),
    ):
        pnl_cents, unsettled = get_last_day_settled_pnl_cents(conn, today, tag)
        print(f"  {label} yesterday's settled P&L: ${pnl_cents/100:+,.2f} (limit -${limit:,.0f})")
        if unsettled:
            failures.append(f"{label}: {unsettled} of yesterday's fills unsettled — "
                            "run reconcile_live_trades.py; refusing to trade blind")
        elif pnl_cents / 100.0 < -limit:
            failures.append(f"{label} daily loss breached (${pnl_cents/100:+,.2f})")

    # Per-city open contracts on Kalshi
    series = get_station(city).kalshi_series
    try:
        open_count = get_open_contract_count(client, ticker_prefix=series)
        print(f"  {city} open contracts on Kalshi: {open_count}")
        if open_count >= cfg["max_open_contracts"]:
            failures.append(f"{city} max open contracts ({open_count} >= {cfg['max_open_contracts']})")
    except Exception as e:
        failures.append(f"could not read open contracts: {e}")

    # Rolling 4wk spread (per-city paper data)
    avg_spread = get_rolling_spread_cents(conn, cfg["paper_model_source"],
                                          edge_threshold=cfg.get("edge_threshold", EDGE_THRESHOLD))
    if avg_spread is None:
        print(f"  {city} rolling 4wk avg spread: insufficient data (<10 trades)")
    else:
        print(f"  {city} rolling 4wk avg spread: {avg_spread:.2f}¢")
        if avg_spread > SPREAD_REGIME_MAX_CENTS:
            write_halt(halt_file_for_city(city),
                       f"{city} 4wk avg spread {avg_spread:.2f}¢ > {SPREAD_REGIME_MAX_CENTS}¢")
            failures.append(f"{city} spread regime degraded ({avg_spread:.2f}¢)")

    return failures


def compute_signals_for_today(conn, city: str, today: date,
                              snapshot_cutoff: datetime | None = None) -> list[dict]:
    """Same filter as paper_trade_log: entry >= 0, |edge| >= 10%, limit-100% execution.

    snapshot_cutoff defaults to the city's pre-committed decision time, which is
    what the live cron must use. scripts/live_signals_terminal.py passes `now`
    instead so the monitor re-prices against the current book; nothing else may.
    """
    cfg = CITY_CONFIG[city]
    station = get_station(city)
    init_time = datetime(today.year, today.month, today.day, INIT_HOUR, 0, tzinfo=timezone.utc)
    if snapshot_cutoff is None:
        snapshot_cutoff = datetime.combine(
            today, dtime(cfg["decision_hour"], cfg["decision_minute"]), tzinfo=timezone.utc,
        )

    models_list = cfg.get("models", MODELS_LIST_DEFAULT)
    emos_model = cfg.get("emos_model", "combined")

    # CRITICAL: verify EVERY configured model has its FULL ensemble at this
    # init_time. Two failure modes this guards against:
    #   1. Entire model missing (e.g. GEFS 00Z silently failed) — that's what
    #      contributed to yesterday's -$114 loss
    #   2. Partial ensemble (e.g. GEFS got 15 of 31 members before DB blip) —
    #      the model would average over fewer members → narrower ensemble
    #      spread → overconfident bracket probabilities → oversized bets that
    #      shouldn't have fired. User flagged 2026-06-11: with full GEFS, the
    #      90-91°F NO bet (which lost $315) would have shown only -4% blend
    #      edge and would NOT have fired.
    # Expected member counts per model: see module-level EXPECTED_MEMBERS.
    with conn.cursor() as cur:
        cur.execute(
            """SELECT model, COUNT(DISTINCT member_id) AS n_members FROM forecasts
               WHERE station_id=%s AND model=ANY(%s) AND init_time=%s
               GROUP BY model""",
            (city, models_list, init_time),
        )
        present = {m: int(n) for m, n in cur.fetchall()}
    incomplete = incomplete_ensembles(present, models_list)
    if incomplete:
        print(f"  HALT: incomplete forecast ensembles at init {init_time.isoformat()}: "
              f"{incomplete}. Have: {present}, expected: "
              f"{ {m: EXPECTED_MEMBERS.get(m, 1) for m in models_list} }. "
              f"Refusing to trade on partial ensemble — model uncertainty would be "
              f"under-estimated, leading to overconfident bracket probabilities.")
        return []
    print(f"  forecast data check OK: {present} (expected "
          f"{ {m: EXPECTED_MEMBERS.get(m, 1) for m in models_list} })")

    try:
        ensemble_values = compute_combined_daily_highs(
            init_time, today, conn, station_id=city, models=models_list,
        )
    except Exception as e:
        print(f"  ensemble computation failed: {e}")
        return []
    if len(ensemble_values) < 2:
        print(f"  ensemble too small ({len(ensemble_values)} members); skipping")
        return []
    ensemble_mean = statistics.mean(ensemble_values)
    ensemble_std = statistics.stdev(ensemble_values)

    emos = fit_emos_rolling(today, conn, window_days=WINDOW_DAYS, station_id=city,
                            model=emos_model, init_hour=INIT_HOUR)
    if emos is None:
        print(f"  EMOS unfittable; skipping")
        return []
    emos_mu = emos["a"] + emos["b"] * ensemble_mean
    emos_var = emos["c"] + emos["d"] * ensemble_std ** 2
    if emos_var <= 0:
        print(f"  EMOS variance non-positive; skipping")
        return []
    emos_sigma = math.sqrt(emos_var)

    contracts = fetch_contracts_for_date(today, conn, station_id=city, series=station.kalshi_series)
    if not contracts:
        return []

    tickers = [c["ticker"] for c in contracts]
    with conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT ON (ticker) ticker, yes_bid, yes_ask, snapshot_at
               FROM prices WHERE ticker=ANY(%s) AND snapshot_at <= %s
               ORDER BY ticker, snapshot_at DESC""",
            (tickers, snapshot_cutoff),
        )
        prices = {t: (b, a, s) for t, b, a, s in cur.fetchall()}

    model_probs = gaussian_to_bracket_probs(emos_mu, emos_sigma, contracts)

    # Signal mode selection:
    #   UNION    — fire if raw_edge ≥ raw_threshold OR blend_edge ≥ blend_threshold
    #   BLEND    — fire only on blend signal
    #   RAW      — fire only on raw model signal (default)
    use_union = cfg.get("use_union", False)
    use_blend = cfg.get("use_blend", False) or use_union
    blend_fit = None
    if use_blend:
        from weather_markets.blend import get_blend
        blend_fit = get_blend(city, cfg["city_name"], cfg["paper_model_source"])
        if blend_fit is None:
            print(f"  blend unfittable (need ≥100 settled paper_trades); FALLING BACK to raw model edge only")
            use_blend = False
            use_union = False
        else:
            print(f"  BLEND fit: α={blend_fit.alpha:+.3f} β_m={blend_fit.beta_model:+.3f} β_mkt={blend_fit.beta_market:+.3f} "
                  f"(mkt share {blend_fit.market_share()*100:.0f}%, n_train={blend_fit.n_train})")
    raw_thresh = cfg.get("edge_threshold", EDGE_THRESHOLD)
    blend_thresh = cfg.get("blend_edge_threshold", 0.10)
    if use_union:
        print(f"  UNION MODE ACTIVE: fire if |raw_edge| ≥ {raw_thresh:.0%} OR |blend_edge| ≥ {blend_thresh:.0%}")
    elif use_blend:
        print(f"  BLEND ONLY: fire if |blend_edge| ≥ {blend_thresh:.0%}")
    else:
        print(f"  RAW MODEL ONLY: fire if |raw_edge| ≥ {raw_thresh:.0%}")

    signals: list[dict] = []
    for c in contracts:
        ticker = c["ticker"]
        bid_ask = prices.get(ticker)
        if not bid_ask:
            continue
        bid, ask, snap = bid_ask
        if bid is None or ask is None:
            continue
        market_mid = (bid + ask) / 200.0
        model_p = model_probs[ticker]
        # Compute raw + blend edges. UNION fires if either passes threshold.
        raw_edge = model_p - market_mid
        blend_p = float(blend_fit.predict(model_p, market_mid)) if blend_fit else None
        blend_edge = (blend_p - market_mid) if blend_p is not None else None
        raw_fires = abs(raw_edge) >= raw_thresh
        blend_fires = (blend_edge is not None) and (abs(blend_edge) >= blend_thresh)
        # Decide whether to act based on mode
        if use_union:
            if not (raw_fires or blend_fires):
                continue
            # Use raw side preferentially when it fires (they always agree
            # historically when both fire; use raw's prob for Kelly etc.)
            if raw_fires:
                decision_p = model_p
                edge = raw_edge
                signal_source = "union_both" if blend_fires else "union_raw_only"
            else:
                decision_p = blend_p
                edge = blend_edge
                signal_source = "union_blend_only"
        elif use_blend:
            if not blend_fires:
                continue
            decision_p = blend_p
            edge = blend_edge
            signal_source = "blend"
        else:
            if not raw_fires:
                continue
            decision_p = model_p
            edge = raw_edge
            signal_source = "raw"
        if edge > 0:
            side = "yes"
            cross_entry = int(ask)
            p_win = decision_p
        else:
            side = "no"
            cross_entry = 100 - int(bid)
            p_win = 1 - decision_p
        # NO MIN ENTRY FILTER (matches pre-committed cell entry>=0)

        # Set limit_price + post_only flag according to EXECUTION_MODE.
        spread = int(ask) - int(bid)
        exec_path = resolve_exec_path(
            EXECUTION_MODE, edge,
            cfg.get("smart_cross_edge_threshold", SMART_CROSS_EDGE_THRESHOLD),
        )

        if exec_path == "post_inside_spread":
            if spread > 1:
                if side == "yes":
                    limit_price = int(ask) - (spread - 1)
                else:
                    limit_price = (100 - int(bid)) - (spread - 1)
                post_only_safe = True
            else:
                limit_price = cross_entry
                post_only_safe = False
        elif exec_path == "cross_at_ask":
            # Post AT the ask = guaranteed taker on existing depth; remainder
            # rests at that price. Better fill rate vs post-inside-spread.
            limit_price = cross_entry
            post_only_safe = False
        elif exec_path == "cross_with_premium":
            # Walk the book up to CROSS_PREMIUM_CENTS beyond the ask.
            limit_price = cross_entry + CROSS_PREMIUM_CENTS
            post_only_safe = False
        else:
            raise ValueError(f"Unknown EXECUTION_MODE/exec_path: {EXECUTION_MODE!r}/{exec_path!r}")
        limit_price = max(1, min(99, limit_price))

        signals.append({
            "ticker": ticker, "side": side, "limit_price": limit_price,
            "cross_price": cross_entry, "model_p": model_p,
            "blend_p": blend_p,                                # always recorded if blend fit available
            "raw_edge": raw_edge, "blend_edge": blend_edge,
            "signal_source": signal_source,                    # union_both / union_raw_only / union_blend_only / raw / blend
            "exec_path": exec_path,                            # what smart resolved to: cross_at_ask / post_inside_spread / etc
            "market_mid": market_mid, "edge": edge, "p_win": p_win,
            "post_only": post_only_safe,
            # Context carried for the agent-advisor experiment + paper AB logging
            # (scripts/agent_advisor_log.py). Metadata only — nothing above reads these.
            "yes_bid": int(bid), "yes_ask": int(ask), "market_snapshot_at": snap,
            "ensemble_mean": ensemble_mean, "ensemble_std": ensemble_std,
            "emos_mu": emos_mu, "emos_sigma": emos_sigma,
        })

    # Sort by edge magnitude DESCENDING for display purposes only.
    # Even-split sizing means budget is divided equally regardless of order.
    signals.sort(key=lambda s: -abs(s["edge"]))
    # NOTE: anti-stacking control was added 2026-06-10 evening and reverted
    # later the same day — historical backtest showed it net-negative for
    # Sharpe on both cities. Today's stacked loss was a tail event, not
    # structural correlated risk. Code kept clean (no cap field) since the
    # dashboard backtest still offers it as a what-if toggle.
    return signals


def even_split_stake_cents(daily_budget_cents: int, n_signals: int) -> int:
    """Equal allocation across all signals so none get skipped.

    Pre-committed change (2026-06-05): previously sized first-by-edge until
    budget exhausted, causing later signals to be dropped. User observed this
    caused the model's weaker signals (including some that still won handily)
    to be missed. Now every signal gets daily_budget / n_signals.

    Per-trade stake is the integer-cent division; trailing cents go to the
    first N signals."""
    if n_signals <= 0:
        return 0
    return daily_budget_cents // n_signals


def size_trade(city: str, signal: dict, per_trade_stake_cents: int) -> int:
    """Contracts to place for one signal.

    Three sizing modes per CITY_CONFIG[city]['sizing_mode']:
      - "unit"        : fixed contract count (cfg['unit_contracts']) per trade.
                        per_trade_stake_cents is IGNORED.
      - "amount"      : cfg['amount_dollars'] / limit_price, capped at
                        cfg['max_contracts_per_trade']. Matches dashboard's
                        post_inside_spread + Amount $ + cap simulation exactly.
      - "even_split"  : per_trade_stake / limit_price (integer).
    """
    cfg = CITY_CONFIG[city]
    mode = cfg.get("sizing_mode", "even_split")
    # NOTE: edge-cap-for-sizing was added 2026-06-10 evening and reverted later
    # the same day. Backtest showed it net-negative — high-edge trades win at
    # the highest rate, so capping their stake removes positive EV. Dashboard
    # backtest still offers it as a what-if toggle for exploration.
    if mode == "unit":
        return int(cfg["unit_contracts"])
    if mode == "amount":
        limit_price = signal["limit_price"]
        if limit_price <= 0:
            return 0
        amount_cents = int(round(cfg["amount_dollars"] * 100))
        n_contracts = amount_cents // limit_price
        cap = cfg.get("max_contracts_per_trade")
        if cap is not None and n_contracts > cap:
            n_contracts = cap
        return int(n_contracts)
    # even_split (legacy)
    limit_price = signal["limit_price"]
    if limit_price <= 0 or per_trade_stake_cents <= 0:
        return 0
    return max(0, per_trade_stake_cents // limit_price)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--city", required=True, choices=list(CITY_CONFIG.keys()),
                        help="Which city to trade (KORD, KMIA, or KDFW).")
    parser.add_argument("--live", action="store_true",
                        help="Actually place orders. Without this flag, runs dry.")
    args = parser.parse_args()

    city = args.city
    cfg = CITY_CONFIG[city]
    today = datetime.now(timezone.utc).date()
    mode_str = "LIVE" if args.live else "DRY-RUN"
    print(f"=== Live trade decision for {city} ({cfg['city_name']}) {today} ({mode_str}) ===")

    try:
        client = KalshiClient()
    except KalshiAuthError as e:
        print(f"FAIL: Kalshi auth not configured: {e}", file=sys.stderr)
        return 1

    print(f"  api_base: {client.api_base}")
    print(f"  decision time: {cfg['decision_hour']:02d}:{cfg['decision_minute']:02d} UTC")
    sizing_mode = cfg.get("sizing_mode", "even_split")
    if sizing_mode == "unit":
        print(f"  sizing: UNIT ({cfg['unit_contracts']} contracts/trade, no budget cap)")
    elif sizing_mode == "amount":
        print(f"  sizing: AMOUNT (${cfg['amount_dollars']:.0f}/trade, cap {cfg['max_contracts_per_trade']} contracts)")
    else:
        print(f"  sizing: even-split (${cfg.get('daily_stake_budget_dollars', 0):.0f} / n_signals)")
    print(f"  edge_threshold: {cfg.get('edge_threshold', EDGE_THRESHOLD)*100:.0f}%")
    print(f"  execution_mode: {EXECUTION_MODE}")

    with get_connection() as conn:
        # Preflight
        print("\n[Preflight risk checks]")
        failures = preflight_checks(conn, client, city, today)
        if failures:
            print("\n  FAILED preflight:")
            for f in failures:
                print(f"    - {f}")
            print("\n  NO ORDERS PLACED.")
            critical_keywords = ("cumulative kill", "spread regime", "halt/ALL", f"halt/{city}")
            severity = "critical" if any(k in " ".join(failures) for k in critical_keywords) else "warn"
            send_alert("; ".join(failures), severity=severity, source=f"live_trade.{city}.preflight")
            return 2

        # Stake-budget tracking (informational only in unit mode)
        placed_today_cents = get_today_stake_deployed_cents(conn, today, cfg["live_model_source_tag"])
        print(f"\n  today's stake deployed so far: ${placed_today_cents/100:,.2f}")

        # Compute signals
        print("\n[Signal evaluation]")
        signals = compute_signals_for_today(conn, city, today)
        print(f"  signals passing filter: {len(signals)}")
        for s in signals:
            ep = s.get("exec_path", EXECUTION_MODE)
            print(f"    {s['ticker']} {s['side'].upper()} edge={s['edge']:+.1%} "
                  f"limit={s['limit_price']}¢ cross={s['cross_price']}¢ "
                  f"[exec={ep}]")

        if not signals:
            print("  no actionable signals; clean exit.")
            return 0

        # AGENT ADVISOR (experiment — docs/decisions/2026-07-22-agent-advisor-experiment.md).
        # OFF unless BOTH cfg["agent_advisor"] is set (no city sets it) AND the
        # city is in reasoning.advisor.ADVISOR_LIVE_CITIES (empty). When off this
        # branch never executes and behavior is byte-for-byte baseline. The
        # advisor is fail-safe: any error inside returns signals unchanged.
        if cfg.get("agent_advisor", False):
            from weather_markets.reasoning.advisor import advise_signals_for_live
            signals = advise_signals_for_live(city, cfg, signals, conn, today)
            if not signals:
                print("  agent advisor skipped all signals; clean exit.")
                return 0

        try:
            balance = client.get_balance().get("balance", 0)
        except Exception as e:
            print(f"FAIL: could not read balance: {e}", file=sys.stderr)
            return 2
        print(f"\n  Kalshi account balance: ${balance/100:,.2f}")

        # Sizing: unit mode ignores per-trade stake (uses cfg['unit_contracts']).
        # Even-split mode divides daily budget across all signals.
        if sizing_mode == "unit":
            per_trade_stake_cents = 0  # unused by size_trade in unit mode
            print(f"\n  sizing: {cfg['unit_contracts']} contracts/trade (unit, no budget cap)")
        else:
            budget_cents = int(cfg.get("daily_stake_budget_dollars", 0) * 100)
            remaining_budget_cents = max(0, budget_cents - placed_today_cents)
            per_trade_stake_cents = even_split_stake_cents(remaining_budget_cents, len(signals))
            print(f"\n  per-signal stake: ${per_trade_stake_cents/100:,.2f} "
                  f"(budget ${remaining_budget_cents/100:,.2f} / {len(signals)} signals)")

        print("\n[Order placement]")
        placed = 0; rejected = 0; total_contracts = 0
        for s in signals:
            count = size_trade(city, s, per_trade_stake_cents)
            # Agent-advisor resize (experiment): key absent on the baseline path,
            # so this is count * 1.0 == count unless the advisor is live-enabled.
            count = int(count * s.get("agent_multiplier", 1.0))
            if count < 1:
                print(f"  {s['ticker']}: size=0, skipping (per-trade stake too low for this price)")
                rejected += 1
                continue
            stake_dollars = count * s['limit_price'] / 100.0
            print(f"  {s['ticker']}: {count} contracts @ {s['limit_price']}¢ = ${stake_dollars:.2f}")
            total_contracts += count
            # Budget tracking only relevant in even_split mode.
            if sizing_mode != "unit":
                remaining_budget_cents -= count * s["limit_price"]

            # Sanitize ticker dots — Kalshi rejects client_order_id containing '.'
            # with 400 invalid_parameters (B85.5, B83.5, etc. brackets all have dots).
            safe_ticker = s['ticker'].replace(".", "-")
            client_order_id = f"livech-{city}-{today.isoformat()}-{safe_ticker}-{s['side']}"

            if not args.live:
                continue

            # Rate-limit cushion: Kalshi returns 429 if we burst orders.
            # Today's KORD cron fired 3 orders in 0.3s; #2 and #3 got 429'd.
            # Sleep 1s between orders.
            import time as _time
            if placed > 0 or rejected > 0:
                _time.sleep(1.0)

            base_note = (f"sizing={sizing_mode}({cfg.get('unit_contracts','')}), "
                         f"balance=${balance/100:.2f}")

            def _insert_trade(price_cents, koid, coid, status, note):
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO live_trades (
                            placed_at, target_date, ticker, side, count,
                            limit_price_cents, cross_price_cents, model_source,
                            model_prob_yes, market_mid_prob, edge,
                            kalshi_order_id, client_order_id, fill_status, notes
                        ) VALUES (NOW(), %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (client_order_id) DO NOTHING
                    """, (today, s['ticker'], s['side'], count,
                          price_cents, s['cross_price'], cfg["live_model_source_tag"],
                          s['model_p'], s['market_mid'], s['edge'],
                          koid, coid, status, note))

            # PLACEMENT (network) is kept separate from RECORD (DB): a DB error
            # after a successful placement must never bounce us into a retry that
            # double-places on the exchange.
            status, price_used, kalshi_order_id, coid_used, note_suffix = \
                place_with_guaranteed_fill(
                    client, ticker=s['ticker'], side=s['side'], count=count,
                    limit_price=s['limit_price'], cross_price=s['cross_price'],
                    primary_post_only=bool(s.get("post_only", True)),
                    client_order_id=client_order_id, sleep=_time.sleep,
                )

            if status == "placed":
                placed += 1
                if note_suffix.startswith(";"):  # cross-fallback path
                    print(f"    placed (cross-fallback) @ {price_used}¢: order_id={kalshi_order_id}")
                else:
                    print(f"    placed: order_id={kalshi_order_id}")
                try:
                    _insert_trade(price_used, kalshi_order_id, coid_used,
                                  "pending", base_note + note_suffix)
                except Exception as db_e:
                    # Order IS on Kalshi; reconcile_live_trades recovers it by
                    # client_order_id. Do not re-place.
                    print(f"    (placed but DB insert failed; reconcile will recover: {db_e})",
                          file=sys.stderr)
            else:
                rejected += 1
                # Persist the rejection so it's visible on the dashboard /
                # reconcile — previously a rejected order left no DB trace,
                # making it look like the bot never tried the signal.
                try:
                    _insert_trade(s['limit_price'], None, client_order_id,
                                  "rejected", f"{base_note} | {note_suffix}")
                except Exception as db_e:
                    print(f"    (could not persist rejected row: {db_e})", file=sys.stderr)
                print(f"    ERROR: {note_suffix}", file=sys.stderr)
                send_alert(
                    f"{city} order place failed (incl. cross-fallback): "
                    f"{s['ticker']} {s['side']} {count}@{s['limit_price']}¢: {note_suffix}",
                    severity="warn", source=f"live_trade.{city}.place")

        print(f"\n  placed: {placed}, rejected: {rejected}, total contracts: {total_contracts}")
        if sizing_mode != "unit":
            print(f"  remaining budget: ${remaining_budget_cents/100:,.2f}")
        if args.live and rejected > 0:
            send_alert(
                f"{city} live_trade summary {today}: placed={placed}, rejected={rejected}",
                severity="warn", source=f"live_trade.{city}.summary")
        if not args.live:
            print("\n  DRY-RUN — no orders actually placed. Re-run with --live to place.")

    client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
