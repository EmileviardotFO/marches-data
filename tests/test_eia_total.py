import io
import json
import zipfile
import pytest
from collectors.eia_total import decode, SERIES

def item(sid):
    return {"series_id":sid,"f":"M","name":"synthetic","units":"Btu","updated":"2020-03-01","data":[["202001",1],["202002",None]]}
def archive(items):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        z.writestr("TOTAL.txt","\n".join(json.dumps(i) for i in items))
    return b.getvalue()
def test_panel():
    df,missing=decode(archive([item(s) for s in SERIES]))
    assert len(df)==2 and missing==2 and set(df.date)=={"2020-01-01"}
@pytest.mark.parametrize("change",[{"f":"A"},{"units":""},{"data":[["202013",1]]},{"data":[["202001",1],["202001",2]]},{"data":[["202001","NaN"]]},{"data":[["202001",True]]}])
def test_bad_row(change):
    with pytest.raises(ValueError):
        decode(archive([{**item(SERIES[0]),**change},item(SERIES[1])]))
def test_missing_series():
    with pytest.raises(ValueError):
        decode(archive([item(SERIES[0])]))
def test_duplicate_series():
    with pytest.raises(ValueError):
        decode(archive([item(s) for s in (*SERIES,SERIES[0])]))
