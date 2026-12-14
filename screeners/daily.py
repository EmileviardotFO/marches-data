"""Screeners quotidiens (règles quantitatives, sans IA). Écrit docs/rapports/screeners/<date>.md.
Liquidité minimale : 5 M de volume moyen échangé sur 20 jours (en devise du titre)."""
import pathlib
from mdata.db import connect, years_glob
from mdata.util import today, log

def table(rows, cols):
    if not rows: return ["_aucun_"]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows: out.append("| " + " | ".join(f"{x:.1f}" if isinstance(x, float) else str(x) for x in r) + " |")
    return out

def run():
    con, root = connect(); y = int(today()[:4])
    pg = years_glob(root, "prices_daily", [y - 1, y])
    con.execute(f"""CREATE VIEW p AS SELECT ticker, CAST(date AS DATE) d, close, volume FROM read_parquet({pg}, union_by_name=true)
        QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1""")
    con.execute("""CREATE TABLE m AS SELECT * FROM (SELECT ticker, d, close,
        close/lag(close,1) OVER w-1 r1, close/lag(close,5) OVER w-1 r5, close/lag(close,21) OVER w-1 r21,
        max(close) OVER (PARTITION BY ticker ORDER BY d ROWS 251 PRECEDING) hi52,
        min(close) OVER (PARTITION BY ticker ORDER BY d ROWS 251 PRECEDING) lo52,
        avg(close*volume) OVER (PARTITION BY ticker ORDER BY d ROWS 20 PRECEDING) dv20,
        volume/nullif(avg(volume) OVER (PARTITION BY ticker ORDER BY d ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING),0) vr,
        row_number() OVER (PARTITION BY ticker ORDER BY d DESC) rn
        FROM p WINDOW w AS (PARTITION BY ticker ORDER BY d)) WHERE rn=1 AND d >= current_date - 6 AND dv20 > 5e6""")
    last = con.execute("SELECT max(d), count(*) FROM m").fetchone()
    L = [f"# Screeners — {today()}", "", f"Dernière séance : **{last[0]}** · {last[1]} titres liquides analysés. Règles simples, pas des recommandations.", ""]
    sections = [
        ("Plus fortes hausses (1 séance)", "SELECT ticker, close, 100*r1, 100*r5 FROM m ORDER BY r1 DESC LIMIT 20", ["Titre", "Cours", "1 j %", "5 j %"]),
        ("Plus fortes baisses (1 séance)", "SELECT ticker, close, 100*r1, 100*r5 FROM m ORDER BY r1 ASC LIMIT 20", ["Titre", "Cours", "1 j %", "5 j %"]),
        ("Plus haut sur 52 semaines atteint", "SELECT ticker, close, 100*r21 FROM m WHERE close >= hi52 ORDER BY r21 DESC LIMIT 30", ["Titre", "Cours", "1 mois %"]),
        ("Plus bas sur 52 semaines atteint", "SELECT ticker, close, 100*r21 FROM m WHERE close <= lo52 ORDER BY r21 ASC LIMIT 30", ["Titre", "Cours", "1 mois %"]),
        ("Volumes anormaux (> 3 fois la moyenne 20 j)", "SELECT ticker, close, vr, 100*r1 FROM m WHERE vr > 3 ORDER BY vr DESC LIMIT 25", ["Titre", "Cours", "× volume", "1 j %"]),
        ("Fortes décotes : plus de 40 % sous le plus haut 52 s, rebond sur 5 j", "SELECT ticker, close, 100*(close/hi52-1), 100*r5 FROM m WHERE close/hi52 < 0.6 AND r5 > 0 ORDER BY close/hi52 LIMIT 25", ["Titre", "Cours", "vs plus haut %", "5 j %"]),
    ]
    for title, sql, cols in sections:
        L += [f"## {title}"] + table(con.execute(sql).fetchall(), cols) + [""]
    try:
        cm = f"{root}/curated/crypto_markets/year={y}/{today()}.parquet"
        rows = con.execute(f"""SELECT symbol, name, current_price, price_change_percentage_24h_in_currency, price_change_percentage_7d_in_currency
            FROM read_parquet('{cm}') WHERE market_cap_rank <= 200 ORDER BY abs(price_change_percentage_24h_in_currency) DESC LIMIT 20""").fetchall()
        L += ["## Crypto (200 premières capitalisations) : plus forts mouvements 24 h"] + table(rows, ["Symbole", "Nom", "Cours $", "24 h %", "7 j %"])
    except Exception as e:
        log.warning("crypto indisponible : %s", e)
    out = pathlib.Path("docs/rapports/screeners"); out.mkdir(parents=True, exist_ok=True)
    (out / f"{today()}.md").write_text("\n".join(L) + "\n")

if __name__ == "__main__":
    run()
