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


@pytest.mark.parametrize("lo,hi,y,expected,lower_penalty,upper_penalty", [
    (-.02,.02,.01,.04,0,0),
    (-.02,.02,.03,.44,0,.4),
    (-.02,.02,-.03,.44,.4,0),
    (-.05,.05,.03,.10,0,0),
    (-.02,.02,.02,.04,0,0),
])
def test_interval_score_components(lo,hi,y,expected,lower_penalty,upper_penalty):
    t = datetime(2026,12,23,tzinfo=timezone.utc)
    start,end = t+timedelta(hours=1),t+timedelta(hours=2)
    f = Forecast("f","TEST",t,t,start,end,"m","s",.01)
    i = Interval(f,lo,hi,"i1")
    a = Actual("TEST",start,end,end,"a1",y)
    r = resolve(i,a,end)
    assert r["interval_loss"] == pytest.approx(expected)
    assert r["lower_penalty"] == pytest.approx(lower_penalty)
    assert r["upper_penalty"] == pytest.approx(upper_penalty)
    assert r["interval_loss_id"] == "central_95_interval_score_v1"
    assert r["interval_alpha"] == .05
    assert "interval_loss" not in resolve(i,a,t)
    assert "interval_loss" not in resolve(i,None,end)
    corrected = replace(a,value=hi,version="a2",available_at=end+timedelta(days=1))
    assert "interval_loss" not in resolve(i,corrected,end)
    assert resolve(i,corrected,corrected.available_at)["interval_loss"] == pytest.approx(hi-lo)
    assert resolve(i,a,end) == r

def test_interval_nonfinite_penalty():
    t = datetime(2026,12,23,tzinfo=timezone.utc)
    start,end = t+timedelta(hours=1),t+timedelta(hours=2)
    f = Forecast("f","TEST",t,t,start,end,"m","s",0)
    i = Interval(f,1e308,1e308,"i1")
    a = Actual("TEST",start,end,end,"a1",0)
    with pytest.raises(ValueError,match="Non-finite interval score"):
        resolve(i,a,end)
