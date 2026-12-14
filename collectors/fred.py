"""FRED (Banque fédérale de St. Louis) — séries macroéconomiques US, téléchargement CSV public sans clé.
Liste des séries : config/fred_series.txt (ajouter une ligne suffit).
backfill : tout l'historique de chaque série · incrémental : les 400 derniers jours (rattrape les révisions récentes ; doublons écartés à la lecture).
Licence : la plupart des séries sont publiques, certaines appartiennent à des tiers → stockage privé R2, pas de redistribution."""
import io, pathlib, datetime as dt
import pandas as pd
from mdata.run import main, write_by_year
from mdata.util import http_get, today, log

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

def series_list():
    out = []
    for l in pathlib.Path("config/fred_series.txt").read_text().splitlines():
        l = l.strip()
        if not l or l.startswith("#"): continue
        sid, _, label = l.partition("#"); out.append((sid.strip(), label.strip()))
    return out

def schema():
    import pyarrow as pa
    return pa.schema([("date", pa.string()), ("series_id", pa.string()), ("label", pa.string()), ("value", pa.float64())] +
                     [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

def collect(run, mode, args):
    lst = series_list()
    start = None if mode == "backfill" else (dt.date.today() - dt.timedelta(days=400)).isoformat()
    frames, failed = [], []
    for sid, label in lst:
        params = {"id": sid}
        if start: params["cosd"] = start
        try:
            r = http_get(URL, params=params, timeout=60, tries=3)
            df = pd.read_csv(io.BytesIO(r.content))
            df.columns = ["date", "value"]                             # format : observation_date, <ID>
            df["value"] = pd.to_numeric(df["value"], errors="coerce")  # « . » = pas d'observation
            df = df.dropna(subset=["value"])
            df["series_id"] = sid; df["label"] = label
            frames.append(df)
        except Exception as e:
            failed.append(sid); log.warning("FRED %s : %s", sid, e)
    if frames:
        df = run.stamp(pd.concat(frames), URL, today())
        write_by_year(run, "fred", df, "date", schema=schema())
    ok = len(lst) - len(failed)
    run.metrics.update({"coverage_pct": round(100 * ok / len(lst), 1), "series": len(lst), "en_echec": failed})
    run.notes.append(f"{ok}/{len(lst)} séries" + (f" · échecs : {', '.join(failed)}" if failed else ""))

if __name__ == "__main__":
    main("fred", collect)
