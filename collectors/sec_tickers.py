"""SEC — liste de toutes les sociétés cotées américaines (CIK, nom, ticker, bourse). Instantané quotidien.
backfill = incrémental (la SEC ne publie que l'état courant ; l'historique se construit par instantanés)."""
import json
import pandas as pd
from mdata.run import main
from mdata.util import http_get, today

URL = "https://www.sec.gov/files/company_tickers_exchange.json"

def collect(run, mode, args):
    r = http_get(URL)
    run.raw("company_tickers_exchange.json", r.content)                    # domaine public
    j = r.json(); df = pd.DataFrame(j["data"], columns=j["fields"])
    df["cik"] = df["cik"].astype(str).str.zfill(10); df["snapshot_date"] = today()
    run.write("sec_tickers", run.stamp(df, URL, published_at=today()), name=today())
    run.state["count"] = len(df); run.notes.append(f"{len(df)} titres")

if __name__ == "__main__":
    main("sec_tickers", collect)
