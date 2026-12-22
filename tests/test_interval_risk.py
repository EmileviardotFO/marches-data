from datetime import datetime, timedelta, timezone
from dataclasses import replace
import pytest
from research.trading_lab.forecast_contract import Forecast, Actual
from research.trading_lab.interval_risk import Interval, diagnostic, resolve

def test_equal_coverage_different_clustering():
    spaced = [0 if i%20 == 10 else 1 for i in range(200)]
    grouped = [0 if 90 <= i < 100 else 1 for i in range(200)]
    a,b = diagnostic(spaced),diagnostic(grouped)
    assert a["coverage"] == b["coverage"] == .95
    assert a["lr_uc"] == pytest.approx(b["lr_uc"])
    assert b["lr_ind"] > a["lr_ind"]
    assert b["lr_cc"] == pytest.approx(b["lr_uc"] + b["lr_ind"])

def test_no_gap_bridging():
    r = diagnostic([1,0,None,1,1])
    assert (r["n10"],r["n01"],r["n11"]) == (1,0,1)
    assert r["lr_cc"] is None

def test_degenerate():
    assert diagnostic([1]*200)["lr_ind"] is None
    assert diagnostic([])["coverage"] is None

def test_version_and_resolution():
    t = datetime(2026,12,22,tzinfo=timezone.utc)
    start,end = t+timedelta(hours=1),t+timedelta(hours=2)
    f = Forecast("f","TEST",t,t,start,end,"m","s",.01)
    i = Interval(f,-.03,.04,"i1")
    a = Actual("TEST",start,end,end,"a1",.04)
    assert resolve(i,a,t)["status"] == "pending"
    assert resolve(i,a,end)["hit"] == 1
    assert resolve(i,replace(a,value=.05,version="a2"),end)["side"] == "upper"
    assert resolve(i,a,end)["actual_version"] == "a1"
    with pytest.raises(ValueError):
        Interval(f,.05,.01,"i2")
