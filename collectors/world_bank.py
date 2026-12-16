"""WDI annual snapshots, not historical vintages. World Bank attribution required."""
import datetime as dt
import math
import pandas as pd
import pyarrow as pa
from mdata.run import main, write_by_year
from mdata.util import http_get

BASE = "https://api.worldbank.org/v2/country/all/indicator/"
SERIES = ["NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "NE.GDI.TOTL.ZS",
          "NE.EXP.GNFS.ZS", "NE.IMP.GNFS.ZS", "FS.AST.PRVT.GD.ZS"]
def collect(run, mode, args):
    end = dt.date.today().year
    start = 1960 if mode == "backfill" else end - 10
    selected = SERIES[:args.limit] if args.limit else SERIES
    frames = []
    calls = 0
    for sid in selected:
        page = 1
        rows = []
        seen = 0
        while True:
            url = BASE + sid
            params = dict(format="json", source=2, date=f"{start}:{end}", per_page=1000, page=page)
            response = http_get(url, params=params, timeout=60, tries=3)
            calls += 1
            payload = response.json()
            if not isinstance(payload, list) or len(payload) != 2 or not isinstance(payload[1], list):
                raise ValueError("Invalid WDI response")
            meta, items = payload
            if int(meta["page"]) != page:
                raise ValueError("Unexpected page")
            seen += len(items)
            for x in items:
                if x["value"] is None:
                    continue
                value = float(x["value"])
                if not math.isfinite(value):
                    raise ValueError("Non-finite observation")
                rows.append(dict(date=x["date"]+"-01-01", economy=x["countryiso3code"] or x["country"]["id"],
                                 economy_name=x["country"]["value"], series_id=sid, value=value,
                                 observation_status=x.get("obs_status") or "", dataset_updated=meta.get("lastupdated")))
            if page >= int(meta["pages"]):
                if seen != int(meta["total"]):
                    raise ValueError("Incomplete pagination")
                break
            page += 1
        if not rows:
            raise ValueError("Empty indicator "+sid)
        df = pd.DataFrame(rows)
        if df.duplicated(["economy","series_id","date"]).any():
            raise ValueError("Duplicate observations")
        frames.append(run.stamp(df, url+"?source=2", None))
    schema = pa.schema([(c, pa.string()) for c in ["date","economy","economy_name","series_id","observation_status","dataset_updated","source","source_url","published_at","collected_at","run_id"]]+[("value",pa.float64())])
    write_by_year(run,"world_bank_wdi",pd.concat(frames),"date",schema=schema)
    run.metrics.update(coverage_pct=100*len(frames)/len(SERIES), series=len(frames), requests=calls)
    run.state.update(last_mode=mode, series=selected, last_run=run.id)
    run.notes.append("Annual reference periods; aggregates included; publication dates unknown; not point-in-time.")
if __name__ == "__main__":
    main("world_bank", collect)
