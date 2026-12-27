"""Screeners quotidiens (règles quantitatives, sans IA).
CONFIDENTIALITÉ : ils contiennent des cours Yahoo/CoinGecko (pas de redistribution) → jamais dans le dépôt public.
Sorties : R2 reports/screeners/<date>.md + out/screeners/<date>.md (poussé ensuite dans le coffre privé « cerveau » par le workflow).
Règles :
  - cours AJUSTÉS (dividendes, divisions) pour toutes les variations ; cours brut affiché pour information ;
  - profondeur minimale : 22 séances pour les variations courtes, 250 pour tout ce qui touche aux 52 semaines ;
  - liquidité : 5 M€ de volume échangé moyen sur 20 séances, converti en euros (taux BCE du dernier jour connu) ;
  - une baisse de cours n'est PAS une sous-valorisation : la section « baisses » ne regarde que le prix."""
import pathlib
from mdata.db import connect, years_glob
from mdata.storage import Store
from mdata.util import today, log

MIN_COURT, MIN_52S, LIQ_EUR = 22, 250, 5e6
# suffixe Yahoo → devise de cotation (GBX = pence) ; sans suffixe = USD
SUFFIXES = {".PA": "EUR", ".AS": "EUR", ".BR": "EUR", ".LS": "EUR", ".DE": "EUR", ".F": "EUR", ".MI": "EUR", ".MC": "EUR", ".HE": "EUR",
            ".VI": "EUR", ".IR": "EUR", ".OL": "NOK", ".ST": "SEK", ".CO": "DKK", ".L": "GBX", ".SW": "CHF", ".TO": "CAD", ".HK": "HKD",
            ".T": "JPY", ".AX": "AUD", ".WA": "PLN", ".IC": "ISK"}

def currency_case():
    w = " ".join(f"WHEN ticker LIKE '%{k}' THEN '{v}'" for k, v in SUFFIXES.items())
    return f"CASE {w} ELSE 'USD' END"

def table(rows, cols):
    if not rows: return ["_aucun_"]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    def f(x):
        if not isinstance(x, float): return str(x)
        return f"{x:.1f}" if abs(x) >= 10 or x == 0 else f"{x:.4g}"      # petits cours lisibles (0.0123, 0.000045)
    for r in rows: out.append("| " + " | ".join(f(x) for x in r) + " |")
    return out

