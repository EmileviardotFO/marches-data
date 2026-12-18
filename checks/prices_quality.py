"""Qualification des cours quotidiens — LECTURE SEULE de prices_daily, aucun collecteur ni modèle modifié.
  1. clôtures provisoires servies aujourd'hui comme définitives ;
  2. variations > 50 % du rapport de santé, classées par cause ;
  3. qualification de chaque historique sur trois ans (A, B, C, D) avec motifs.
Détail par titre : R2 privé, jeux price_extremes et price_qualification. Journaux publics : comptages uniquement, jamais de cours.
Usage : python -m checks.prices_quality [--dry-run]"""
import argparse, json
from mdata.db import connect, years_glob
from mdata.prices import create_views
from mdata.util import now_utc, today

EXTREME, WINDOW_DAYS, GAP_DAYS = 0.5, 10, 7
PANEL = ("ETN", "AVGO", "ISRG", "^GSPC")

# Ordre = priorité : la première cause vérifiée l'emporte. Les quatre premières sont des défauts de données.
CAUSES = ["provisoire", "melange_millesimes", "trou_de_cotation", "aller_retour", "operation_sur_titre",
          "bon_ou_droit", "cours_sous_1", "peu_liquide", "a_verifier"]

EXTREMES_SQL = f"""CREATE OR REPLACE TEMP TABLE extremes AS
WITH s AS (SELECT ticker, d, close, volume, is_final, lag(close) OVER w prev, lag(d) OVER w prev_d, lag(is_final) OVER w prev_final,
                  lead(close) OVER w nxt, avg(close*volume) OVER (PARTITION BY ticker ORDER BY d ROWS 19 PRECEDING) dv20
           FROM px_served WINDOW w AS (PARTITION BY ticker ORDER BY d)),
x AS (SELECT * FROM s WHERE abs(close/prev-1) > {EXTREME} AND d >= CAST(? AS DATE) - {WINDOW_DAYS}),
j AS (SELECT x.*, r.ret, r.ret_adj, r.run_id IS NOT NULL same_run FROM x
      LEFT JOIN px_ret r ON r.ticker = x.ticker AND r.d = x.d AND r.prev_d = x.prev_d)
SELECT ticker, d, prev_d, close/prev-1 AS variation, ret, ret_adj, dv20,
  CASE WHEN NOT is_final OR NOT prev_final THEN 'provisoire'
       WHEN same_run AND abs(ret) <= {EXTREME} THEN 'melange_millesimes'
       WHEN d - prev_d > {GAP_DAYS} THEN 'trou_de_cotation'
       WHEN nxt IS NOT NULL AND abs(nxt/prev-1) < 0.2 THEN 'aller_retour'
       WHEN ret_adj IS NOT NULL AND abs(ret_adj) <= {EXTREME} THEN 'operation_sur_titre'
       WHEN regexp_matches(ticker, '-(WT|WS|W|R|RT|U|UN)[A-Z]*$') OR regexp_matches(ticker, '^[A-Z]{{4}}[WRU]$') THEN 'bon_ou_droit'
       WHEN least(close, prev) < 1 THEN 'cours_sous_1'
       WHEN coalesce(dv20, 0) < 1e5 THEN 'peu_liquide'
       ELSE 'a_verifier' END AS cause
FROM j"""

# Calendrier de référence : séances de ^GSPC. Il ne vaut que pour les titres cotés aux États-Unis.
QUALIF_SQL = """CREATE OR REPLACE TEMP TABLE qualification AS
WITH cal AS (SELECT d, row_number() OVER (ORDER BY d) k FROM px_final WHERE ticker = '^GSPC' AND d >= CAST(? AS DATE)),
us AS (SELECT * FROM px_final WHERE NOT (ticker LIKE '%.%' OR ticker LIKE '%=%' OR ticker LIKE '^%' OR ticker LIKE '%-USD')
       UNION ALL SELECT * FROM px_final WHERE ticker = '^GSPC'),
base AS (SELECT u.ticker, count(*) seances, min(u.d) premiere, max(u.d) derniere, min(c.k) k0, max(c.k) k1,
                sum(CASE WHEN u.close IS NULL OR u.close <= 0 OR NOT isfinite(u.close) THEN 1 ELSE 0 END) invalides,
                sum(CASE WHEN coalesce(u.volume, 0) = 0 THEN 1 ELSE 0 END) volume_nul
         FROM us u JOIN cal c USING (d) GROUP BY u.ticker),
ret AS (SELECT ticker, sum(CASE WHEN run_id IS NULL THEN 1 ELSE 0 END) jointures,
               sum(CASE WHEN abs(ret_adj) > 0.5 THEN 1 ELSE 0 END) extremes FROM px_ret
        WHERE d >= CAST(? AS DATE) GROUP BY ticker),
m AS (SELECT b.*, coalesce(r.jointures, 0) jointures, coalesce(r.extremes, 0) extremes, (SELECT max(k) FROM cal) kmax,
             round(100.0*seances/(k1-k0+1), 2) completude_pct
      FROM base b LEFT JOIN ret r USING (ticker))
SELECT *, concat_ws(';',
    CASE WHEN invalides > 0 THEN 'cours_invalides' END,
    CASE WHEN completude_pct < 99 THEN 'seances_manquantes' END,
    CASE WHEN kmax - k1 > 2 THEN 'pas_a_jour' END,
    CASE WHEN jointures > 0 THEN 'rendement_non_calculable' END,
    CASE WHEN extremes > 0 THEN 'variation_ajustee_sup_50pct' END,
    CASE WHEN ticker NOT LIKE '^%' AND volume_nul > 0.05*seances THEN 'peu_echange' END) AS motifs,
  CASE WHEN seances < 250 THEN 'D' WHEN motifs <> '' THEN 'C' WHEN seances >= 0.99*kmax THEN 'A' ELSE 'B' END AS classe
FROM m"""


