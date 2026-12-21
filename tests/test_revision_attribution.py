from datetime import datetime, timezone
from dataclasses import replace
import pytest
from research.trading_lab.forecast_contract import Forecast
from research.trading_lab.revision_attribution import CrossEvaluation, attribute

def t(h):
    return datetime(2026,1,5,h,tzinfo=timezone.utc)

def inputs():
    old=Forecast("a","asset",t(8),t(7),t(14),t(21),"m0","d0",.01)
    new=replace(old,forecast_id="b",issued_at=t(9),cutoff_at=t(8),model_version="m1",input_snapshot_id="d1",prediction=.04)
    return old,new,CrossEvaluation("d1","m0",.02,t(10)),CrossEvaluation("d0","m1",.015,t(10))

def test_interaction():
    a,b,d,m=inputs()
    out=attribute(a,b,d,m,t(10))
    assert out["data"]==pytest.approx(.0175) and out["model"]==pytest.approx(.0125)
    assert out["closure"]==pytest.approx(0)

def test_missing():
    a,b,d,m=inputs()
    assert attribute(a,b,None,m,t(10))["status"]=="cross_unavailable"

def test_unchanged_model():
    a,b,d,m=inputs()
    b=replace(b,model_version="m0")
    out=attribute(a,b,replace(d,value=.04),replace(m,model_version="m0",value=.01),t(10))
    assert out["model"]==0 and out["data"]==pytest.approx(.03)

def test_wrong_cross():
    a,b,d,m=inputs()
    with pytest.raises(ValueError):
        attribute(a,b,replace(d,data_id="wrong"),m,t(10))

def test_future_cross():
    a,b,d,m=inputs()
    with pytest.raises(ValueError):
        attribute(a,b,replace(d,evaluated_at=t(11)),m,t(10))

def test_target_change():
    a,b,d,m=inputs()
    with pytest.raises(ValueError):
        attribute(a,replace(b,asset_id="other"),d,m,t(10))
