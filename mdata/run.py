"""Cadre d'exécution commun à tous les collecteurs : modes, état, manifeste, provenance."""
import argparse, time, traceback, uuid, json, os, sys
from .storage import Store
from .util import log, now_utc, today

PROV_COLS = ["source", "source_url", "published_at", "collected_at", "run_id"]

class Run:
    def __init__(self, source):
        self.source = source; self.store = Store(); self.id = now_utc().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.t0 = time.time(); self.rows = 0; self.files = []; self.notes = []
        self.state_key = f"state/{source}.json"
        self.state = self.store.get_json(self.state_key, {}) or {}

    def stamp(self, df, source_url, published_at=None):
        """Ajoute les colonnes de provenance à chaque ligne."""
        df = df.copy()
        df["source"] = self.source; df["source_url"] = source_url
        df["published_at"] = published_at; df["collected_at"] = now_utc().isoformat(); df["run_id"] = self.id
        return df

    def write(self, dataset, df, name=None, year=None):
        year = year or today()[:4]
        key = f"curated/{dataset}/year={year}/{name or self.id}.parquet"
        n = self.store.put_parquet(key, df)
        if n: self.rows += n; self.files.append(key)
        return n

    def raw(self, filename, data: bytes):
        key = f"raw/{self.source}/{today()}/{filename}"
        self.store.put_bytes(key, data); self.files.append(key)

    def save_state(self):
        self.state["updated_at"] = now_utc().isoformat()
        self.store.put_json(self.state_key, self.state)

    def finish(self, mode, status="ok", error=None):
        rec = {"run_id": self.id, "source": self.source, "mode": mode, "status": status,
               "started_at": __import__("datetime").datetime.fromtimestamp(self.t0, __import__("datetime").timezone.utc).isoformat(), "duration_s": round(time.time() - self.t0, 1),
               "rows": self.rows, "files": len(self.files), "notes": self.notes, "error": error}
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
        run.save_state(); run.finish(args.mode)
    except Exception as e:
        log.error("Échec %s : %s", source, e); traceback.print_exc()
        try: run.finish(args.mode, "error", f"{type(e).__name__}: {e}")
        finally: sys.exit(1)

def write_by_year(run, dataset, df, datecol, name=None):
    """Écrit un fichier par année de données (partition year=), pour que les lectures récentes restent légères."""
    import pandas as pd
    if df is None or df.empty: return 0
    years = pd.to_datetime(df[datecol]).dt.year
    n = 0
    for y, part in df.groupby(years):
        n += run.write(dataset, part, name=name, year=int(y))
    return n
