"""BCE — taux de change de référence quotidiens (toutes devises contre EUR).
backfill : depuis 1999 · incrémental : depuis la dernière date connue - 7 jours (les doublons sont écartés à la lecture)."""
import io, datetime as dt
import pandas as pd
from mdata.run import main, write_by_year
from mdata.util import http_get, today

URL = "https://data-api.ecb.europa.eu/service/data/EXR/D..EUR.SP00.A"

def collect(run, mode, args):
    start = "1999-01-01" if mode == "backfill" or not run.state.get("last_date") else \
        (dt.date.fromisoformat(run.state["last_date"]) - dt.timedelta(days=7)).isoformat()
    r = http_get(URL, params={"startPeriod": start, "format": "csvdata"}, timeout=180)
    run.raw(f"exr_{start}_{today()}.csv", r.content)                      # licence BCE : conservation autorisée
    df = pd.read_csv(io.BytesIO(r.content))
    df = df.rename(columns={"TIME_PERIOD": "date", "OBS_VALUE": "rate", "CURRENCY": "currency"})[["date", "currency", "rate"]]
    df = df.dropna(subset=["rate"]); df["base"] = "EUR"
    df = run.stamp(df, r.url, published_at=df["date"].max())
    write_by_year(run, "fx_ecb", df, "date")
    run.state["last_date"] = str(df["date"].max()); run.notes.append(f"{df['currency'].nunique()} devises, jusqu'au {df['date'].max()}")

if __name__ == "__main__":
    main("ecb_fx", collect)
