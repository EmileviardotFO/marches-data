"""ECB official key interest rates, current snapshots (not PIT vintages)."""
import datetime as dt
import io
import math
from urllib.parse import urlencode

import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get

BASE = "https://data-api.ecb.europa.eu/service/data/FM/"
SERIES = ("DFR", "MRR_RT", "MLFR")
DIMS = ("FREQ", "REF_AREA", "CURRENCY", "PROVIDER_FM", "INSTRUMENT_FM", "PROVIDER_FM_ID", "DATA_TYPE_FM")
PREFIX = ("D", "U2", "EUR", "4F", "KR")
COLS = ["date", "series_id", "obs_status", "unit", "unit_mult", "value"]
SCHEMA = pa.schema([(c, pa.string()) for c in COLS if c != "value"] +
                   [("value", pa.float64())] +
                   [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

def decode(data, instrument):
    if instrument not in SERIES:
        raise ValueError("Unexpected instrument")
    key = ".".join((*PREFIX, instrument, "LEV"))
    df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
    required = {"KEY", "TIME_PERIOD", "OBS_VALUE"}
    if not required <= set(df.columns) or df.empty:
        raise ValueError("Invalid ECB CSV")
    if set(df["KEY"]) != {"FM."+key}:
        raise ValueError("Unexpected ECB series key")
    dates = df["TIME_PERIOD"]
    if not dates.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        raise ValueError("Unexpected time period")
    pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    if dates.duplicated().any():
        raise ValueError("Duplicate ECB period")
    present = df["OBS_VALUE"].str.strip().ne("")
    missing = int((~present).sum())
    df = df.loc[present].copy()
    if df.empty:
        raise ValueError("No ECB observations")
    values = pd.to_numeric(df["OBS_VALUE"], errors="raise")
    if not values.map(math.isfinite).all():
        raise ValueError("Non-finite ECB rate")
    result = pd.DataFrame({"date": df["TIME_PERIOD"], "series_id": "FM."+key, "value": values.astype(float)})
    for out, src in [("obs_status","OBS_STATUS"), ("unit","UNIT"), ("unit_mult","UNIT_MULT")]:
        result[out] = df[src] if src in df.columns else None
    return result[COLS].reset_index(drop=True), missing

def collect(run, mode, args):
    if not run.store.s3:
        raise RuntimeError("Private R2 required")
    if args.limit not in (0, len(SERIES)):
        raise ValueError("Pilot requires all three series")
    # Full snapshots in both modes: small panel, capture older revisions too.
    params = {"format":"csvdata", "startPeriod":"1999-01-01"}
    attempts = 0
    frames = []
    metrics = {}
    def count():
        nonlocal attempts
        attempts += 1
        run.metrics["requests_attempted"] = attempts
    for instrument in SERIES:
        url = BASE + ".".join((*PREFIX, instrument, "LEV"))
        response = http_get(url, params=params, headers={"User-Agent":"InvestOutlook research collector/1.0"},
                            timeout=45, tries=3, on_attempt=count)
        df, missing = decode(response.content, instrument)
        metrics[instrument] = {"rows":len(df), "missing":missing, "min_date":str(df.date.min()), "max_date":str(df.date.max())}
        frames.append(run.stamp(df, url+"?"+urlencode(params), None))
    all_rows = pd.concat(frames, ignore_index=True)
    write_by_year(run, "ecb_policy_rates", all_rows, "date", schema=SCHEMA)
    reread = []
    for key in run.files:
        back = run.store.get_parquet(key)
        if back is None or back.empty or set(back.run_id) != {run.id}:
            raise RuntimeError("ECB R2 read-back mismatch")
        reread.append(back)
    order = ["series_id", "date"]
    expected = all_rows[SCHEMA.names].sort_values(order).reset_index(drop=True)
    actual = pd.concat(reread, ignore_index=True)[SCHEMA.names].sort_values(order).reset_index(drop=True)
    pd.testing.assert_frame_equal(expected, actual, check_dtype=False, check_exact=True)
    run.metrics.update(coverage_pct=100, series_observed=len(frames), series_expected=len(SERIES),
                       series_metrics=metrics, parquet_reread_rows=len(actual))
    run.state.update(last_run=run.id, last_mode=mode, series=metrics)
    run.notes.append("Source: ECB statistics; rates percent per annum, reference/effective dates not release dates; no historical PIT.")
if __name__ == "__main__":
    main("ecb_policy", collect)
