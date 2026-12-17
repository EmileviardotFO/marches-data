"""World Bank WDI bulk snapshots, not historical vintages. Attribution required."""
import csv
import datetime as dt
import io
import re
import zipfile
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get, log

BASE = "https://api.worldbank.org/v2/country/all/indicator/"
SERIES = ["NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "NE.GDI.TOTL.ZS",
          "NE.EXP.GNFS.ZS", "NE.IMP.GNFS.ZS", "FS.AST.PRVT.GD.ZS"]

def decode_zip(content, sid, start, end):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")
                 and not n.rsplit("/", 1)[-1].lower().startswith("metadata")]
        if len(names) != 1 or z.getinfo(names[0]).file_size > 30_000_000:
            raise ValueError("Unexpected WDI archive")
        data = z.read(names[0]).decode("utf-8-sig")
    lines = data.splitlines(keepends=True)
    header = next(i for i, line in enumerate(lines)
                  if next(csv.reader([line]), [])[:4] ==
                  ["Country Name", "Country Code", "Indicator Name", "Indicator Code"])
    updated = None
    for line in lines[:header]:
        row = next(csv.reader([line]), [])
        if len(row) > 1 and row[0] == "Last Updated Date":
            updated = row[1] or None
    df = pd.read_csv(io.StringIO("".join(lines[header:])), dtype=str)
    if set(df["Indicator Code"].dropna()) != {sid} or df["Country Code"].isna().any():
        raise ValueError("Unexpected indicator or economy identifier")
    years = [y for y in df.columns if re.fullmatch(r"\d{4}", y) and start <= int(y) <= end]
    if not years:
        raise ValueError("No matching WDI years")
    out = df.melt(id_vars=["Country Name", "Country Code"], value_vars=years,
                  var_name="year", value_name="value").dropna(subset=["value"])
    out["value"] = pd.to_numeric(out["value"], errors="raise")
    if out.empty or not out["value"].map(__import__("math").isfinite).all():
        raise ValueError("Empty or nonfinite observations")
    out = out.rename(columns={"Country Name":"economy_name", "Country Code":"economy"})
    out["date"] = out.pop("year") + "-01-01"
    out["series_id"] = sid
    out["observation_status"] = ""  # bulk CSV has no per-cell flags
    out["dataset_updated"] = updated
    if out.duplicated(["economy","series_id","date"]).any():
        raise ValueError("Duplicate observations")
    return out

def decode_api(payload, sid, start, end):
    meta, rows = payload
    if (str(meta["sourceid"]) != "2" or int(meta["page"]) != 1
            or int(meta["pages"]) != 1 or len(rows) != int(meta["total"])):
        raise ValueError("Incomplete WDI response")
    groups = {"XD":"HIC", "XM":"LIC", "XN":"LMC", "XY":"INX", "XT":"UMC"}
    data = []
    for r in rows:
        year = int(r["date"])
        if r["indicator"]["id"] != sid or not start <= year <= end:
            raise ValueError("Unexpected series or year")
        if r["value"] is None:
            continue
        code = r["countryiso3code"] or groups.get(r["country"]["id"])
        if not code or not __import__("math").isfinite(r["value"]):
            raise ValueError("Unknown economy or nonfinite WDI value")
        data.append(dict(date=f"{year}-01-01", economy=code, economy_name=r["country"]["value"],
                         series_id=sid, value=float(r["value"]), observation_status=r.get("obs_status") or "",
                         dataset_updated=meta.get("lastupdated")))
    df = pd.DataFrame(data)
    if df.empty or df.duplicated(["economy", "date"]).any():
        raise ValueError("Empty or duplicate WDI data")
    return df

def collect(run, mode, args):
    if not run.store.s3:
        raise RuntimeError("Private R2 required")
    end = dt.date.today().year
    start = 1960 if mode == "backfill" else end - 10
    selected = SERIES[:args.limit] if args.limit else SERIES
    schema = pa.schema([(c, pa.string()) for c in ["date","economy","economy_name","series_id","observation_status","dataset_updated","source","source_url","published_at","collected_at","run_id"]]+[("value",pa.float64())])
    done, failed = [], []
    calls = 0
    def attempt():
        nonlocal calls
        calls += 1
    for sid in selected:
        url = BASE + sid
        params = dict(source=2, downloadformat="csv", dataformat="table")
        try:
            try:
                query = dict(format="json", date=f"{start}:{end}", per_page=20000, source=2)
                r = http_get(url, params=query, timeout=50, tries=1, on_attempt=attempt)
                df = decode_api(r.json(), sid, start, end)
            except (RuntimeError, ValueError, TypeError, KeyError) as exc:
                log.warning("WDI %s JSON %s, retry via ZIP", sid, type(exc).__name__)
                r = http_get(url, params=params, timeout=60, tries=2, on_attempt=attempt)
                df = decode_zip(r.content, sid, start, end)
        except Exception as exc:
            failed.append(sid)
            log.warning("WDI %s failed: %s", sid, type(exc).__name__)
            continue
        df = run.stamp(df, r.request.url, None)
        first = len(run.files)
        write_by_year(run,"world_bank_wdi",df,"date",name=run.id+"-"+sid,schema=schema)
        n = 0
        for key in run.files[first:]:
            reread = run.store.get_parquet(key)
            if reread is None or reread.empty or set(reread["series_id"]) != {sid} or set(reread["run_id"]) != {run.id}:
                raise RuntimeError("WDI R2 read-back mismatch")
            n += len(reread)
        if n != len(df):
            raise RuntimeError("WDI R2 row count mismatch")
        done.append(sid)
        run.state.setdefault("last_verified",{})[sid] = {"run_id":run.id,"mode":mode,"rows":n}
        run.checkpoint()
    run.metrics.update(coverage_pct=100*len(done)/len(SERIES), series=len(done), requests_attempted=calls,
                       failed=failed, parquet_reread_series=len(done))
    run.state.update(last_mode=mode, last_run=run.id)
    run.notes.append("Annual reference periods; aggregates included; publication dates unknown; bulk CSV flags unavailable; not point-in-time.")

if __name__ == "__main__":
    main("world_bank", collect)
