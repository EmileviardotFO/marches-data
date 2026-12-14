"""ESMA FIRDS — référentiel de tous les instruments négociés dans l'UE (fichiers complets hebdomadaires).
Catégories gardées (1re lettre du code CFI) : E actions, C fonds/ETF, D obligations et titres de dette.
Les dérivés (O, F, H, J, S, I) sont exclus : plusieurs dizaines de millions de lignes sans intérêt pour le suivi.
backfill = incrémental : chaque fichier complet est un instantané ; l'historique se construit semaine après semaine.
Un instrument coté sur plusieurs places : une ligne par ISIN (première place vue) + nombre de places."""
import io, os, re, tempfile, zipfile, datetime as dt
import pandas as pd
from lxml import etree
from mdata.run import main
from mdata.util import http_get, today, log

SOLR = "https://registers.esma.europa.eu/solr/esma_registers_firds_files/select"
KEEP = ("E", "C", "D")
CHUNK = 400_000

def list_full_files(days=14):
    end = dt.date.today(); start = end - dt.timedelta(days=days)
    q = {"q": "*", "fq": f"publication_date:[{start}T00:00:00Z TO {end}T23:59:59Z]", "wt": "json", "rows": 1000}
    docs = http_get(SOLR, params=q).json()["response"]["docs"]
    full = [d for d in docs if str(d.get("file_name", "")).startswith("FULINS_")]
    if not full: return []
    last = max(str(d.get("publication_date"))[:10] for d in full)
    return [d for d in full if str(d.get("publication_date"))[:10] == last and str(d["file_name"])[7] in KEEP]

def txt(el, path, ns):
    x = el.find(path, ns); return x.text if x is not None else None

def parse_xml(fh):
    """Itère sur les instruments d'un fichier FIRDS (XML ISO 20022 auth.017)."""
    for _, el in etree.iterparse(fh, events=("end",), tag="{*}RefData"):
        ns = {"n": el.nsmap.get(None) or ""} if el.nsmap.get(None) else {}
        p = "n:" if ns else ""
        g = el.find(f"{p}FinInstrmGnlAttrbts", ns)
        rec = {"isin": txt(g, f"{p}Id", ns), "full_name": txt(g, f"{p}FullNm", ns), "short_name": txt(g, f"{p}ShrtNm", ns),
               "cfi": txt(g, f"{p}ClssfctnTp", ns), "currency": txt(g, f"{p}NtnlCcy", ns),
               "issuer_lei": txt(el, f"{p}Issr", ns),
               "venue_mic": txt(el, f"{p}TradgVnRltdAttrbts/{p}Id", ns),
               "first_trade": txt(el, f"{p}TradgVnRltdAttrbts/{p}FrstTradDt", ns),
               "termination": txt(el, f"{p}TradgVnRltdAttrbts/{p}TermntnDt", ns),
               "maturity": txt(el, f"{p}DebtInstrmAttrbts/{p}MtrtyDt", ns),
               "issued_amount": txt(el, f"{p}DebtInstrmAttrbts/{p}TtlIssdNmnlAmt", ns),
               "nominal_per_unit": txt(el, f"{p}DebtInstrmAttrbts/{p}NmnlValPerUnit", ns),
               "fixed_rate": txt(el, f"{p}DebtInstrmAttrbts/{p}IntrstRate/{p}Fxd", ns)}
        yield rec
        el.clear()
        while el.getprevious() is not None: del el.getparent()[0]

def collect(run, mode, args):
    files = list_full_files()
    if not files: run.notes.append("aucun fichier complet trouvé sur 14 jours"); return
    pub = str(files[0]["publication_date"])[:10]
    if mode == "incremental" and run.state.get("last_publication") == pub:
        run.notes.append(f"déjà à jour ({pub})"); return
    seen = {}
    for d in files[: (args.limit or len(files))]:
        url = d.get("download_link"); name = d["file_name"]; cat = name[7]
        log.info("FIRDS %s", name)
        tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False).name
        with http_get(url, stream=True, timeout=600) as r, open(tmp, "wb") as f:
            for b in r.iter_content(1 << 20): f.write(b)
        rows = []
        with zipfile.ZipFile(tmp) as z:
            for xmlname in z.namelist():
                with z.open(xmlname) as fh:
                    for rec in parse_xml(fh):
                        i = rec["isin"]
                        if not i: continue
                        if i in seen: seen[i] += 1; continue
                        seen[i] = 1; rec["category"] = cat; rows.append(rec)
                        if len(rows) >= CHUNK:
                            run.write("firds_instruments", run.stamp(pd.DataFrame(rows), url, pub), name=f"{pub}-{name}-{run.rows}"); rows = []
        if rows: run.write("firds_instruments", run.stamp(pd.DataFrame(rows), url, pub), name=f"{pub}-{name}-{run.rows}")
        os.remove(tmp)
    venues = pd.DataFrame({"isin": list(seen), "venues": list(seen.values())}); venues["publication"] = pub
    run.write("firds_venues", venues, name=pub)
    run.state["last_publication"] = pub; run.state["instruments"] = len(seen); run.obs_max = str(pub)[:10]
    run.notes.append(f"{len(seen)} instruments (publication du {pub})")

if __name__ == "__main__":
    main("firds", collect)
