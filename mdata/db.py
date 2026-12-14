"""Connexion DuckDB qui lit directement R2 (ou le dossier local en test). Vues dédoublonnées."""
import os, duckdb

def connect():
    con = duckdb.connect()
    if os.environ.get("R2_ACCOUNT_ID"):
        con.execute("INSTALL httpfs; LOAD httpfs;")
        con.execute("CREATE SECRET r2s (TYPE r2, KEY_ID ?, SECRET ?, ACCOUNT_ID ?)",
                    [os.environ["R2_ACCESS_KEY_ID"], os.environ["R2_SECRET_ACCESS_KEY"], os.environ["R2_ACCOUNT_ID"]])
        root = f"r2://{os.environ.get('R2_BUCKET', 'marches-data')}"
    else:
        root = os.environ.get("MDATA_LOCAL", "data")
    return con, root

def years_glob(root, dataset, years):
    """Motifs de lecture limités aux années réellement présentes (DuckDB échoue sur un motif sans fichier)."""
    from .storage import Store
    st = Store()
    ok = [y for y in years if st.any(f"curated/{dataset}/year={y}/")]
    if not ok:
        raise FileNotFoundError(f"aucune donnée pour {dataset} ({years})")
    return [f"{root}/curated/{dataset}/year={y}/*.parquet" for y in ok]
