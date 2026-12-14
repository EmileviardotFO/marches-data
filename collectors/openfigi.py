"""OpenFIGI (Bloomberg, gratuit) — relie chaque ISIN européen (actions, ETF/fonds de FIRDS) à ses cotations : ticker, place (exchCode), FIGI.
C'est le pont entre le référentiel réglementaire (ESMA, GLEIF) et les sources de cours.
Sans clé : 25 requêtes/min de 10 ISIN · avec la clé gratuite (secret OPENFIGI_KEY) : 25 requêtes/6 s de 100 ISIN.
Les deux modes traitent les ISIN pas encore rapprochés (ou rapprochés il y a plus de 90 jours), dans un budget de temps ;
le backfill se poursuit d'un passage à l'autre jusqu'à couvrir tout l'univers."""
import os, time, json
import pandas as pd
import requests
from mdata.run import main
from mdata.db import connect, years_glob
from mdata.util import today, log, UA

URL = "https://api.openfigi.com/v3/mapping"
FIELDS = ["figi", "compositeFIGI", "shareClassFIGI", "ticker", "exchCode", "name", "marketSector", "securityType", "securityType2", "securityDescription"]
REFRESH_DAYS = 90

def schema():
    import pyarrow as pa
    return pa.schema([(c, pa.string()) for c in ["isin", "status"] + FIELDS + ["source", "source_url", "published_at", "collected_at", "run_id"]])

def universe(run):
    """ISIN d'actions (CFI ES, EP, EC, EF, EL, ED — pas EY : produits structurés) et de fonds/ETF (CE, CI) encore actifs,
    moins ceux déjà rapprochés récemment. Ordre : actions ordinaires, ETF, puis le reste."""
    con, root = connect(); y = int(today()[:4])
    firds = years_glob(root, "firds_instruments", [y - 1, y])
    todo = con.execute(f"""SELECT DISTINCT isin, CASE substr(cfi,1,2) WHEN 'ES' THEN 0 WHEN 'CE' THEN 1 WHEN 'ED' THEN 2 WHEN 'CI' THEN 3 ELSE 4 END k
        FROM read_parquet({firds}, union_by_name=true)
        WHERE substr(cfi,1,2) IN ('ES','EP','EC','EF','EL','ED','CE','CI') AND (termination IS NULL OR termination >= CAST(current_date AS VARCHAR))""").df()
    try:
        done = con.execute(f"""SELECT DISTINCT isin FROM read_parquet({years_glob(root, 'openfigi', [y - 1, y])}, union_by_name=true)
            WHERE CAST(collected_at AS TIMESTAMP) >= now() - INTERVAL {REFRESH_DAYS} DAY""").df()["isin"]
        todo = todo[~todo["isin"].isin(set(done))]
    except FileNotFoundError:
        pass
    # actions d'abord, puis fonds/ETF
    return todo.sort_values(["k", "isin"])["isin"].tolist()

def collect(run, mode, args):
    key = os.environ.get("OPENFIGI_KEY")
    per_req, pause = (100, 0.25) if key else (10, 2.5)
    budget = time.time() + 60 * float(os.environ.get("BUDGET_MIN", 50))
    todo = universe(run)
    if args.limit: todo = todo[: args.limit]
    run.metrics["restant_avant"] = len(todo)
    if not todo:
        run.notes.append("univers entièrement rapproché"); run.metrics["coverage_pct"] = 100.0; return
    h = {"Content-Type": "application/json", "User-Agent": UA}
    if key: h["X-OPENFIGI-APIKEY"] = key
    rows, sent, found, part = [], 0, 0, 0
    def flush():
        nonlocal rows, part
        if rows:
            run.write("openfigi", run.stamp(pd.DataFrame(rows), URL, today()), name=f"{run.id}-{part}", schema=schema()); rows = []; part += 1
    i = 0
    while i < len(todo) and time.time() < budget:
        batch = todo[i:i + per_req]
        r = requests.post(URL, headers=h, data=json.dumps([{"idType": "ID_ISIN", "idValue": x} for x in batch]), timeout=60)
        if r.status_code == 429:
            wait = int(r.headers.get("ratelimit-reset", 0) or 0) or 30
            log.warning("OpenFIGI : limite atteinte, pause %ss", wait); time.sleep(min(wait, 120)); continue
        r.raise_for_status()
        for isin, res in zip(batch, r.json()):
            data = res.get("data")
            if data:
                found += 1
                for d in data: rows.append({"isin": isin, "status": "ok", **{f: (None if d.get(f) is None else str(d.get(f))) for f in FIELDS}})
            else:
                rows.append({"isin": isin, "status": "introuvable" if "No identifier" in str(res.get("warning", "")) else f"erreur: {res.get('error') or res.get('warning')}"})
        sent += len(batch); i += per_req
        if len(rows) >= 200_000: flush()
        time.sleep(pause)
    flush()
    run.metrics.update({"isin_traites": sent, "isin_trouves": found, "restant_apres": len(todo) - sent,
                        "coverage_pct": round(100 * found / sent, 1) if sent else None, "cle_api": bool(key)})
    run.notes.append(f"{sent} ISIN interrogés ({found} rapprochés) · reste {len(todo) - sent}" + ("" if key else " · sans clé : lent"))

if __name__ == "__main__":
    main("openfigi", collect)
