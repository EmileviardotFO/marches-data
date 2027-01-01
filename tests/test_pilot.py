from datetime import datetime, date, timezone
from research.trading_lab.pilot import evaluate, versions, PANEL, quote

D = [date(2026,12,d) for d in [7,8,9]]
def at(day,hour=22):
    return datetime(2026,12,day,hour,tzinfo=timezone.utc)

def sample():
    return [(t,d,at(d.day),"a",100.,c) for t in PANEL for d,c in zip(D,[99.,100.,101.])]

def test_no_lookahead():
    book = versions(sample()+[(PANEL[0],D[1],at(9,15),"b",100.,90.)])
    real = evaluate(book,D,at(10))
    assert real["round_trips"] == 3
    assert real["metrics"]["signal_net"]["cumulative_pct"] == .9
    assert evaluate(book,D,at(10),False)["round_trips"] == 2
    assert quote(book,PANEL[0],D[1],at(9,15))[1] == 100.

def test_missing_snapshot():
    rows = sample()
    for bad in [None,at(7,16),at(9,15)]:
        book = versions([(PANEL[0],D[0],bad,"b",100.,99.)]+rows[1:])
        assert evaluate(book,D,at(10))["sessions"] == 0
    assert evaluate(versions(rows[:-1]),D,at(10))["excluded_outcomes"] == 1
