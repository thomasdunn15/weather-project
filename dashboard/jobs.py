"""What runs when, read from docs/crontab.txt and the job logs, so the page can
not disagree with the schedule that is actually installed."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

CRONTAB = Path(__file__).resolve().parent.parent / "docs" / "crontab.txt"
LOGS = Path("/var/log/weather")


def cron_times(command: str, text: str | None = None) -> list[str]:
    """['HH:MM', ...] UTC for every daily line whose command contains `command`."""
    out = []
    for line in (CRONTAB.read_text() if text is None else text).splitlines():
        m = re.match(r"(\d+) ([\d,]+) \* \* \* (.*)", line)
        if m and command in m.group(3):
            out += [f"{int(h):02d}:{int(m.group(1)):02d}" for h in m.group(2).split(",")]
    return sorted(out)


def decision_utc(command: str, default: str) -> str:
    try:
        return (cron_times(command) or [default])[0]
    except OSError:
        return default


# (name, command in the crontab, log file, oldest a healthy log can be in hours,
#  text a good run always prints near its end)
JOBS = [
    ("Polymarket orders", "live_trade_polymarket.py --live", "live_trade_pm.log", 25, None),
    ("Kalshi Miami orders", "live_trade.py --city KMIA --live", "live_trade.log", 25, None),
    ("Polymarket results", "reconcile_pm_trades.py --apply", "reconcile_pm.log", 25, "cumulative realized:"),
    ("Kalshi results", "reconcile_live_trades.py", "reconcile.log", 25, None),
    ("Paper signals", "paper_trade_log.py", "paper_trade.log", 25, None),
    ("Kalshi prices", None, "snapshot.log", 0.25, None),
    ("Polymarket prices", None, "polymarket_snapshot.log", 0.6, None),
    ("Robinhood prices", None, "robinhood_book.log", 0.25, None),
]
_FAILED = re.compile(r"^[\w.]*(Error|Exception|Interrupt)\b")


def log_state(path: Path, max_age_h: float, now: datetime,
              done: str | None = None) -> tuple[str, str]:
    """(status, when). A job that died leaves its exception as the last line."""
    try:
        st = path.stat()
        with path.open("rb") as f:
            f.seek(max(0, st.st_size - 20_000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return "warn", "no log"
    ran = datetime.fromtimestamp(st.st_mtime, timezone.utc)
    mins = int((now - ran).total_seconds() // 60)
    when = f"{mins}m ago" if mins < 60 else f"{mins // 60}h ago"
    # An error page the venue sent back can follow the exception for pages, so a
    # job with a known success line is judged by which came last.
    lines = [x for x in tail.splitlines() if x.strip()]
    crashed = (tail.rfind("Traceback (most recent") > tail.rfind(done) if done
               else any(_FAILED.match(x) for x in lines[-3:]))
    if crashed:
        return "error", f"failed {when}"
    return ("ok" if mins <= max_age_h * 60 else "warn"), when


def job_health(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    try:
        text = CRONTAB.read_text()
    except OSError:
        text = ""
    out = []
    for name, cmd, log, max_age, done in JOBS:
        status, when = log_state(LOGS / log, max_age, now, done)
        times = cron_times(cmd, text) if cmd else []
        out.append({"name": name, "status": status, "last": when,
                    "desc": f"daily {' and '.join(times)} UTC" if times else "every few minutes"})
    return out


def next_trade(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    best = None
    for name, cmd in (("Polymarket", JOBS[0][1]), ("Kalshi", JOBS[1][1])):
        h, m = map(int, decision_utc(cmd, "15:30").split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
        if best is None or at < best[0]:
            best = (at, name)
    return {"label": best[1], "at": best[0].strftime("%H:%M UTC"),
            "inMin": int((best[0] - now).total_seconds() // 60)}
