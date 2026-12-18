from datetime import datetime, timedelta, timezone
from dataclasses import replace
import pytest
from research.trading_lab.forecast_contract import Forecast, Actual, score

T = datetime(2026, 12, 18, 14, 25, tzinfo=timezone.utc)
START = T + timedelta(minutes=5)
END = T + timedelta(hours=6, minutes=35)
F = Forecast("synthetic-1", "TEST", T, T, START, END, "v1", "snapshot-1", 0.02)

def outcome(value, available=END):
    return Actual("TEST", START, END, available, "a1", value)

@pytest.mark.parametrize("value,loss,base", [(0,0.0004,0),(-0.03,0.0025,0.0009)])
def test_scores(value,loss,base):
    r = score(F,outcome(value),END)
    assert r["loss"] == pytest.approx(loss)
    assert r["baseline_loss"] == pytest.approx(base)
    assert r["actual_version"] == "a1"

def test_pending():
    assert score(F,None,END)["status"] == "pending"
    assert score(F,outcome(0,END+timedelta(days=1)),END)["status"] == "pending"

def test_temporal_and_identity_guards():
    with pytest.raises(ValueError):
        outcome(0,T)
    with pytest.raises(ValueError):
        score(F,replace(outcome(0),asset_id="OTHER"),END)
    with pytest.raises(ValueError):
        replace(F,cutoff_at=END)

    with pytest.raises(ValueError):
        replace(F, issued_at=START)
