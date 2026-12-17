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

def test_wdi_api():
    from collectors.world_bank import decode_api
    meta = dict(page=1, pages=1, sourceid="2", total=1)
    r = dict(date="2024", indicator={"id":"TEST"}, countryiso3code="",
             country={"id":"XD", "value":"High income"}, value=0)
    def parse(m, rows):
        return decode_api([m, rows], "TEST", 1960, 2026)
    assert parse(meta,[r]).iloc[0]["economy"] == "HIC"
    for m, rows in [(dict(meta,pages=2),[r]), (dict(meta,total=2),[r,r]),
                    (meta,[dict(r,value=float("inf"))]),(meta,[dict(r,date="2027")])]:
        with pytest.raises(ValueError):
            parse(m,rows)

def test_benchmark_sessions():
    from collectors.benchmark import validate
    import pandas as pd
    df = pd.DataFrame([dict(date="2025-01-02", ticker="^GSPC", open=1, close=2, adj_close=2)])
    validate(df, ["2025-01-02"])
    with pytest.raises(ValueError):
        validate(df, ["2025-01-03"])
    with pytest.raises(ValueError):
        validate(pd.concat([df,df]), ["2025-01-02"])
    with pytest.raises(ValueError):
        validate(df.assign(close=0), ["2025-01-02"])

def test_resume_rechecks_every_partition():
    import datetime as dt
    from types import SimpleNamespace
    from collectors.world_bank import SERIES, resume
    import pandas as pd
    rid = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT010101-a")
    sid = SERIES[0]
    state = dict(last_run=rid,last_verified={sid:dict(rows=1,mode="backfill",run_id=rid)})
    store = SimpleNamespace(list=lambda _: [(f"x/{rid}-{sid}.parquet",10)],
                            get_parquet=lambda _: pd.DataFrame([dict(run_id=rid,series_id=sid)]))
    run = SimpleNamespace(state=state,store=store)
    assert resume(run,"backfill")=={sid:1}
    assert resume(run,"incremental")=={}
    state["last_verified"][sid]["rows"]=2
    assert resume(run,"backfill")=={}

def test_wdi_intervals(monkeypatch):
    from collectors import world_bank as wb
    from types import SimpleNamespace
    sid = 'NE.IMP.GNFS.ZS'
    intervals = []
    def fake(url, params, **kwargs):
        intervals.append(params["date"])
        row = dict(date=params["date"][:4], countryiso3code="FRA", country={"value":"France"},
                   indicator={"id":sid},value=1)
        meta = dict(page=1,pages=1,total=1,sourceid=2,lastupdated="2026-12-16")
        return SimpleNamespace(json=lambda:[meta,[row]],request=SimpleNamespace(url=params["date"]))
    monkeypatch.setattr(wb,"http_get",fake)
    df = wb.fetch_api("test",sid,1960,2026,None)
    assert intervals == ["1960:1979","1980:1999","2000:2019","2020:2026"]
    assert list(df.source_url)==intervals
