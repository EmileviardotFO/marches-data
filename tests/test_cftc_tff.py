import pytest
from collectors.cftc_tff import decode, CODE, DATE, NUM

def row():
    return {"cftc_contract_market_code":CODE,"market_and_exchange_names":"synthetic",DATE:"2020-01-07T00:00:00",**{k:"10" if k==NUM[0] else "2" for k in NUM}}

def test_tff_valid():
    x=decode([row()],"hash")
    assert x.date.iloc[0]=="2020-01-07" and x.report_scope.iloc[0]=="TFF_FUTURES_ONLY"
    assert x[NUM[1]].iloc[0]==2

@pytest.mark.parametrize("change", [{"cftc_contract_market_code":"other"},{NUM[1]:"2.5"},{NUM[1]:"11"},{NUM[1]:None}])
def test_tff_invalid(change):
    with pytest.raises(ValueError):
        decode([{**row(),**change}],"hash")

def test_tff_duplicates():
    with pytest.raises(ValueError):
        decode([row(),row()],"hash")
