"""Lecture sûre des cours : clôtures définitives et rendements cohérents. SQL DuckDB pur, sans écriture ni réseau.

Deux défauts de la lecture simple « dernière collecte par (ticker, date) » :
1. CLÔTURE PROVISOIRE. Un passage pendant la séance enregistre le dernier cours du moment comme une clôture.
   Une barre n'est définitive que si le passage a DÉMARRÉ après la clôture du marché + 30 min. On prend l'heure de démarrage
   (contenue dans run_id) et non collected_at : collected_at est posé à l'écriture, parfois longtemps après le téléchargement.
2. MÉLANGE DE MILLÉSIMES. Yahoo recalcule tout le passé après une division ou un dividende, mais l'incrémental ne rapporte que
   7 jours : l'ancien historique garde l'ancienne échelle, d'où une fausse variation à la jointure.
   Un rendement n'est donc calculé qu'entre deux séances d'un MÊME passage (le plus récent qui contient les deux).

Les heures limites sont en UTC fixe, calées sur l'heure d'hiver : prudentes d'une heure en été, sans calcul de fuseau."""

# Minutes après 00:00 UTC du jour de cotation à partir desquelles la barre est définitive.
US, EUROPE, NEXT_DAY = 21 * 60 + 30, 17 * 60, 24 * 60 + 30
EU_SUFFIXES = (".PA", ".AS", ".BR", ".LS", ".DE", ".F", ".MI", ".MC", ".HE", ".VI", ".IR", ".OL", ".ST", ".CO", ".L", ".SW", ".WA", ".IC")
EU_INDICES = ("^STOXX50E", "^FCHI", "^GDAXI", "^FTSE")
US_INDICES = ("^GSPC", "^NDX")


def _list(values):
    return ", ".join(f"'{v}'" for v in values)


def final_after_sql():
    """Par défaut (contrats à terme, devises, crypto, place inconnue) : lendemain 00:30 UTC."""
    eu = " OR ".join(f"ticker LIKE '%{s}'" for s in EU_SUFFIXES)
    return (f"CASE WHEN ticker IN ({_list(EU_INDICES)}) OR {eu} THEN {EUROPE} "
            f"WHEN ticker IN ({_list(US_INDICES)}) THEN {US} "
            f"WHEN ticker LIKE '^%' OR ticker LIKE '%=%' OR ticker LIKE '%.%' OR ticker LIKE '%-USD' THEN {NEXT_DAY} ELSE {US} END")


def create_views(con, source):
    """source : relation SQL (read_parquet(...) ou table) au schéma prices_daily.
    px_raw    toutes les versions, avec is_final ;
    px_served ce que renvoie la lecture simple actuelle (dernière collecte) ;
    px_final  dernière version DÉFINITIVE de chaque séance ;
    px_ret    rendements d'une séance à la précédente, dans un même passage (ret : cours brut, ret_adj : ajusté)."""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE px_raw AS
        WITH s AS (SELECT ticker, TRY_CAST(date AS DATE) d, close, adj_close, volume, run_id, collected_at,
                          try_strptime(substr(run_id, 1, 15), '%Y%m%dT%H%M%S') run_ts FROM {source})
        SELECT *, coalesce(run_ts >= CAST(d AS TIMESTAMP) + to_minutes(CAST({final_after_sql()} AS BIGINT)), false) is_final
        FROM s WHERE d IS NOT NULL""")
    con.execute("""CREATE OR REPLACE TEMP TABLE px_served AS SELECT * FROM px_raw
        QUALIFY row_number() OVER (PARTITION BY ticker, d ORDER BY collected_at DESC)=1""")
    con.execute("""CREATE OR REPLACE TEMP TABLE px_final AS SELECT * FROM px_raw WHERE is_final
        QUALIFY row_number() OVER (PARTITION BY ticker, d ORDER BY run_ts DESC, collected_at DESC)=1""")
    con.execute("""CREATE OR REPLACE TEMP TABLE px_ret AS
        WITH one AS (SELECT * FROM px_raw WHERE is_final AND close > 0
                     QUALIFY row_number() OVER (PARTITION BY ticker, d, run_id ORDER BY collected_at DESC)=1),
        pairs AS (SELECT ticker, d, run_ts, run_id, lag(d) OVER w prev_d, close/lag(close) OVER w - 1 ret,
                         CASE WHEN adj_close > 0 AND lag(adj_close) OVER w > 0 THEN adj_close/lag(adj_close) OVER w - 1 END ret_adj
                  FROM one WINDOW w AS (PARTITION BY ticker, run_id ORDER BY d)),
        seq AS (SELECT ticker, d, lag(d) OVER (PARTITION BY ticker ORDER BY d) prev_d FROM px_final WHERE close > 0)
        SELECT s.ticker, s.d, s.prev_d, p.ret, p.ret_adj, p.run_id
        FROM seq s LEFT JOIN pairs p ON p.ticker = s.ticker AND p.d = s.d AND p.prev_d = s.prev_d
        WHERE s.prev_d IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY s.ticker, s.d ORDER BY p.run_ts DESC NULLS LAST)=1""")