# Les cas « a_verifier » sont confrontés à Tiingo / Twelve Data quand la même paire de séances y figure.
RECOUP_SQL = """WITH c AS (SELECT provider, ticker, TRY_CAST(date AS DATE) d, close FROM {src} WHERE close > 0
    QUALIFY row_number() OVER (PARTITION BY provider, ticker, date ORDER BY collected_at DESC)=1),
v AS (SELECT e.ticker, e.d, bool_or(abs((a.close/b.close-1) - e.variation) <= 0.05) confirme FROM extremes e
      JOIN c a ON a.ticker=e.ticker AND a.d=e.d JOIN c b ON b.ticker=e.ticker AND b.d=e.prev_d AND b.provider=a.provider
      WHERE e.cause='a_verifier' GROUP BY 1, 2)
SELECT count(*) recoupes, count(*) FILTER (WHERE confirme) confirmes FROM v"""


def rows(con, sql, args=None):
    r = con.execute(sql, args or []); n = [c[0] for c in r.description]
    return [dict(zip(n, v)) for v in r.fetchall()]


def analyse(con, source, day):
    """Calcule les tables et renvoie un bilan sans aucun cours ni nom de titre hors panel technique."""
    create_views(con, source)
    start = f"{int(day[:4]) - 2}-01-01"
    con.execute(EXTREMES_SQL, [day]); con.execute(QUALIF_SQL, [start, start])
    out = {"jour": day}
    out["provisoires"] = rows(con, f"""SELECT
        count(*) FILTER (WHERE NOT is_final) servies_provisoires,
        count(*) FILTER (WHERE NOT is_final AND d < CAST(? AS DATE)) dont_seances_passees,
        count(*) lignes FROM px_served WHERE d >= CAST(? AS DATE) - 30""", [day, day])[0]
    # Barres qu'un contrôle fondé sur collected_at prendrait à tort pour définitives.
    out["provisoires"]["masquees_par_collected_at"] = rows(con, f"""SELECT count(*) n FROM px_raw
        WHERE NOT is_final AND ticker NOT LIKE '%.%' AND ticker NOT LIKE '%=%' AND ticker NOT LIKE '^%'
        AND TRY_CAST(substr(collected_at, 1, 19) AS TIMESTAMP) >= CAST(d AS TIMESTAMP) + INTERVAL 21 HOUR""")[0]["n"]
    out["ecart_provisoire_definitif"] = rows(con, """SELECT count(*) paires, round(100*median(e), 3) ecart_median_pct,
        round(100*quantile_cont(e, 0.95), 2) p95_pct, count(*) FILTER (WHERE e > 0.01) sup_1pct FROM
        (SELECT abs(p.close/f.close-1) e FROM px_raw p JOIN px_final f USING (ticker, d) WHERE NOT p.is_final AND p.close > 0 AND f.close > 0)""")[0]
    n = {r["cause"]: r["n"] for r in rows(con, "SELECT cause, count(*) n FROM extremes GROUP BY 1")}
    out["extremes"] = {"total": sum(n.values()), "titres": rows(con, "SELECT count(DISTINCT ticker) n FROM extremes")[0]["n"],
                       "par_cause": {c: n.get(c, 0) for c in CAUSES}}
    out["extremes_lecture_corrigee"] = rows(con, f"""SELECT count(*) FILTER (WHERE abs(ret_adj) > {EXTREME}) n
        FROM px_ret WHERE d >= CAST(? AS DATE) - {WINDOW_DAYS}""", [day])[0]["n"]
    out["historiques"] = {r["classe"]: r["n"] for r in rows(con, "SELECT classe, count(*) n FROM qualification GROUP BY 1 ORDER BY 1")}
    out["motifs_classe_C"] = {r["m"]: r["n"] for r in rows(con, """SELECT m, count(*) n FROM
        (SELECT unnest(string_split(motifs, ';')) m FROM qualification WHERE classe = 'C') GROUP BY 1 ORDER BY 2 DESC""")}
    out["millesimes"] = rows(con, """SELECT count(DISTINCT ticker) FILTER (WHERE c > 0.01) titres_cours_rechelonnes,
        count(DISTINCT ticker) FILTER (WHERE a > 0.0005) titres_ajustes_revises FROM
        (SELECT ticker, d, max(close)/min(close)-1 c, max(adj_close)/min(adj_close)-1 a FROM px_raw
         WHERE is_final AND close > 0 AND adj_close > 0 GROUP BY 1, 2 HAVING count(DISTINCT run_id) > 1)""")[0]
    # Fraîcheur réelle : dernière clôture définitive par titre américain, et apport de chaque passage récent.
    us = "ticker NOT LIKE '%.%' AND ticker NOT LIKE '%=%' AND ticker NOT LIKE '^%' AND ticker NOT LIKE '%-USD'"
    out["derniere_cloture_US"] = {str(r["d"]): r["n"] for r in rows(con, f"""SELECT d, count(*) n FROM
        (SELECT max(d) d FROM px_final WHERE {us} GROUP BY ticker) GROUP BY 1 ORDER BY 1 DESC LIMIT 5""")}
    out["passages_US"] = [f"{r['run']} séance {r['d']} : {r['n']} titres, définitif={r['f']}" for r in rows(con, f"""SELECT
        strftime(run_ts, '%m-%d %H:%M') run, d, count(DISTINCT ticker) n, bool_and(is_final) f FROM px_raw
        WHERE {us} AND run_ts >= CAST(? AS TIMESTAMP) - INTERVAL 3 DAY AND d >= CAST(? AS DATE) - 4 GROUP BY 1, 2 ORDER BY 1, 2""", [day, day])]
    last = rows(con, "SELECT max(d) d FROM px_final WHERE ticker = '^GSPC'")[0]["d"]
    n_us = rows(con, f"SELECT count(DISTINCT ticker) n, count(DISTINCT ticker) FILTER (WHERE d = ?) k FROM px_final WHERE {us} AND d >= CAST(? AS DATE) - 7", [last, day])[0]
    out["fraicheur_US"] = {"derniere_seance": last, "titres_a_jour": n_us["k"], "titres_actifs_7j": n_us["n"],
                           "pct": round(100 * n_us["k"] / n_us["n"], 1) if n_us["n"] else None}
    out["panel"] = rows(con, f"""SELECT ticker, classe, motifs, seances, completude_pct, premiere, derniere FROM qualification
        WHERE ticker IN ({', '.join(repr(t) for t in PANEL)}) ORDER BY 1""")
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true", help="n'écrit rien dans R2"); a = ap.parse_args()
    con, root = connect(); y = int(today()[:4])
    con.execute("SET preserve_insertion_order=false")
    out = analyse(con, f"read_parquet({years_glob(root, 'prices_daily', [y - 2, y - 1, y])}, union_by_name=true)", today())
    try:
        out["a_verifier_recoupement"] = rows(con, RECOUP_SQL.format(src=f"read_parquet({years_glob(root, 'prices_check', [y - 1, y])}, union_by_name=true)"))[0]
    except FileNotFoundError:
        out["a_verifier_recoupement"] = None
    if not a.dry_run:
        from mdata.storage import Store
        st, rid = Store(), now_utc().strftime("%Y%m%dT%H%M%S"); out["ecrits"] = {}
        for table, ds in [("extremes", "price_extremes"), ("qualification", "price_qualification")]:
            df = con.execute(f"SELECT *, CAST(? AS VARCHAR) AS calcule_le FROM {table}", [rid]).df()
            key = f"curated/{ds}/year={y}/{rid}.parquet"
            if len(df):
                st.put_parquet(key, df)
                if len(st.get_parquet(key)) != len(df): raise RuntimeError(f"relecture incomplète : {key}")
            out["ecrits"][ds] = len(df)
        st.put_json("reports/quality/prices_latest.json", out)
    f = out["fraicheur_US"]
    if f["pct"] is not None and f["pct"] < 85:          # signalé sans faire échouer : Yahoo complète en général au passage suivant
        print(f"::warning::clôtures du {f['derniere_seance']} présentes pour {f['pct']} % des titres américains seulement")
    print("QUALITE_COURS " + json.dumps(out, ensure_ascii=False, default=str))
    con.close()


if __name__ == "__main__":
    main()
