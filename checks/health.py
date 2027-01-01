"""Rapport de santé quotidien : fraîcheur, couverture, qualité, coûts. Écrit docs/rapports/sante/<date>.md (+ .json)."""
import json, pathlib, datetime as dt
from mdata.storage import Store
from mdata.db import connect, years_glob
from mdata.util import now_utc, today, log

SOURCES = json.loads(pathlib.Path("config/sources.json").read_text())
R2_FREE_GB, R2_FREE_A, CG_FREE = 10, 1_000_000, 10_000

def last_runs(st, src):
    runs = []
    for m in {today()[:7], (now_utc().replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")}:
        b = st.get_bytes(f"manifests/{src}/{m}.jsonl")
        if b: runs += [json.loads(l) for l in b.decode().splitlines() if l.strip()]
    return sorted(runs, key=lambda r: r["started_at"])

def jours_ouvres_depuis(d):
    """Jours ouvrés écoulés depuis la date d'observation d (AAAA-MM-JJ)."""
    import numpy as np
    try: return int(np.busday_count(d[:10], today()))
    except Exception: return None

def q(con, sql):
    try: return con.execute(sql).fetchall()
    except Exception as e: log.warning("requête impossible : %s", e); return None

def build():
    st = Store(); rep = {"date": today(), "sources": {}, "coverage": {}, "quality": {}, "costs": {}, "alerts": []}
    files_month = 0
    for src, cfg in SOURCES.items():
        if cfg.get("actif") is False:
            continue
        runs = last_runs(st, src)
        ok = [r for r in runs if r["status"] == "ok"]; last = runs[-1] if runs else None
        obs = next((r.get("obs_max_date") for r in reversed(runs) if r.get("obs_max_date")), None)
        lag = jours_ouvres_depuis(obs) if obs else None
        files_month += sum(r.get("files", 0) for r in runs if r["started_at"][:7] == today()[:7])
        age = (now_utc() - dt.datetime.fromisoformat(ok[-1]["started_at"])).total_seconds() / 3600 if ok else None
        status = ("jamais exécuté" if not runs else "erreur" if last["status"] == "error" else "partiel" if last["status"] == "partiel"
                  else "périmé" if not cfg.get("manual_only") and age and age > cfg["cadence_hours"] else "ok")
        if status == "ok" and lag is not None and "fraicheur_jours_ouvres" in cfg and lag > cfg["fraicheur_jours_ouvres"]:
            status = f"observations anciennes ({lag} j ouvrés)"           # le collecteur tourne mais la source ne livre plus de données récentes
        rep["sources"][src] = {"statut": status, "dernière réussite": ok[-1]["started_at"] if ok else None, "âge (h)": round(age, 1) if age else None,
                               "lignes (dernier)": ok[-1]["rows"] if ok else 0,
                               "dernier passage": (last or {}).get("started_at"),
                               "mode dernier passage": (last or {}).get("mode"),
                               "statut dernier passage": (last or {}).get("status"),
                               "lignes dernier passage": (last or {}).get("rows"),
                               "derniere reussite par mode": {m: next((r["started_at"] for r in reversed(ok) if r.get("mode") == m), None)
                                                              for m in ("incremental", "backfill")},
                               "Mo vérifiés (dernier)": round((last or {}).get("bytes_verified", 0) / 1e6, 1), "dernière observation": obs,
                               "mesures": (last or {}).get("metrics", {}), "erreur": last.get("error") if last and last["status"] in ("error", "partiel") else None,
                               "notes": (ok[-1].get("notes") if ok else [])}
        if status != "ok": rep["alerts"].append(f"{src} : {status}")
    con, root = connect(); y = int(today()[:4])
    pg = years_glob(root, "prices_daily", [y - 1, y])
    sel = f"(SELECT * FROM read_parquet({pg}, union_by_name=true) QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1)"
    univ = (st.get_json("state/prices_yahoo.json", {}) or {}).get("universe")
    r = q(con, f"SELECT count(DISTINCT ticker) FROM {sel} WHERE CAST(date AS DATE) >= current_date - 6")
    rep["coverage"]["actions/ETF avec un cours < 7 jours"] = f"{r[0][0] if r else '?'} / {univ or '?'}"
    for name, key in [("instruments UE référencés (FIRDS)", "firds"), ("sociétés US référencées (SEC)", "sec_tickers")]:
        s = st.get_json(f"state/{key}.json", {}) or {}; rep["coverage"][name] = s.get("instruments") or s.get("count") or "?"
    cg = st.get_json("state/coingecko.json", {}) or {}
    rep["coverage"]["crypto : backfill 365 j"] = f"{len(cg.get('backfilled', []))} / {len(cg.get('top_ids', []))}"
    r = q(con, f"""SELECT count(*), sum(close IS NULL OR close<=0),
        sum(abs(close/prev-1)>0.5) FROM (SELECT close, lag(close) OVER (PARTITION BY ticker ORDER BY date) prev, date FROM {sel})
        WHERE CAST(date AS DATE) >= current_date - 10""")
    if r: rep["quality"] = {"lignes de cours (10 j)": r[0][0], "cours nuls ou négatifs": r[0][1], "variations > 50 % en un jour (à vérifier)": r[0][2]}
    size = sum(s for _, s in st.list("")) / 1e9
    rep["costs"] = {"R2 stockage": f"{size:.2f} Go / {R2_FREE_GB} Go gratuits", "R2 écritures du mois (≈)": f"{files_month} / {R2_FREE_A:,}".replace(",", " "),
                    "CoinGecko appels du mois": f"{cg.get('calls', {}).get(today()[:7], 0)} / {CG_FREE}", "GitHub Actions": "0 $ (dépôt public)"}
    if size > 0.8 * R2_FREE_GB: rep["alerts"].append("R2 : plus de 80 % du quota gratuit")
    if cg.get("calls", {}).get(today()[:7], 0) > 0.85 * CG_FREE: rep["alerts"].append("CoinGecko : plus de 85 % du quota mensuel")
    return rep

def to_md(rep):
    # propriétés Obsidian : la note est recopiée dans le coffre « Cerveau » (règles : son AGENTS.md)
    L = ["---", "type: suivi", "agent: marches-data", f"maj: {rep['date']}", "---", f"# Santé des données — {rep['date']}", ""]
    L += ["**Alertes** : " + ("aucune" if not rep["alerts"] else "; ".join(rep["alerts"])), "", "## Sources", "| Source | Statut | Dernière réussite | Dernière observation | Lignes (dernier succès) | Mo vérifiés (dernier passage) | Détail |", "|---|---|---|---|---|---|---|"]
    for s, v in rep["sources"].items():
        L.append(f"| {s} | {v['statut']} | {(v['dernière réussite'] or '—')[:16]} | {v['dernière observation'] or '—'} | {v['lignes (dernier)']} | {v['Mo vérifiés (dernier)']} | {v['erreur'] or '; '.join(v['notes'] or [])} |")
    L += ["", "## Derniers passages (distincts des derniers succès)", "| Source | Passage UTC | Mode | Statut | Lignes | Dernier succès incrémental | Dernier succès backfill |", "|---|---|---|---|---:|---|---|"]
    for s, v in rep["sources"].items():
        modes = v.get("derniere reussite par mode", {})
        L.append(f"| {s} | {v.get('dernier passage') or 'ND'} | {v.get('mode dernier passage') or 'ND'} | {v.get('statut dernier passage') or 'ND'} | {v.get('lignes dernier passage') if v.get('lignes dernier passage') is not None else 'ND'} | {modes.get('incremental') or 'ND'} | {modes.get('backfill') or 'ND'} |")
    if any(v.get("mode dernier passage") == "backfill" and v.get("statut dernier passage") == "partiel" for v in rep["sources"].values()):
        L += ["", "Historique partiel. Consulter séparément la dernière réussite incrémentale et la dernière observation avant utilisation."]
    for sec, title in [("coverage", "Couverture"), ("quality", "Qualité"), ("costs", "Coûts")]:
        L += ["", f"## {title}"] + [f"- {k} : **{v}**" for k, v in rep[sec].items()]
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    rep = build(); out = pathlib.Path("docs/rapports/sante"); out.mkdir(parents=True, exist_ok=True)
    (out / f"{rep['date']}.md").write_text(to_md(rep)); (out / f"{rep['date']}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str))
    log.info("Rapport de santé écrit")
