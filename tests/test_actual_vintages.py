from datetime import datetime, timezone
from dataclasses import replace
import pytest
from research.trading_lab.forecast_contract import Forecast, Actual
from research.trading_lab.actual_vintages import VerifiedActual, resolve

def t(h,m=0):
    return datetime(2026,12,18,h,m,tzinfo=timezone.utc)

def forecast():
    return Forecast("f1","A",t(14),t(13),t(15),t(21),"m1","inputs1",0.02)

def versions():
    return [VerifiedActual(Actual("A",t(15),t(21),t(21,5),"v1",0.03),"proof1",t(21,10)),
            VerifiedActual(Actual("A",t(15),t(21),t(21,45),"v2",-0.01),"proof2",t(22))]

def test_pending_until_exact_version_is_proved():
    assert resolve(forecast(),versions(),t(21,5))["status"]=="pending"

def test_replay_and_corrected_score():
    f=forecast(); v=versions()
    initial=resolve(f,v,t(21,20),"as_of_latest")
    corrected=resolve(f,v,t(22,10),"as_of_latest")
    frozen=resolve(f,v,t(22,10))
    assert initial["actual_version"]=="v1" and initial["loss"]==pytest.approx(.0001)
    assert corrected["actual_version"]=="v2" and corrected["loss"]==pytest.approx(.0009)
    assert corrected["baseline_loss"]==pytest.approx(.0001)
    assert frozen["actual_version"]=="v1" and frozen["evidence_id"]=="proof1"
    assert resolve(f,list(reversed(v)),t(21,20),"as_of_latest")==initial

def test_concurrent_versions_ambiguous():
    a,b=versions()
    b=replace(b,verified_at=a.verified_at,actual=replace(b.actual,available_at=a.actual.available_at))
    assert resolve(forecast(),[a,b],t(22))["status"]=="ambiguous"

def test_conflicting_version_rejected():
    a,_=versions()
    b=replace(a,actual=replace(a.actual,value=.04))
    with pytest.raises(ValueError):
        resolve(forecast(),[a,b],t(22))

def test_repeated_proof_uses_first():
    a,_=versions()
    b=replace(a,verified_at=t(22),evidence_id="later")
    assert resolve(forecast(),[b,a],t(22),"as_of_latest")["evidence_id"]=="proof1"

def test_wrong_target_rejected():
    a,_=versions()
    a=replace(a,actual=replace(a.actual,asset_id="B"))
    with pytest.raises(ValueError):
        resolve(forecast(),[a],t(22))


def test_late_old_proof_is_not_latest_publication():
    a,b=versions()
    a=replace(a,verified_at=t(22,5),revision_published_at=t(21,5))
    b=replace(b,revision_published_at=t(21,45))
    assert resolve(forecast(),[a,b],t(22,10),"as_of_latest")["actual_version"]=="v1"
    assert resolve(forecast(),[a,b],t(22,10),"as_of_latest_published")["actual_version"]=="v2"
    assert resolve(forecast(),[a,b],t(22,1),"as_of_latest_published")["actual_version"]=="v2"

def test_publication_unknown_fails_closed():
    assert resolve(forecast(),versions(),t(22,10),"as_of_latest_published")["status"]=="publication_unknown"

def test_same_publication_is_ambiguous():
    a,b=versions()
    a=replace(a,revision_published_at=t(21,5))
    b=replace(b,revision_published_at=t(21,5))
    assert resolve(forecast(),[a,b],t(22,10),"as_of_latest_published")["status"]=="ambiguous"

def test_publication_after_receipt_rejected():
    a,_=versions()
    with pytest.raises(ValueError):
        replace(a,revision_published_at=t(22))
