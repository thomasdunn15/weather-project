"""
Pipeline health check: runs daily after the paper-trade cron, alerts on
silent failures that would cost data-accumulation days.

Checks (in order; multiple can fire per run):
  1. Paper-trade cron actually fired today (paper_trade.log mtime past 14:45 UTC).
  2. Today's 00Z ECMWF forecast is in the DB (model='ifs', expected by ~07 UTC).
  3. Most recent observation is within 36 hours.
  4. Most recent Kalshi price snapshot is within 30 minutes.
  5. No uvicorn dashboard is running from outside this repo (worktree dev
     servers stack up and OOM the box).
  6. The Polymarket reconcile job finished its last scheduled run.

On any failure: append to /var/log/weather/health_alerts.log and exit 1.
On all passing: write nothing (empty alert log = healthy pipeline).

The alert log staying empty is the success signal — `tail` it occasionally
or set MAILTO in crontab to get email on non-zero exit.

Run with: uv run python scripts/check_pipeline_health.py
"""
from datetime import datetime, time, timedelta, timezone
import pathlib
from pathlib import Path

from weather_markets.db import get_connection


ALERT_LOG = Path("/var/log/weather/health_alerts.log")
PAPER_TRADE_LOG = Path("/var/log/weather/paper_trade.log")
PAPER_TRADE_CRON_HOUR = 14
PAPER_TRADE_CRON_MINUTE = 45
EXPECTED_FORECAST_MODEL = "ifs"
EXPECTED_FORECAST_INIT_HOUR = 0
STATION_ID = "KNYC"
OBSERVATION_MAX_DAYS_BEHIND = 2     # Allow 1 day natural lag (CF6 publishes after midnight ET)
PRICE_SNAPSHOT_MAX_AGE_MINUTES = 30
PM_RECONCILE_OK = Path("/var/log/weather/reconcile_pm.ok")
PM_RECONCILE_CRONS = (time(13, 12), time(20, 12))   # keep in step with docs/crontab.txt
PM_RECONCILE_GRACE = timedelta(minutes=15)          # its 429 retries can take several minutes
REPO_ROOT = Path(__file__).resolve().parents[1]


def emit_alert(now: datetime, symptom: str) -> None:
    """Append a timestamped ALERT line to the alert log."""
    ALERT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with ALERT_LOG.open("a") as f:
        f.write(f"[{now.isoformat()}] ALERT: {symptom}\n")
    print(f"ALERT: {symptom}")


def check_paper_trade_cron(now: datetime, alerts: list[str]) -> None:
    """Did the paper-trade cron fire today?"""
    expected_after = datetime.combine(
        now.date(), time(PAPER_TRADE_CRON_HOUR, PAPER_TRADE_CRON_MINUTE), tzinfo=timezone.utc,
    )
    if now < expected_after:
        return  # Cron hasn't been due yet today — don't alert.

    if not PAPER_TRADE_LOG.exists():
        alerts.append(f"paper_trade.log does not exist at {PAPER_TRADE_LOG}")
        return

    mtime = datetime.fromtimestamp(PAPER_TRADE_LOG.stat().st_mtime, tz=timezone.utc)
    if mtime < expected_after:
        alerts.append(
            f"paper_trade.log not appended since cron was due "
            f"(latest mtime: {mtime.isoformat()}, expected after {expected_after.isoformat()})"
        )


def check_forecast_freshness(now: datetime, alerts: list[str]) -> None:
    """Today's expected forecast init must be in the DB."""
    expected_init = datetime.combine(
        now.date(), time(EXPECTED_FORECAST_INIT_HOUR, 0), tzinfo=timezone.utc,
    )
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM forecasts WHERE station_id = %s AND model = %s AND init_time = %s LIMIT 1",
                (STATION_ID, EXPECTED_FORECAST_MODEL, expected_init),
            )
            if cur.fetchone() is None:
                alerts.append(
                    f"no {EXPECTED_FORECAST_MODEL} forecast for {expected_init.isoformat()} "
                    "(ECMWF 00Z ingest cron at 07 UTC may have failed)"
                )


def check_observation_freshness(now: datetime, alerts: list[str]) -> None:
    """Latest observation date should be at most OBSERVATION_MAX_DAYS_BEHIND days
    behind today. Observations are once-daily and CF6 publishes after midnight ET,
    so a 1-day natural lag is expected."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT MAX(date) FROM observations WHERE station_id = %s",
                (STATION_ID,),
            )
            latest = cur.fetchone()[0]
    if latest is None:
        alerts.append("observations table is empty")
        return
    days_behind = (now.date() - latest).days
    if days_behind > OBSERVATION_MAX_DAYS_BEHIND:
        alerts.append(
            f"latest observation is {latest} ({days_behind} days behind today, "
            f"max {OBSERVATION_MAX_DAYS_BEHIND})"
        )


def check_price_snapshot_freshness(now: datetime, alerts: list[str]) -> None:
    """The latest Kalshi price snapshot should be very recent (every-5-min cron)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(snapshot_at) FROM prices")
            latest = cur.fetchone()[0]
    if latest is None:
        alerts.append("prices table is empty")
        return
    age_minutes = (now - latest).total_seconds() / 60
    if age_minutes > PRICE_SNAPSHOT_MAX_AGE_MINUTES:
        alerts.append(
            f"latest price snapshot is {latest.isoformat()} "
            f"({age_minutes:.1f}m old, max {PRICE_SNAPSHOT_MAX_AGE_MINUTES}m)"
        )