def run():
    con, root = connect(); y = int(today()[:4])
    pg = years_glob(root, "prices_daily", [y - 2, y - 1, y])
    fx = years_glob(root, "fx_ecb", [y - 1, y])
    con.execute(f"""CREATE VIEW p AS SELECT ticker, CAST(date AS DATE) d, close, coalesce(adj_close, close) px, volume
        FROM read_parquet({pg}, union_by_name=true)
        WHERE ticker NOT LIKE '^%' AND ticker NOT LIKE '%=%' AND close > 0
        QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1""")
    con.execute(f"""CREATE TABLE fx AS SELECT currency, CAST(rate AS DOUBLE) rate FROM read_parquet({fx}, union_by_name=true)
        QUALIFY row_number() OVER (PARTITION BY currency ORDER BY date DESC, collected_at DESC)=1""")
    con.execute(f"""CREATE TABLE m AS
        WITH b AS (SELECT p.*, {currency_case()} cur FROM p),
        e AS (SELECT b.*, CASE WHEN cur='EUR' THEN 1.0 WHEN cur='GBX' THEN 1.0/(100*(SELECT rate FROM fx WHERE currency='GBP'))
                               ELSE 1.0/(SELECT rate FROM fx WHERE currency=b.cur) END eur_per_unit FROM b)
        SELECT * FROM (SELECT ticker, cur, d, close, px,
            px/lag(px,1) OVER w-1 r1, px/lag(px,5) OVER w-1 r5, px/lag(px,21) OVER w-1 r21,
            max(px) OVER (PARTITION BY ticker ORDER BY d ROWS 251 PRECEDING) hi52,
            min(px) OVER (PARTITION BY ticker ORDER BY d ROWS 251 PRECEDING) lo52,
            avg(close*volume*eur_per_unit) OVER (PARTITION BY ticker ORDER BY d ROWS 19 PRECEDING) dv20_eur,
            volume/nullif(avg(volume) OVER (PARTITION BY ticker ORDER BY d ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING),0) vr,
            count(*) OVER (PARTITION BY ticker) n_obs,
            row_number() OVER (PARTITION BY ticker ORDER BY d DESC) rn
            FROM e WINDOW w AS (PARTITION BY ticker ORDER BY d))
        WHERE rn=1 AND d >= current_date - 6 AND dv20_eur > {LIQ_EUR} AND n_obs >= {MIN_COURT}""")
    last = con.execute(f"SELECT max(d), count(*), sum(n_obs >= {MIN_52S}) FROM m").fetchone()
    L = ["---", "type: compte-rendu", "agent: marches-data", f"maj: {today()}", "---", f"# Screeners — {today()}", "",
         f"Dernière séance : **{last[0]}** · {last[1]} titres liquides (≥ 5 M€/jour en moyenne sur 20 séances, convertis au taux BCE), "
         f"dont {last[2]} avec au moins {MIN_52S} séances d'historique. Variations calculées sur cours ajustés. Règles simples, pas des recommandations.", ""]
    H = f"n_obs >= {MIN_52S}"
    sections = [
        ("Plus fortes hausses (1 séance)", "SELECT ticker, cur, close, 100*r1, 100*r5, dv20_eur/1e6 FROM m ORDER BY r1 DESC LIMIT 20", ["Titre", "Devise", "Cours", "1 j %", "5 j %", "Volume M€/j"]),
        ("Plus fortes baisses (1 séance)", "SELECT ticker, cur, close, 100*r1, 100*r5, dv20_eur/1e6 FROM m ORDER BY r1 ASC LIMIT 20", ["Titre", "Devise", "Cours", "1 j %", "5 j %", "Volume M€/j"]),
        ("Plus haut sur 52 semaines atteint", f"SELECT ticker, cur, close, 100*r21 FROM m WHERE {H} AND px >= hi52 ORDER BY r21 DESC LIMIT 30", ["Titre", "Devise", "Cours", "1 mois %"]),
        ("Plus bas sur 52 semaines atteint", f"SELECT ticker, cur, close, 100*r21 FROM m WHERE {H} AND px <= lo52 ORDER BY r21 ASC LIMIT 30", ["Titre", "Devise", "Cours", "1 mois %"]),
        ("Volumes anormaux (> 3 fois la moyenne 20 séances)", "SELECT ticker, cur, close, vr, 100*r1 FROM m WHERE vr > 3 ORDER BY vr DESC LIMIT 25", ["Titre", "Devise", "Cours", "× volume", "1 j %"]),
        ("Baisses de cours : plus de 40 % sous le plus haut 52 s, rebond sur 5 séances — signal de PRIX uniquement, ce n'est pas une sous-valorisation",
         f"SELECT ticker, cur, close, 100*(px/hi52-1), 100*r5 FROM m WHERE {H} AND px/hi52 < 0.6 AND r5 > 0 ORDER BY px/hi52 LIMIT 25", ["Titre", "Devise", "Cours", "vs plus haut %", "5 j %"]),
    ]
    for title, sql, cols in sections:
        L += [f"## {title}"] + table(con.execute(sql).fetchall(), cols) + [""]
    L += ["## Sous-valorisation fondamentale", "_À venir : demande de rapprocher cours et comptes (SEC, puis émetteurs européens) — PER, EV/EBITDA, rendement du flux de trésorerie. "
          "Une baisse de cours seule ne dit rien de la valorisation._", ""]
    try:
        cm = f"{root}/curated/crypto_markets/year={y}/{today()}.parquet"
        rows = con.execute(f"""SELECT symbol, name, current_price, price_change_percentage_24h_in_currency, price_change_percentage_7d_in_currency
            FROM read_parquet('{cm}') WHERE market_cap_rank <= 200 ORDER BY abs(price_change_percentage_24h_in_currency) DESC LIMIT 20""").fetchall()
        L += ["## Crypto (200 premières capitalisations) : plus forts mouvements 24 h"] + table(rows, ["Symbole", "Nom", "Cours $", "24 h %", "7 j %"])
    except Exception as e:
        log.warning("crypto indisponible : %s", e)
    txt = "\n".join(L) + "\n"
    Store().put_bytes(f"reports/screeners/{today()}.md", txt.encode(), "text/markdown")
    out = pathlib.Path("out/screeners"); out.mkdir(parents=True, exist_ok=True)
    (out / f"{today()}.md").write_text(txt)

if __name__ == "__main__":
    run()
