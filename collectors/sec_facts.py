"""SEC — données financières XBRL de toutes les sociétés (fichier groupé companyfacts.zip, mis à jour chaque nuit par la SEC).
On extrait une liste de postes clés (US GAAP + IFRS pour les émetteurs étrangers).
backfill : tout l'historique · incrémental : seulement les faits déposés après le dernier passage (champ 'filed')."""
import json, os, tempfile, zipfile, datetime as dt
from decimal import Decimal, InvalidOperation
import pandas as pd
from mdata.run import main, write_by_year
from mdata.util import http_get, today, log

URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
CONCEPTS = {
 "us-gaap": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "GrossProfit",
             "OperatingIncomeLoss", "NetIncomeLoss", "EarningsPerShareDiluted", "EarningsPerShareBasic",
             "WeightedAverageNumberOfDilutedSharesOutstanding", "Assets", "Liabilities", "StockholdersEquity",
             "CashAndCashEquivalentsAtCarryingValue", "LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtCurrent",
             "ShortTermBorrowings", "NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
             "ResearchAndDevelopmentExpense", "InterestExpense", "IncomeTaxExpenseBenefit", "DepreciationDepletionAndAmortization",
             "CommonStockDividendsPerShareDeclared", "PaymentsOfDividends", "PaymentsForRepurchaseOfCommonStock", "InventoryNet"],
 "ifrs-full": ["Revenue", "GrossProfit", "ProfitLossFromOperatingActivities", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent",
               "DilutedEarningsLossPerShare", "Assets", "Liabilities", "Equity", "CashAndCashEquivalents",
               "CashFlowsFromUsedInOperatingActivities", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"],
 "dei": ["EntityCommonStockSharesOutstanding", "EntityPublicFloat"],
}
CHUNK = 1_500_000
RECOUVREMENT_JOURS = 14     # on relit les 14 derniers jours de dépôts : rattrape les dépôts publiés en retard ; doublons écartés à la lecture
KEY = ["cik", "taxonomy", "concept", "unit", "start", "end", "fy", "fp", "form", "accn", "frame"]   # clé de dédoublonnage

def schema():
    import pyarrow as pa
    txt = ["cik", "entity", "taxonomy", "concept", "unit", "start", "end", "fp", "form", "filed", "accn", "frame"]
    return pa.schema([(c, pa.string()) for c in txt] + [("value", pa.decimal128(38, 10)), ("fy", pa.int32())] +
                     [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

Q = Decimal("1e-10")
def exact(v):
    """Valeur XBRL exacte : Decimal (jamais de passage par un flottant, qui arrondit au-delà de 2^53)."""
    if v is None or isinstance(v, bool): return None
    try: return Decimal(str(v)).quantize(Q)
    except (InvalidOperation, ValueError): return None

def dedup(df):
    return df.drop_duplicates(subset=KEY, keep="last")

def collect(run, mode, args):
    last = run.state.get("last_filed", "")
    since = "" if mode == "backfill" or not last else (dt.date.fromisoformat(last) - dt.timedelta(days=RECOUVREMENT_JOURS)).isoformat()
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False).name
    with http_get(URL, stream=True, timeout=600) as r, open(tmp, "wb") as f:
        for b in r.iter_content(1 << 20): f.write(b)
    log.info("companyfacts.zip : %.0f Mo", os.path.getsize(tmp) / 1e6)
    rows, maxf, part = [], since, 0
    def flush():
        nonlocal rows, part
        if rows:
            df = dedup(pd.DataFrame(rows))
            df["fy"] = pd.to_numeric(df["fy"], errors="coerce").astype("Int32")
            df = run.stamp(df, URL, published_at=today())
            write_by_year(run, "sec_facts_exact", df, "end", name=f"{run.id}-{part}", schema=schema()); part += 1; rows = []
    with zipfile.ZipFile(tmp) as z:
        for i, name in enumerate(z.namelist()):
            try: d = json.loads(z.read(name))
            except Exception: continue
            cik = str(d.get("cik", "")).zfill(10); ent = d.get("entityName")
            for tax, concepts in CONCEPTS.items():
                facts = d.get("facts", {}).get(tax, {})
                for c in concepts:
                    for unit, vals in (facts.get(c, {}).get("units", {}) or {}).items():
                        for v in vals:
                            fl = v.get("filed", "")
                            if fl <= since: continue
                            rows.append({"cik": cik, "entity": ent, "taxonomy": tax, "concept": c, "unit": unit,
                                         "value": exact(v.get("val")), "start": v.get("start"), "end": v.get("end"),
                                         "fy": v.get("fy"), "fp": v.get("fp"), "form": v.get("form"), "filed": fl,
                                         "accn": v.get("accn"), "frame": v.get("frame")})
                            if fl > maxf: maxf = fl
            if len(rows) >= CHUNK: flush()
            if i % 2000 == 0: log.info("%s sociétés lues", i)
    flush(); os.remove(tmp)
    run.state["last_filed"] = maxf; run.obs_max = maxf                  # fraîcheur = date du dernier dépôt, pas la fin de période
    run.notes.append(f"faits déposés jusqu'au {maxf} (relecture depuis {since or 'l’origine'})")

if __name__ == "__main__":
    main("sec_facts", collect)
