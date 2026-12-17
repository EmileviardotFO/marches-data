"""Read-only, count-only inventory. No prices or private data in public logs."""
import datetime as dt
import json
import os
from mdata.db import connect, years_glob

PANEL = ("ETN","AVGO","ISRG","^GSPC")  # three equities, one price-index benchmark
SQL = """
WITH src AS (
 SELECT ticker, TRY_CAST(date AS DATE) AS d, adj_close, close, collected_at, run_id
 FROM read_parquet(?, union_by_name=true)
 WHERE ticker IN ('ETN','AVGO','ISRG','^GSPC')
), version_counts AS (
 SELECT ticker,d,count(*) AS copies,count(DISTINCT adj_close) AS variants
 FROM src WHERE d IS NOT NULL GROUP BY ticker,d
), totals AS (
 SELECT ticker,count(*) AS rows_raw,count(*) FILTER (WHERE d IS NULL) AS invalid_dates
 FROM src GROUP BY ticker
), versions AS (
 SELECT ticker,count(*) FILTER (WHERE copies>1) AS repeated_dates,
 count(*) FILTER (WHERE variants>1) AS revised_adj_close_dates
 FROM version_counts GROUP BY ticker
), latest AS (
 SELECT * FROM src WHERE d IS NOT NULL
 QUALIFY row_number() OVER (PARTITION BY ticker,d ORDER BY collected_at DESC NULLS LAST,run_id DESC NULLS LAST)=1
), gaps AS (
 SELECT *,date_diff('day',lag(d) OVER (PARTITION BY ticker ORDER BY d),d) AS gap
 FROM latest
), summary AS (
 SELECT ticker,count(*) AS dates, min(d) AS first_date,max(d) AS last_date,
 count(*) FILTER (WHERE adj_close IS NULL OR NOT isfinite(adj_close) OR adj_close<=0) AS invalid_adjusted,
 count(*) FILTER (WHERE close IS NULL OR NOT isfinite(close) OR close<=0) AS invalid_close,
 count(*) FILTER (WHERE collected_at IS NULL OR TRY_CAST(collected_at AS TIMESTAMPTZ) IS NULL) AS missing_collection_time,
 count(*) FILTER (WHERE gap>7) AS gaps_over_7_calendar_days
 FROM gaps GROUP BY ticker
)
SELECT t.*,s.dates,s.first_date,s.last_date,s.invalid_adjusted,s.invalid_close,
 s.missing_collection_time,s.gaps_over_7_calendar_days,v.repeated_dates,v.revised_adj_close_dates
 FROM totals t LEFT JOIN summary s USING(ticker) LEFT JOIN versions v USING(ticker) ORDER BY ticker
"""
def main():
    if not all(os.environ.get(k) for k in ("R2_ACCOUNT_ID","R2_ACCESS_KEY_ID","R2_SECRET_ACCESS_KEY")):
        raise SystemExit("Private R2 credentials required")
    con, root = connect()
    year=dt.date.today().year
    paths=years_glob(root,"prices_daily",range(year-2,year+1))
    # No row-level data or source paths in output. Only aggregate counts/dates.
    result=con.execute(SQL,[paths])
    names=[d[0] for d in result.description]
    rows=[dict(zip(names,row)) for row in result.fetchall()]
    print(json.dumps({"scope":"three calendar years","requested":len(PANEL),
        "missing":[t for t in PANEL if not any(r["ticker"]==t for r in rows)],
        "rows":rows,"historical_point_in_time_validated":False,
        "benchmark":"price index, not total return"},default=str))
    con.close()

if __name__=="__main__":
    main()
