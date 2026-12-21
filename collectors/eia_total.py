"""EIA Total Energy monthly pilot, current snapshots, not historical vintages."""
import datetime as dt
import hashlib
import io
import json
import math
import re
import zipfile
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get, now_utc

URL = "https://www.eia.gov/opendata/bulk/TOTAL.zip"
SERIES = ("TOTAL.TETCBUS.M", "TOTAL.TEPRBUS.M")
MAX_ZIP = 16 * 1024**2
MAX_TEXT = 128 * 1024**2
TEXT = ["date", "series_id", "series_name", "units", "provider_updated", "archive_sha256"]
SCHEMA = pa.schema([(k, pa.string()) for k in TEXT + ["source","source_url","published_at","collected_at","run_id"]] + [("value",pa.float64())])

def decode(blob):
    if len(blob)>MAX_ZIP:
        raise ValueError("ZIP budget exceeded")
    digest=hashlib.sha256(blob).hexdigest()
    rows=[]
    seen=set()
    missing=0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members=[i for i in z.infolist() if not i.is_dir()]
        if len(members)!=1 or not members[0].filename.lower().endswith(".txt") or members[0].file_size>MAX_TEXT:
            raise ValueError("Unexpected archive layout or size")
        with z.open(members[0]) as stream:
            for line in stream:
                item=json.loads(line)
                sid=item.get("series_id")
                if sid not in SERIES:
                    continue
                if sid in seen or item.get("f")!="M" or not item.get("units") or not item.get("name"):
                    raise ValueError("Invalid or duplicated monthly series")
                seen.add(sid)
                dates=set()
                for period,value in item["data"]:
                    if not isinstance(period,str) or not re.fullmatch(r"[0-9]{6}",period) or period in dates:
                        raise ValueError("Invalid or duplicated period")
                    dates.add(period)
                    date=dt.datetime.strptime(period,"%Y%m").date().isoformat()
                    if date>dt.date.today().isoformat():
                        raise ValueError("Future period")
                    if value is None or value in ("","NA","--","Not Available"):
                        missing+=1
                        continue
                    if isinstance(value,bool):
                        raise ValueError("Boolean observation")
                    v=float(value)
                    if not math.isfinite(v):
                        raise ValueError("Non-finite observation")
                    rows.append(dict(date=date,series_id=sid,series_name=item["name"],units=item["units"],
                                     provider_updated=str(item.get("updated") or ""),archive_sha256=digest,value=v))
    if seen!=set(SERIES) or not rows or set(r["series_id"] for r in rows)!=set(SERIES):
        raise ValueError("Incomplete panel")
    return pd.DataFrame(rows).sort_values(["series_id","date"]).reset_index(drop=True), missing

def collect(run,mode,args):
    if not run.store.s3 or args.limit:
        raise RuntimeError("Private R2 and complete pilot required")
    def count():
        run.metrics["requests_attempted"]=run.metrics.get("requests_attempted",0)+1
    buf=bytearray()
    with http_get(URL,headers={"User-Agent":"InvestOutlook research collector/1.0"},tries=2,timeout=60,stream=True,on_attempt=count) as response:
        for chunk in response.iter_content(chunk_size=65536):
            if len(buf)+len(chunk)>MAX_ZIP:
                raise ValueError("Download budget exceeded")
            buf.extend(chunk)
    run.metrics["archive_bytes"]=len(buf)
    df,missing=decode(bytes(buf))
    for sid,part in df.groupby("series_id"):
        if len(part)<500 or part.date.min()>"1980-01-01" or (dt.date.today()-dt.date.fromisoformat(part.date.max())).days>180:
            raise ValueError("Series history or freshness below pilot threshold")
    stamped=run.stamp(df,URL,None)
    write_by_year(run,"eia_total_monthly",stamped,"date",schema=SCHEMA)
    reread=[]
    for key in run.files:
        back=run.store.get_parquet(key)
        if back is None or back.empty or set(back.run_id)!={run.id}:
            raise RuntimeError("R2 read-back mismatch")
        reread.append(back)
    sort=["series_id","date"]
    actual=pd.concat(reread,ignore_index=True)[SCHEMA.names].sort_values(sort).reset_index(drop=True)
    expected=stamped[SCHEMA.names].sort_values(sort).reset_index(drop=True)
    try:
        pd.testing.assert_frame_equal(expected,actual,check_dtype=False,check_exact=True)
    except AssertionError:
        raise RuntimeError("R2 content mismatch") from None
    run.metrics.update(coverage_pct=100,series_expected=len(SERIES),series_complete=len(SERIES),
                       missing=missing,parquet_reread_rows=len(actual),min_date=df.date.min(),
                       max_date=df.date.max(),verified_at=now_utc().isoformat())
    run.state.update(last_mode=mode,last_run=run.id,archive_sha256=df.archive_sha256.iloc[0])
    run.notes.append("Source: U.S. Energy Information Administration, Total Energy; provider update retained; historical release dates unknown; not PIT.")
if __name__=="__main__":
    main("eia_total",collect)
