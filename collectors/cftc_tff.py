"""CFTC TFF futures-only, selected contract snapshot; not historical vintages."""
import datetime as dt
import hashlib
import re
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get, now_utc

URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
CODE = "13874A"
DATE = "report_date_as_yyyy_mm_dd"
NUM = ("open_interest_all","asset_mgr_positions_long","asset_mgr_positions_short",
       "lev_money_positions_long","lev_money_positions_short")
FIELDS = ("cftc_contract_market_code","market_and_exchange_names",DATE,*NUM)
TEXT = ["date","contract_code","market_name","report_scope","response_sha256"]
SCHEMA = pa.schema([(x,pa.string()) for x in TEXT + ["source","source_url","published_at","collected_at","run_id"]]
                   + [(x,pa.int64()) for x in NUM])

def decode(payload, digest):
    if not isinstance(payload,list) or not payload:
        raise ValueError("Empty or invalid TFF response")
    rows = []
    for item in payload:
        if not isinstance(item,dict) or not set(FIELDS) <= item.keys():
            raise ValueError("Missing TFF fields")
        if item[FIELDS[0]] != CODE or not item[FIELDS[1]]:
            raise ValueError("Wrong contract or missing label")
        date = dt.datetime.fromisoformat(item[DATE]).date().isoformat()
        if date > dt.date.today().isoformat():
            raise ValueError("Future position date")
        row = dict(date=date,contract_code=CODE,market_name=item[FIELDS[1]],
                   report_scope="TFF_FUTURES_ONLY",response_sha256=digest)
        for k in NUM:
            value = str(item[k])
            if not re.fullmatch(r"[0-9]+",value):
                raise ValueError("Non-integer or missing position")
            row[k] = int(value)
        if any(row[k]>row[NUM[0]] for k in NUM[1:]):
            raise ValueError("Position exceeds open interest")
        rows.append(row)
    df = pd.DataFrame(rows)
    if df.duplicated(["contract_code","date","report_scope"]).any():
        raise ValueError("Duplicate position date")
    return df.sort_values("date").reset_index(drop=True)

def collect(run, mode, args):
    if not run.store.s3 or args.limit:
        raise RuntimeError("Private R2 and complete pilot required")
    where = f"cftc_contract_market_code='{CODE}'"
    def count():
        run.metrics["requests_attempted"] = run.metrics.get("requests_attempted",0)+1
    def get(params):
        return http_get(URL,params=params,headers={"User-Agent":"InvestOutlook research collector/1.0"},tries=3,timeout=45,on_attempt=count)
    n = int(get({"$select":"count(*) as n","$where":where}).json()[0]["n"])
    if not 500 <= n < 5000:
        raise ValueError("Unexpected count; pagination or coverage review required")
    response = get({"$select":",".join(FIELDS),"$where":where,"$order":DATE,"$limit":5000})
    df = decode(response.json(),hashlib.sha256(response.content).hexdigest())
    if len(df)!=n:
        raise ValueError("Incomplete or changed provider snapshot")
    if df.date.min() > "2010-12-31" or (dt.date.today()-dt.date.fromisoformat(df.date.max())).days > 21:
        raise ValueError("Historical or recent coverage incomplete")
    stamped = run.stamp(df,response.url,None)
    write_by_year(run,"cftc_tff",stamped,"date",schema=SCHEMA)
    reread = []
    for key in run.files:
        back = run.store.get_parquet(key)
        if back is None or back.empty or set(back.run_id)!={run.id}:
            raise RuntimeError("R2 read-back mismatch")
        reread.append(back)
    actual = pd.concat(reread,ignore_index=True)[SCHEMA.names].sort_values("date").reset_index(drop=True)
    expected = stamped[SCHEMA.names].sort_values("date").reset_index(drop=True)
    try:
        pd.testing.assert_frame_equal(expected,actual,check_dtype=False,check_exact=True)
    except AssertionError:
        raise RuntimeError("R2 content mismatch") from None
    run.metrics.update(coverage_pct=100,provider_rows=n,panel_expected=1,panel_complete=1,
                       parquet_reread_rows=len(actual),min_date=df.date.min(),max_date=df.date.max(),
                       response_bytes=len(response.content),verified_at=now_utc().isoformat())
    run.state.update(last_mode=mode,last_run=run.id,response_sha256=df.response_sha256.iloc[0])
    run.notes.append("CFTC TFF futures-only, single contract; position date is not release date; snapshot not PIT.")
if __name__=="__main__":
    main("cftc_tff",collect)