# Per venue: (max price-snapshot age in minutes, or None if the venue has no quote feed).
# Kalshi snapshots every 5 min, Polymarket every 15; ForecastEx has contracts but no book.
VENUE_PRICE_MAX_AGE_MINUTES = {"kalshi": 30, "polymarket": 45, "forecastex": None}


def check_venue_freshness(now: datetime, alerts: list[str]) -> None:
    """Each venue must have contracts for today onward and its OWN fresh prices.

    The global MAX(snapshot_at) check passed for 12 days (2026-11-18..12-01) while
    Kalshi discovery crashed on every series: Polymarket rows kept it green, and
    no Kalshi contract after 11-18 existed for paper or live trading.
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.platform, MAX(c.target_date),
                       (SELECT MAX(p.snapshot_at) FROM prices p JOIN contracts c2
                          ON c2.ticker = p.ticker
                        WHERE c2.platform = c.platform
                          AND p.snapshot_at > now() - interval '1 day')
                FROM contracts c WHERE c.platform = ANY(%s) GROUP BY c.platform""",
                (list(VENUE_PRICE_MAX_AGE_MINUTES),))
            rows = {r[0]: r[1:] for r in cur.fetchall()}
    for venue, max_age in VENUE_PRICE_MAX_AGE_MINUTES.items():
        newest_target, latest_snap = rows.get(venue, (None, None))
        if newest_target is None or newest_target < now.date():
            alerts.append(f"{venue}: newest contract target_date is {newest_target} "
                          f"(< today {now.date()}) — contract discovery is broken")
        if max_age is None:
            continue
        if latest_snap is None or (now - latest_snap).total_seconds() / 60 > max_age:
            alerts.append(f"{venue}: latest price snapshot {latest_snap} older than {max_age}m")


def check_pm_reconcile(now: datetime, alerts: list[str]) -> None:
    """The last reconcile run that should be done by now must have succeeded.

    It crashed on every run from 2026-12-01 to 12-03 and nothing said so, leaving
    fills unrecorded and the Polymarket kill switch reading stale P&L. The marker
    is only touched after a successful save, so a crash, a hang and a run that
    never started all look the same here.
    """
    due = max(d for day in (now.date(), now.date() - timedelta(days=1))
              for t in PM_RECONCILE_CRONS
              if (d := datetime.combine(day, t, tzinfo=timezone.utc)) + PM_RECONCILE_GRACE <= now)
    last_ok = (datetime.fromtimestamp(PM_RECONCILE_OK.stat().st_mtime, tz=timezone.utc)
               if PM_RECONCILE_OK.exists() else None)
    if last_ok is None or last_ok < due:
        alerts.append(
            f"Polymarket reconcile has not succeeded since it was due at {due:%Y-%m-%d %H:%M} UTC "
            f"(last success: {last_ok:%Y-%m-%d %H:%M} UTC) — see reconcile_pm.log" if last_ok else
            f"Polymarket reconcile due {due:%Y-%m-%d %H:%M} UTC has no recorded success — "
            f"see reconcile_pm.log")


def check_stray_dashboards(now: datetime, alerts: list[str]) -> None:
    """Only the repo's own dashboard should be running.

    Worktree dev servers (wt-*/) are the recurring cause: each uvicorn holds
    several hundred MB, the box has no swap, and stacking them OOM-killed prod
    Postgres on 2026-06-19 while live trading was running. Reads /proc directly
    so there is no dependency on pgrep/ps output formats.
    """
    # One dashboard spawns ~3 processes (shell -> uv -> python), so group by
    # directory or a single stray server reports as three alerts.
    stray: dict[pathlib.Path, list[str]] = {}
    for proc in pathlib.Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            cmdline = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode()
            if "uvicorn" not in cmdline or "dashboard.app" not in cmdline:
                continue
            cwd = (proc / "cwd").resolve()
        except (OSError, PermissionError):
            continue        # process exited mid-scan, or belongs to another user
        if cwd != REPO_ROOT:
            stray.setdefault(cwd, []).append(proc.name)
    for cwd, pids in sorted(stray.items()):
        alerts.append(
            f"stray dashboard running from {cwd} (expected {REPO_ROOT}) — "
            f"kill {' '.join(sorted(pids))} before it OOMs Postgres"
        )


def main() -> None:
    now = datetime.now(tz=timezone.utc)
    alerts: list[str] = []

    check_paper_trade_cron(now, alerts)
    check_forecast_freshness(now, alerts)
    check_observation_freshness(now, alerts)
    check_price_snapshot_freshness(now, alerts)
    check_venue_freshness(now, alerts)
    check_pm_reconcile(now, alerts)
    check_stray_dashboards(now, alerts)

    if not alerts:
        print(f"[{now.isoformat()}] all checks passed")
        return

    for symptom in alerts:
        emit_alert(now, symptom)

    raise SystemExit(1)


if __name__ == "__main__":
    main()
