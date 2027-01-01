"""Targeted repair of the existing Yahoo dataset. Independent state and manifest."""
import datetime as dt
import math
from zoneinfo import ZoneInfo
from collectors.prices_yahoo import SCHEMA, SRC, download
from mdata.run import main, write_by_year


def sessions():
    import exchange_calendars as xc
    ny = dt.datetime.now(ZoneInfo("America/New_York"))
    end = ny.date() - dt.timedelta(days=1)
    calendar = xc.get_calendar("XNYS", start="2023-12-01", end=ny.date())
    return calendar.sessions_in_range("2024-01-01", end).strftime("%Y-%m-%d").tolist()


def validate(frame, required):
    if frame.empty or set(frame.ticker) != {"^GSPC"} or frame.date.duplicated().any():
        raise ValueError("Empty or ambiguous benchmark")
    if set(required) - set(frame.date):
        raise ValueError("Missing benchmark sessions")
    for col in ["open", "close", "adj_close"]:
        if not all(math.isfinite(v) and v > 0 for v in frame.loc[frame.date.isin(required), col]):
            raise ValueError("Invalid benchmark quote")


def collect(run, mode, args):
    if not run.store.s3:
        raise RuntimeError("Private storage required")
    required = sessions()
    df = download(["^GSPC"], "max" if mode == "backfill" else "1mo")
    df = df[df.date <= required[-1]].copy()
    if mode == "incremental":
        required = required[-5:]
    validate(df, required)
    if mode == "backfill" and min(df.date) > "1957-03-04":
        raise ValueError("Short benchmark history")
    write_by_year(run, "prices_daily", run.stamp(df, SRC), "date", schema=SCHEMA)
    seen = set()
    for key in run.files:
        rows = run.store.get_parquet(key)
        if rows is None or set(rows.run_id) != {run.id} or seen.intersection(rows.date):
            raise RuntimeError("Benchmark read-back failed")
        validate(rows, set(required).intersection(rows.date))
        seen.update(rows.date)
    if seen != set(df.date):
        raise RuntimeError("Incomplete benchmark read-back")
    run.state.update(first=min(seen), last=max(seen), verified=len(seen))
    run.metrics.update(coverage_pct=100, first=min(seen), sessions_checked=len(required))
    run.notes.append("Yahoo price index. Earlier vendor history is not a live S&P 500 track record.")


if __name__ == "__main__":
    main("benchmark", collect)
