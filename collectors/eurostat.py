"""Eurostat monthly unemployment pilot; current snapshots, not historical vintages."""
import datetime as dt
import math
import re
from urllib.parse import urlencode
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
DATASET = "une_rt_m"
FILTERS = {"freq":"M", "unit":"PC_ACT", "s_adj":"SA", "sex":"T", "age":"TOTAL"}

def categories(dim):
    idx = dim["category"]["index"]
    if isinstance(idx, list):
        return idx
    if sorted(idx.values()) != list(range(len(idx))):
        raise ValueError("Invalid category index")
    return sorted(idx, key=idx.get)

def decode(payload):
    if payload.get("class") != "dataset" or payload.get("version") != "2.0":
        raise ValueError("Not a JSON-stat 2.0 dataset")
    ids, sizes = payload["id"], payload["size"]
    if len(ids) != len(sizes) or set(ids) != set(FILTERS) | {"geo","time"}:
        raise ValueError("Unexpected dimension contract")
    axes = [categories(payload["dimension"][i]) for i in ids]
    if [len(a) for a in axes] != sizes or math.prod(sizes) > 100_000:
        raise ValueError("Invalid or oversized cube")
    for key, value in FILTERS.items():
        if axes[ids.index(key)] != [value]:
            raise ValueError("Unexpected filter dimension")
    raw = payload["value"]
    items = raw.items() if isinstance(raw,dict) else enumerate(raw)
    status = payload.get("status", {})
    rows = []
    for index, value in items:
        if value is None:
            continue
        i = int(index)
        if i < 0 or i >= math.prod(sizes):
            raise ValueError("Invalid flat index")
        coords = {}
        for name, axis in reversed(list(zip(ids,axes))):
            i, j = divmod(i, len(axis))
            coords[name] = axis[j]
        v = float(value)
        if not math.isfinite(v) or not 0 <= v <= 100:
            raise ValueError("Invalid unemployment rate")
        period = coords.pop("time")
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
            raise ValueError("Invalid monthly period")
        flag = (status.get(str(index),"") if isinstance(status,dict) else
                status[int(index)] if isinstance(status,list) and int(index)<len(status) else
                status if isinstance(status,str) else "")
        rows.append(dict(coords, date=period+"-01", value=v, dataset=DATASET,
                         observation_status=flag or "", dataset_updated=payload.get("updated")))
    df = pd.DataFrame(rows)
    if df.empty or df.duplicated(["geo","date"]).any():
        raise ValueError("Empty or duplicate observations")
    return df, len(axes[ids.index("geo")]), len(axes[ids.index("time")])

def collect(run, mode, args):
    if not run.store.s3:
        raise RuntimeError("Private R2 required")
    params = dict(FILTERS, lang="EN")
    if mode == "incremental":
        params["sinceTimePeriod"] = str(dt.date.today().year-3)+"-01"
    url = BASE+DATASET
    attempts = 0
    def count():
        nonlocal attempts
        attempts += 1
        run.metrics["requests_attempted"] = attempts
    response = http_get(url,params=params,timeout=60,tries=3,on_attempt=count)
    df, geos, periods = decode(response.json())
    df = run.stamp(df,url+"?"+urlencode(params),None)
    schema = pa.schema([(c,pa.string()) for c in ["date","dataset","geo","freq","unit","s_adj","sex","age","observation_status","dataset_updated","source","source_url","published_at","collected_at","run_id"]]+[("value",pa.float64())])
    write_by_year(run,"eurostat_unemployment",df,"date",schema=schema)
    n = 0
    for key in run.files:
        back = run.store.get_parquet(key)
        if back is None or back.empty or set(back["run_id"]) != {run.id}:
            raise RuntimeError("Eurostat R2 read-back mismatch")
        n += len(back)
    if n != len(df):
        raise RuntimeError("Eurostat R2 row count mismatch")
    run.metrics.update(coverage_pct=100, geo_observed=int(df.geo.nunique()), geo_in_response=geos,
                       periods_in_response=periods, nonnull_pct=round(100*n/(geos*periods),2),
                       parquet_reread_rows=n, obs_min_date=str(df.date.min()))
    run.state.update(last_run=run.id,last_mode=mode,dataset_updated=str(df.dataset_updated.iloc[0]))
    run.notes.append("Unemployment monthly SA total; country and aggregate codes; null historical publication dates, no historical PIT.")

if __name__ == "__main__":
    main("eurostat",collect)
