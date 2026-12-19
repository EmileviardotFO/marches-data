import io
import zipfile
import pytest
from collectors.bis_credit_gap import decode

def archive(rows):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("WS_CREDIT_GAP.csv","FREQ:Frequency,BORROWERS_CTY,TC_BORROWERS,TC_LENDERS,CG_DTYPE,TIME_PERIOD,OBS_VALUE,UNIT_MEASURE\n"+"\n".join(rows)+"\n")
    return buf.getvalue()

def test_decode_quarter_labels_and_missing():
    df, missing=decode(archive(["Q: Quarterly,US: United States,P,A,A,2020-Q1,-1.25,770","Q,US,P,A,A,2020-Q2,0,770","Q,US,P,A,A,2020-Q3,,770"]))
    assert df.date.tolist()==["2020-03-31","2020-06-30"]
    assert df.value.tolist()==[-1.25,0.0]
    assert set(df.series_id)=={"Q.US.P.A.A"}
    assert missing==1

@pytest.mark.parametrize("rows",[
    ["Q,US,P,A,A,2020-Q5,1,770"],
    ["Q,US,P,A,A,2020-Q1,inf,770"],
    ["M,US,P,A,A,2020-Q1,1,770"],
    ["Q,US,P,A,A,2020-Q1,1,770","Q,US,P,A,A,2020-Q1,2,770"],
    ["Q,US,P,A,A,2020-Q1,,770"],
])
def test_bad_bis_rows(rows):
    with pytest.raises(ValueError):
        decode(archive(rows))
