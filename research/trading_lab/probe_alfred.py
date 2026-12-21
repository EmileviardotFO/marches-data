"""Read-only public CSV route probe. Never log observation values."""
import csv
import datetime as dt
import io
import math
from mdata.util import http_get

URL="https://alfred.stlouisfed.org/graph/alfredgraph.csv"
VINTAGES=("2020-07-31","2020-10-30")
SERIES="GDPC1"
def decode(body,vintage):
    reader=csv.reader(io.StringIO(body))
    head=next(reader,[])
    if len(head)!=2 or head[0].lower() not in ("date","observation_date") or head[1]!=SERIES+"_"+vintage.replace("-",""):
        raise ValueError("CSV does not explicitly identify requested vintage")
    out={}
    for row in reader:
        if len(row)!=2:
            raise ValueError("Unexpected CSV shape")
        date=dt.date.fromisoformat(row[0])
        if date>dt.date.fromisoformat(vintage) or date in out:
            raise ValueError("Invalid date")
        if row[1] in ("","."):
            continue
        v=float(row[1])
        if not math.isfinite(v):
            raise ValueError("Non-finite")
        out[date]=v
    if not out:
        raise ValueError("Empty vintage")
    return out

def main():
    series=[]
    for vintage in VINTAGES:
        params={"id":SERIES,"cosd":"2018-01-01","coed":"2020-04-01","vintage_date":vintage}
        with http_get(URL,params=params,headers={"User-Agent":"InvestOutlook research collector/1.0"},tries=1,timeout=30,stream=True) as response:
            data=bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                if len(data)+len(chunk)>65536:
                    raise ValueError("CSV budget exceeded")
                data.extend(chunk)
        values=decode(data.decode("utf-8-sig"),vintage)
        series.append(values)
        print(f"vintage={vintage}, rows={len(values)}, bytes={len(data)}")
    common=set(series[0])&set(series[1])
    revised=sum(series[0][d]!=series[1][d] for d in common)
    print(f"common={len(common)}, revised={revised}; no data stored")
    if not common or not revised:
        raise ValueError("Historical revision not demonstrated")
if __name__=="__main__":
    main()
