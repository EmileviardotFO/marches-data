import io
import zipfile
import pytest
from collectors.world_bank import decode_zip
from collectors.eurostat import decode

def test_wdi_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("API_test.csv",'Data Source,World Development Indicators\nLast Updated Date,2026-12-01\n\nCountry Name,Country Code,Indicator Name,Indicator Code,2023,2024\nFrance,FRA,GDP,TEST,1.2,\nWorld,WLD,GDP,TEST,2.1,3.2\n')
        z.writestr("Metadata_Country_test.csv","metadata")
    df = decode_zip(buf.getvalue(),"TEST",2024,2024)
    assert len(df)==1
    assert df.iloc[0]["economy"]=="WLD"
    assert df.iloc[0]["value"]==3.2
    assert df.iloc[0]["date"]=="2024-01-01"
    with pytest.raises(ValueError):
        decode_zip(buf.getvalue(),"OTHER",2024,2024)

def cube():
    cats = {"freq":["M"],"unit":["PC_ACT"],"s_adj":["SA"],"sex":["T"],"age":["TOTAL"],"geo":["FR","DE"],"time":["2025-01","2025-02"]}
    return {"class":"dataset","version":"2.0","id":list(cats),
            "size":[len(v) for v in cats.values()],
            "dimension":{k:{"category":{"index":{x:i for i,x in enumerate(v)}}} for k,v in cats.items()},
            "value":{"0":7.1,"3":4.3},"status":{"3":"p"}}

def test_eurostat_sparse_order_and_flags():
    df, g, t = decode(cube())
    assert (g,t)==(2,2)
    assert df[["geo","date","value"]].values.tolist()==[["FR","2025-01-01",7.1],["DE","2025-02-01",4.3]]
    assert df.iloc[1]["observation_status"]=="p"

def test_eurostat_bad_rate():
    c=cube()
    c["value"]["0"]=101
    with pytest.raises(ValueError):
        decode(c)
