"""GLEIF — registre mondial des identifiants d'entités juridiques (LEI), licence CC0 (domaine public).
Deux fichiers officiels, gratuits et sans clé :
  1. « golden copy » LEI-CDF (≈ 3 millions d'entités : nom, pays, forme juridique, statut) — publiée plusieurs fois par jour ;
  2. correspondance ISIN → LEI (relie les instruments ESMA/FIRDS, ETF et actions à leur émetteur).
backfill et incrémental font la même chose : on recharge l'instantané complet (c'est ainsi que GLEIF le publie) et on garde la date de publication.
Le fichier brut (plusieurs Go décompressés) n'est pas conservé : on garde l'extraction et le lien source."""
import io, os, csv, json, zipfile, tempfile, re
import pandas as pd
from mdata.run import main
from mdata.util import http_get, today, log

GC_API = "https://goldencopy.gleif.org/api/v2/golden-copies/publishes/latest"
ISIN_API = "https://mapping.gleif.org/api/v2/isin-lei/latest"
COLS = {"LEI": "lei", "Entity.LegalName": "name", "Entity.LegalAddress.Country": "country", "Entity.HeadquartersAddress.Country": "hq_country",
        "Entity.LegalJurisdiction": "jurisdiction", "Entity.LegalForm.EntityLegalFormCode": "legal_form", "Entity.EntityCategory": "category",
        "Entity.EntityStatus": "entity_status", "Registration.RegistrationStatus": "registration_status",
        "Registration.LastUpdateDate": "last_update", "Registration.InitialRegistrationDate": "registered"}
CHUNK = 500_000

def find_url(obj, want):
    """Cherche dans la réponse JSON la première URL qui satisfait want(url) — robuste aux variations de structure de l'API."""
    if isinstance(obj, dict):
        for v in obj.values():
            u = find_url(v, want)
            if u: return u
    elif isinstance(obj, list):
        for v in obj:
            u = find_url(v, want)
            if u: return u
    elif isinstance(obj, str) and obj.startswith("http") and want(obj):
        return obj
    return None

def download(url):
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False).name
    with http_get(url, stream=True, timeout=900) as r, open(tmp, "wb") as f:
        for b in r.iter_content(1 << 20): f.write(b)
    log.info("%s : %.0f Mo", url.split("?")[0][-60:], os.path.getsize(tmp) / 1e6)
    return tmp

def open_csv(path):
    z = zipfile.ZipFile(path)
    name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    return z, z.open(name)

def schema(cols):
    import pyarrow as pa
    return pa.schema([(c, pa.string()) for c in cols] + [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

def entities(run):
    meta = http_get(GC_API, timeout=60).json()
    pub = (meta.get("data") or {}).get("publish_date") or today()
    url = find_url(meta, lambda u: "lei2" in u.lower() and "csv" in u.lower() and "delta" not in u.lower() and "last" not in u.lower()) \
          or find_url(meta, lambda u: "csv" in u.lower() and "delta" not in u.lower())
    if not url: raise RuntimeError("URL de la golden copy LEI introuvable dans la réponse GLEIF")
    tmp = download(url); z, fh = open_csv(tmp); n = part = 0
    for ch in pd.read_csv(fh, usecols=lambda c: c in COLS, dtype=str, chunksize=CHUNK, keep_default_na=False):
        ch = ch.rename(columns=COLS).reindex(columns=list(COLS.values()))
        run.write("gleif_entities", run.stamp(ch, url, str(pub)[:10]), name=f"{today()}-{part}", year=today()[:4], schema=schema(list(COLS.values())))
        n += len(ch); part += 1
    z.close(); os.remove(tmp)
    run.state["entities"] = n; run.state["entities_published"] = str(pub)
    return n, str(pub)[:10]

def isin_map(run):
    meta = http_get(ISIN_API, timeout=60).json()
    url = find_url(meta, lambda u: "isin" in u.lower() or u.lower().endswith(".zip")) or find_url(meta, lambda u: True)
    if not url: raise RuntimeError("URL de la correspondance ISIN-LEI introuvable")
    pub = find_url(meta, lambda u: False)  # (pas d'URL) — date lue plus bas
    m = re.search(r"(\d{4})(\d{2})(\d{2})", url)
    pub = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else today()
    tmp = download(url); z, fh = open_csv(tmp); n = part = 0
    for ch in pd.read_csv(fh, dtype=str, chunksize=2_000_000, keep_default_na=False):
        ch.columns = [c.strip().lower() for c in ch.columns]           # LEI, ISIN
        ch = ch.reindex(columns=["isin", "lei"])
        run.write("gleif_isin_lei", run.stamp(ch, url, pub), name=f"{today()}-{part}", year=today()[:4], schema=schema(["isin", "lei"]))
        n += len(ch); part += 1
    z.close(); os.remove(tmp)
    run.state["isin_lei"] = n; run.state["isin_lei_published"] = pub
    return n, pub

def collect(run, mode, args):
    ne, pe = entities(run)
    ni, pi = isin_map(run)
    run.obs_max = min(pe, pi)                                          # fraîcheur = la plus ancienne des deux publications
    run.metrics.update({"entites": ne, "isin_lei": ni})
    run.notes.append(f"{ne} entités LEI (publication {pe}) · {ni} correspondances ISIN→LEI (publication {pi})")

if __name__ == "__main__":
    main("gleif", collect)
