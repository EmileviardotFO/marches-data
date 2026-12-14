"""Stockage : Cloudflare R2 (S3) si les secrets sont présents, sinon dossier local ./data (tests).

Arborescence :
  raw/<source>/<AAAA-MM-JJ>/<fichier>           originaux autorisés par la licence
  curated/<dataset>/year=<AAAA>/<nom>.parquet     données normalisées (+ colonnes de provenance)
  manifests/<source>/<AAAA-MM>.jsonl              une ligne par exécution
  state/<source>.json                             curseur incrémental / avancement du backfill
"""
import os, io, json, pathlib
import pandas as pd

BUCKET = os.environ.get("R2_BUCKET", "marches-data")

class Store:
    def __init__(self):
        acc = os.environ.get("R2_ACCOUNT_ID")
        if acc and os.environ.get("R2_ACCESS_KEY_ID"):
            import boto3
            self.s3 = boto3.client("s3", endpoint_url=f"https://{acc}.r2.cloudflarestorage.com",
                                   aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                                   aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"], region_name="auto")
            self.local = None
        else:
            self.s3 = None
            self.local = pathlib.Path(os.environ.get("MDATA_LOCAL", "data"))

    # --- octets bruts
    def put_bytes(self, key, data: bytes, content_type="application/octet-stream"):
        if self.s3:
            self.s3.put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=content_type)
        else:
            p = self.local / key; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)

    def get_bytes(self, key):
        try:
            if self.s3:
                return self.s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
            p = self.local / key
            return p.read_bytes() if p.exists() else None
        except Exception as e:
            if "NoSuchKey" in str(e) or "404" in str(e): return None
            raise

    def exists(self, key):
        return self.get_bytes(key) is not None if not self.s3 else self._head(key)

    def size(self, key):
        """Taille réellement présente dans le stockage (0 si absent) — sert à valider chaque écriture."""
        if self.s3:
            try: return int(self.s3.head_object(Bucket=BUCKET, Key=key)["ContentLength"])
            except Exception: return 0
        p = self.local / key
        return p.stat().st_size if p.exists() else 0

    def any(self, prefix):
        """Vrai s'il existe au moins un objet sous ce préfixe (une seule requête)."""
        if self.s3:
            return bool(self.s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix, MaxKeys=1).get("KeyCount", 0))
        return any(True for _ in self.list(prefix))

    def _head(self, key):
        try: self.s3.head_object(Bucket=BUCKET, Key=key); return True
        except Exception: return False

    def list(self, prefix):
        """[(clé, taille)]"""
        out = []
        if self.s3:
            pag = self.s3.get_paginator("list_objects_v2")
            for page in pag.paginate(Bucket=BUCKET, Prefix=prefix):
                out += [(o["Key"], o["Size"]) for o in page.get("Contents", [])]
        else:
            base = self.local / prefix
            root = base if base.is_dir() else base.parent
            if root.exists():
                for p in root.rglob("*"):
                    if p.is_file():
                        k = str(p.relative_to(self.local)).replace(os.sep, "/")
                        if k.startswith(prefix): out.append((k, p.stat().st_size))
        return out

    # --- JSON
    def get_json(self, key, default=None):
        b = self.get_bytes(key)
        return json.loads(b) if b else default

    def put_json(self, key, obj):
        self.put_bytes(key, json.dumps(obj, ensure_ascii=False, indent=1, default=str).encode(), "application/json")

    def append_jsonl(self, key, obj):
        old = self.get_bytes(key) or b""
        self.put_bytes(key, old + (json.dumps(obj, ensure_ascii=False, default=str) + "\n").encode(), "application/x-ndjson")

    # --- Parquet (écriture atomique : on écrit un nouvel objet, jamais un objet existant valide n'est écrasé par un fichier vide)
    def put_parquet(self, key, df: pd.DataFrame, schema=None):
        """schema : pyarrow.Schema explicite (préféré). Sans schéma, conversion générique de secours, signalée dans le journal."""
        if df is None or df.empty:
            return 0
        import pyarrow as pa, pyarrow.parquet as pq
        if schema is not None:
            cols = [f.name for f in schema]
            tbl = pa.Table.from_pandas(df[cols], schema=schema, preserve_index=False)
        else:
            df = _clean_types(df, key)
            tbl = pa.Table.from_pandas(df, preserve_index=False)
        buf = io.BytesIO(); pq.write_table(tbl, buf, compression="zstd")
        self.put_bytes(key, buf.getvalue(), "application/vnd.apache.parquet")
        return len(df)

    def get_parquet(self, key):
        b = self.get_bytes(key)
        return pd.read_parquet(io.BytesIO(b)) if b else None


def _clean_types(df: pd.DataFrame, key="") -> pd.DataFrame:
    """Colonnes « object » qui ne contiennent que des nombres (entiers géants mêlés à des décimaux,
    fréquent chez CoinGecko et dans les XBRL de la SEC) → float64. Le reste devient du texte,
    pour qu'Arrow n'échoue jamais sur un type mixte."""
    df = df.copy()
    for c in df.columns:
        if df[c].dtype != object:
            continue
        s = df[c].dropna()
        if s.empty:
            continue
        if s.map(lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)).all():
            import logging; logging.getLogger("mdata").warning("conversion générique float64 de %s dans %s : schéma typé à prévoir", c, key)
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
        elif not s.map(lambda v: isinstance(v, str)).all():
            df[c] = df[c].map(lambda v: None if v is None or (isinstance(v, float) and v != v) else str(v))
    return df
