import pytest
from collectors.ecb_policy import decode

def csv(rows):
    return ("KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS,UNIT,UNIT_MULT\n"+"\n".join(rows)+"\n").encode()

def row(date, value, key="FM.D.U2.EUR.4F.KR.DFR.LEV"):
    return f"{key},{date},{value},A,PCPA,0"

def test_ecb_policy_negative_zero_and_missing():
    df, missing = decode(csv([row("2020-01-01","-0.5"),row("2020-01-02","0"),row("2020-01-03","")]),"DFR")
    assert df.value.tolist() == [-0.5, 0.0]
    assert missing == 1
    assert df.unit.tolist() == ["PCPA", "PCPA"]

@pytest.mark.parametrize("rows", [
    [row("2020-01-01","1"),row("2020-01-01","2")],
    [row("2020-02-31","1")],
    [row("2020-01-01","inf")],
    [row("2020-01-01","1","FM.D.U2.EUR.4F.KR.MLFR.LEV")],
    [row("2020-01-01","")],
])
def test_ecb_policy_rejects_bad_data(rows):
    with pytest.raises(ValueError):
        decode(csv(rows),"DFR")
