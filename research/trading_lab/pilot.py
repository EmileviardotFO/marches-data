"""Daily diagnostic only. No holdings overnight, no future versions in as-of signals."""
from collections import defaultdict
from datetime import datetime, time, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json

from research.trading_lab.inventory import PANEL
NY = ZoneInfo("America/New_York")
COST = 0.0005  # per side, applied to traded notional

def versions(rows):
    book = defaultdict(list)
    for ticker, date, stamp, run, op, close in rows:
        if not stamp or not stamp.tzinfo or not run or not date:
            continue
        # Exclude intraday snapshots. Conservative 16:00 cutoff even on short sessions.
        if stamp < datetime.combine(date, time(16), NY):
            continue
        book[ticker,date].append((stamp, run, op, close))
    for values in book.values():
        values.sort(key=lambda x:x[:2])
    return book

def quote(book, ticker, date, cutoff):
    for stamp, _, op, close in reversed(book.get((ticker,date), ())):
        if stamp < cutoff:
            if all(x is not None and isfinite(x) and x > 0 for x in (op, close)):
                return op, close
            return None
    return None

def summarize(values):
    wealth = peak = 1.
    drawdown = 0.
    for x in values:
        wealth *= 1 + x
        peak = max(peak, wealth)
        drawdown = min(drawdown, wealth/peak - 1)
    return dict(cumulative_pct=round(100*(wealth-1),3), max_drawdown_pct=round(100*drawdown,3))

def evaluate(book, dates, snapshot, strict=True):
    used, returns = [], defaultdict(list)
    trades = 0
    missing_signal = missing_outcome = 0
    for a,b,d in zip(dates, dates[1:], dates[2:]):
        cutoff = datetime.combine(d, time(9,25), NY)
        if cutoff >= snapshot:
            continue
        # The index is a comparator only. Its history must never affect the signal.
        prev = [[quote(book,t,x,cutoff if strict else snapshot) for x in (a,b)] for t in PANEL[:-1]]
        if any(None in pair for pair in prev):
            missing_signal += 1
            continue
        current = [quote(book,t,d,snapshot) for t in PANEL]
        if None in current:
            missing_outcome += 1
            continue
        flags = [y[1] > x[1] for x,y in prev]
        moves = [c/o-1 for o,c in current]
        net = [r-COST*(2+r) for r in moves[:-1]]
        used.append(d)
        trades += sum(flags)
        returns['signal_gross'].append(sum(r*f for r,f in zip(moves,flags))/3)
        returns['signal_net'].append(sum(r*f for r,f in zip(net,flags))/3)
        returns['basket_net'].append(sum(net)/3)
        returns['index_gross'].append(moves[-1])
        for t,r,f in zip(PANEL[:-1],net,flags):
            returns[t+'_net'].append(r*f)
    return dict(sessions=len(used), first=used[0] if used else None, last=used[-1] if used else None,
                excluded_inputs=missing_signal, excluded_outcomes=missing_outcome,
                round_trips=trades, metrics={k:summarize(v) for k,v in returns.items()})

def main():
    from collectors.benchmark import sessions
    from mdata.db import connect, years_glob
    snapshot = datetime.now(timezone.utc)
    dates = [datetime.fromisoformat(s).date() for s in sessions()]
    con,root = connect()
    if not root.startswith("r2://"):
        raise RuntimeError("Private R2 required")
    paths = years_glob(root,"prices_daily",range(2024,dates[-1].year+1))
    result = con.execute("""select ticker, try_cast(date as date), try_cast(collected_at as timestamptz),
        run_id, open, close from read_parquet(?, union_by_name=true)
        where (ticker in ('ETN','AVGO','ISRG','^GSPC') and source='prices_yahoo')
        or (ticker='^GSPC' and source='benchmark')""",[paths])
    book = versions(result.fetchall())
    con.close()
    # Aggregate diagnostic statistics only. No prices, dates of trades or orders.
    report = dict(snapshot=snapshot, expected=len(dates)-2,
                  asof_inputs=evaluate(book,dates,snapshot),
                  reconstructed=evaluate(book,dates,snapshot,False))
    print("PILOT",json.dumps(report,default=str))
    if not report["reconstructed"]["sessions"]:
        raise RuntimeError("No matched sessions")

if __name__ == "__main__":
    main()
