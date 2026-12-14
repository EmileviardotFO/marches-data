"""Cadre d'exécution commun à tous les collecteurs : modes, état, manifeste, provenance."""
import argparse, time, traceback, uuid, json, os, sys, pathlib
from .storage import Store
from .util import log, now_utc, today

PROV_COLS = ["source", "source_url", "published_at", "collected_at", "run_id"]

class Run:
    def __init__(self, source):
        self.source = source; self.store = Store(); self.id = now_utc().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.t0 = time.time(); self.rows = 0; self.files = []; self.notes = []
        self.bytes = 0; self.metrics = {}; self.obs_max = None          # volume vérifié, mesures de couverture, dernière observation
        cfgp = pathlib.Path("config/sources.json")
        self.cfg = (json.loads(cfgp.read_text()).get(source, {}) if cfgp.exists() else {})
        self.state_key = f"state/{source}.json"
        self.state = self.store.get_json(self.state_key, {}) or {}

    def stamp(self, df, source_url, published_at=None):
        """Ajoute les colonnes de provenance à chaque ligne."""
        df = df.copy()
        df["source"] = self.source; df["source_url"] = source_url
        df["published_at"] = published_at; df["collected_at"] = now_utc().isoformat(); df["run_id"] = self.id
        return df

    def write(self, dataset, df, name=None, year=None, schema=None, datecol=None):
        year = year or today()[:4]
        key = f"curated/{dataset}/year={year}/{name or self.id}.parquet"
        n = self.store.put_parquet(key, df, schema=schema)
        if n:
            size = self.store.size(key)                                   # relecture : l'objet existe-t-il vraiment dans R2 ?
            if size <= 0:
                raise RuntimeError(f"écriture non confirmée dans le stockage : {key}")
            self.rows += n; self.files.append(key); self.bytes += size
            if datecol and datecol in df.columns:
                m = str(df[datecol].dropna().astype(str).max())[:10]
                if m and m != "nan" and (self.obs_max is None or m > self.obs_max): self.obs_max = m
        return n

    def raw(self, filename, data: bytes):
        key = f"raw/{self.source}/{today()}/{filename}"
        self.store.put_bytes(key, data); self.files.append(key)

    def save_state(self):
        self.state["updated_at"] = now_utc().isoformat()
        self.store.put_json(self.state_key, self.state)

    def verdict(self, mode):
        """Une exécution sans erreur n'est pas forcément une collecte complète : on applique les seuils de config/sources.json."""
        th = self.cfg.get("seuils", {}).get(mode, {})
        why = []
        if "min_lignes" in th and self.rows < th["min_lignes"]:
            why.append(f"{self.rows} lignes écrites < seuil {th['min_lignes']}")
        if "min_couverture_pct" in th and self.metrics.get("coverage_pct") is not None and self.metrics["coverage_pct"] < th["min_couverture_pct"]:
            why.append(f"couverture {self.metrics['coverage_pct']} % < seuil {th['min_couverture_pct']} %")
        return ("partiel", "; ".join(why)) if why else ("ok", None)

    def checkpoint(self):
        """Sauvegarde intermédiaire de l'état (compteurs d'appels, avancement) — survit à un arrêt brutal."""
        try: self.save_state()
        except Exception as e: log.warning("état non sauvegardé : %s", e)

    def finish(self, mode, status="ok", error=None):
        rec = {"run_id": self.id, "source": self.source, "mode": mode, "status": status,
               "started_at": __import__("datetime").datetime.fromtimestamp(self.t0, __import__("datetime").timezone.utc).isoformat(), "duration_s": round(time.time() - self.t0, 1),
               "rows": self.rows, "files": len(self.files), "bytes_verified": self.bytes, "obs_max_date": self.obs_max,
               "metrics": self.metrics, "notes": self.notes, "error": error}
        self.store.append_jsonl(f"manifests/{self.source}/{today()[:7]}.jsonl", rec)
        log.info("Fin %s : %s", self.source, json.dumps(rec, ensure_ascii=False))
        return rec

def main(source, fn):
    """fn(run, mode, args) ; modes : backfill | incremental."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["backfill", "incremental"], default="incremental")
    ap.add_argument("--limit", type=int, default=0, help="plafond d'éléments traités par exécution (0 = défaut du collecteur)")
    args = ap.parse_args()
    run = Run(source)
    try:
        fn(run, args.mode, args)
    except Exception as e:
        log.error("Échec %s : %s", source, e); traceback.print_exc()
        run.checkpoint()                                                  # compteurs d'appels et avancement conservés même en cas d'échec
        try: run.finish(args.mode, "error", f"{type(e).__name__}: {e}")
        finally: sys.exit(1)
    run.save_state()
    status, why = run.verdict(args.mode)
    run.finish(args.mode, status, why)
    if status != "ok":
        print(f"::error::{source} : collecte partielle — {why}")
        sys.exit(3)

def write_by_year(run, dataset, df, datecol, name=None, schema=None):
    """Écrit un fichier par année de données (partition year=), pour que les lectures récentes restent légères."""
    import pandas as pd
    if df is None or df.empty: return 0
    years = pd.to_datetime(df[datecol]).dt.year
    n = 0
    for y, part in df.groupby(years):
        n += run.write(dataset, part, name=name, year=int(y), schema=schema, datecol=datecol)
    return n
