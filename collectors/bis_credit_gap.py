"""BIS WS_CREDIT_GAP quarterly snapshots. Not historical vintages."""
import hashlib
import io
import math
import zipfile
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get, now_utc

URL = "https://data.bis.org/static/bulk/WS_CREDIT_GAP_csv_flat.zip"
DIMS = ("FREQ", "BORROWERS_CTY", "TC_BORROWERS", "TC_LENDERS", "CG_DTYPE")
PANEL = {"US", "DE", "JP", "GB", "FR"}
MAX_BYTES = 20 * 1024 * 1024
ATTRS = ("UNIT_MEASURE", "UNIT_MULT", "OBS_STATUS", "OBS_CONF", "OBS_PRE_BREAK", "TITLE_TS")
TEXT = ["date", "period", "series_id", "economy", "kind", "archive_sha256", *[x.lower() for x in ATTRS]]
SCHEMA = pa.schema([(x, pa.string()) for x in TEXT + ["source","source_url","published_at","collected_at","run_id"]] + [("value",pa.float64())])

def decode(data):
    if len(data) > MAX_BYTES:
        raise ValueError("BIS archive exceeds limit")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = [x for x in z.infolist() if not x.is_dir() and x.filename.lower().endswith(".csv")]
        if len(members) != 1 or members[0].file_size > MAX_BYTES:
            raise ValueError("Unexpected BIS archive structure")
        with z.open(members[0]) as f:
            df = pd.read_csv(f, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [x.split(":",1)[0].strip().upper() for x in df.columns]
    if df.columns.duplicated().any() or not set((*DIMS,"TIME_PERIOD","OBS_VALUE")) <= set(df.columns) or df.empty:
        raise ValueError("Unexpected BIS CSV schema")
    def codes(col):
        return df[col].str.split(":",n=1).str[0].str.strip()
    dim = pd.DataFrame({x:codes(x) for x in DIMS})
    if not dim["FREQ"].eq("Q").all() or not dim["TC_BORROWERS"].eq("P").all() or not dim["TC_LENDERS"].eq("A").all():
        raise ValueError("Unexpected BIS dimensions")
    if (dim == "").any().any():
        raise ValueError("Missing BIS dimension")
    period = df["TIME_PERIOD"].str.strip()
    if not period.str.fullmatch(r"\d{4}-Q[1-4]").all():
        raise ValueError("Unexpected BIS quarterly period")
    keys = dim.agg(".".join, axis=1)
    if pd.DataFrame({"key":keys,"period":period}).duplicated().any():
        raise ValueError("Duplicate BIS observation")
    present = df["OBS_VALUE"].str.strip().ne("")
    missing = int((~present).sum())
    values = pd.to_numeric(df.loc[present,"OBS_VALUE"], errors="raise")
    if values.empty or not values.map(math.isfinite).all():
        raise ValueError("Empty or non-finite BIS observations")
    periods = period[present]
    dates = pd.PeriodIndex(periods.str.replace("-","",regex=False),freq="Q").end_time.strftime("%Y-%m-%d")
    out = pd.DataFrame({"date":dates,"period":periods,"series_id":keys[present],"economy":dim.loc[present,"BORROWERS_CTY"],
                        "kind":dim.loc[present,"CG_DTYPE"],"value":values.astype(float),"archive_sha256":hashlib.sha256(data).hexdigest()})
    for x in ATTRS:
        out[x.lower()] = df.loc[present,x] if x in df else ""
    return out.reset_index(drop=True), missing

def collect(run, mode, args):
    if not run.store.s3:
        raise RuntimeError("Private R2 required")
    if args.limit:
        raise ValueError("BIS pilot requires full snapshot")
    def count():
        run.metrics["requests_attempted"] = run.metrics.get("requests_attempted",0)+1
    response = http_get(URL,headers={"User-Agent":"InvestOutlook research collector/1.0"},timeout=45,tries=3,on_attempt=count)
    df, missing = decode(response.content)
    counts = df.groupby("economy").kind.nunique()
    matched = sum(int(counts.get(c,0)) >= 3 for c in PANEL)
    run.metrics.update(coverage_pct=100*matched/len(PANEL),panel_expected=len(PANEL),panel_complete=matched,
                       economies=int(df.economy.nunique()),series=int(df.series_id.nunique()),missing=missing,
                       archive_bytes=len(response.content), min_date=str(df.date.min()),max_date=str(df.date.max()))
    if matched != len(PANEL) or "Q.US.P.A.A" not in set(df.series_id):
        raise ValueError("BIS pilot coverage incomplete")
    stamped = run.stamp(df,URL,None)
    write_by_year(run,"bis_credit_gap",stamped,"date",schema=SCHEMA)
    reread = []
    for key in run.files:
        back = run.store.get_parquet(key)
        if back is None or back.empty or set(back.run_id) != {run.id}:
            raise RuntimeError("BIS R2 read-back mismatch")
        reread.append(back)
    order = ["series_id","period"]
    expected = stamped[SCHEMA.names].sort_values(order).reset_index(drop=True)
    actual = pd.concat(reread,ignore_index=True)[SCHEMA.names].sort_values(order).reset_index(drop=True)
    try:
        pd.testing.assert_frame_equal(expected,actual,check_dtype=False,check_exact=True)
    except AssertionError:
        raise RuntimeError("BIS R2 content mismatch") from None
    run.metrics.update(parquet_reread_rows=len(actual),verified_at=now_utc().isoformat())
    run.state.update(last_run=run.id,last_mode=mode,archive_sha256=df.archive_sha256.iloc[0])
    run.notes.append("Source: Bank for International Settlements, WS_CREDIT_GAP; quarterly reference dates, not release dates; not historical PIT.")
if __name__ == "__main__":
    main("bis_credit_gap",collect)
