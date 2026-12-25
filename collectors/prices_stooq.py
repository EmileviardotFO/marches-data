"""Stooq — seconde source de cours gratuite, pour RECOUPER Yahoo (pas pour le remplacer).
Chaque jour : un échantillon de titres (liste fixe des plus suivis + tirage tournant dans l'univers US), historique quotidien,
puis comparaison des clôtures avec Yahoo sur les dates communes. Licence : usage personnel → stockage privé R2.
Depuis le printemps 2026, Stooq exige une clé gratuite, obtenue en recopiant un captcha : secret STOOQ_KEY. Le 25/12/2026, il
commence aussi par vérifier que le visiteur est un navigateur, y compris sur ses pages : rien ne prouve encore que la clé suffise à un serveur.
Mesures : nombre de titres comparés, écart médian, titres en désaccord de plus de 2 % sur la dernière séance commune."""
import io, os, time, random
import pandas as pd
from mdata.run import main, write_by_year
from mdata.db import connect, years_glob
from mdata.util import http_get, today, log

URL = "https://stooq.com/q/d/l/"
FIXED = ["aapl", "msft", "nvda", "amzn", "googl", "meta", "tsla", "brk-b", "jpm", "v", "xom", "jnj", "wmt", "ko", "mcd", "spy", "qqq"]

def schema():
    import pyarrow as pa
    return pa.schema([("date", pa.string()), ("ticker", pa.string())] + [(c, pa.float64()) for c in ["open", "high", "low", "close", "volume"]] +
                     [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

def sample(run, n):
    st = run.store
    keys = sorted(k for k, _ in st.list("curated/sec_tickers/"))
    pool = st.get_parquet(keys[-1])["ticker"].dropna().astype(str).str.lower().tolist() if keys else []
    rnd = random.Random(today())                                     # tirage différent chaque jour, reproductible
    return list(dict.fromkeys(FIXED + rnd.sample(pool, min(n, len(pool)))))

def reason(txt):
    """Ce que Stooq a répondu à la place des cours, en clair."""
    low = txt.lower()
    if "verify your browser" in low: return "Stooq vérifie que le visiteur est un navigateur et refuse ce programme (on ne contourne pas ce contrôle)"
    if "apikey" in low or "captcha" in low: return "Stooq demande une clé : STOOQ_KEY absente, fausse ou expirée"
    if "<html" in low or "<!doctype" in low: return "Stooq répond par une page web, pas par des cours"
    if "limit" in low: return "quota quotidien de Stooq atteint"
    return "réponse inattendue de Stooq : " + txt[:80].replace("\n", " ")

def fetch(t, start):
    key = os.environ.get("STOOQ_KEY", "").strip()
    try:
        r = http_get(URL, params={"s": f"{t}.us", "i": "d", "d1": start.replace("-", ""), "d2": today().replace("-", ""), "apikey": key}, timeout=15, tries=1)
    except Exception as e:                                           # l'adresse d'une erreur réseau contient la clé : elle ne sort pas d'ici
        raise RuntimeError(str(e).replace(key, "***") if key else str(e)) from None
    txt = r.text
    if not txt.lower().startswith("date"): raise ValueError(reason(txt))
    df = pd.read_csv(io.StringIO(txt)); df.columns = [c.lower() for c in df.columns]
    df["ticker"] = t.upper().replace("-", "-")
    return df

def collect(run, mode, args):
    n = args.limit or (300 if mode == "incremental" else 1000)
    if not os.environ.get("STOOQ_KEY", "").strip():
        raise RuntimeError("STOOQ_KEY absente (Settings > Secrets > Actions) : Stooq ne livre plus rien sans clé")
    start = "1990-01-01" if mode == "backfill" else (pd.Timestamp.today() - pd.Timedelta(days=30)).date().isoformat()
    tick = sample(run, n); frames, errs = [], {}
    try:                                                              # sonde : si Stooq refuse, on s'arrête tout de suite
        frames.append(fetch("aapl", start))
    except Exception as e:
        raise RuntimeError(f"Stooq inaccessible ou refuse les téléchargements : {e}")
    budget = time.time() + 60 * 20
    for t in tick[1:]:
        if time.time() > budget: errs[t] = "budget de temps"; continue
        try: frames.append(fetch(t, start))
        except Exception as e: errs[t] = str(e)[:80]
        time.sleep(0.5)
    if len(errs) > 0.8 * len(tick):
        raise RuntimeError(f"Stooq refuse presque tout ({len(errs)}/{len(tick)}) — exemple : {next(iter(errs.values()))}")
    df = pd.concat(frames) if frames else pd.DataFrame()
    if not df.empty:
        df = df.reindex(columns=["date", "ticker", "open", "high", "low", "close", "volume"])
        for c in ["open", "high", "low", "close", "volume"]: df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
        write_by_year(run, "prices_stooq", run.stamp(df, URL, today()), "date", schema=schema())
    run.metrics["coverage_pct"] = round(100 * (len(tick) - len(errs)) / len(tick), 1)
    # Recoupement avec Yahoo (clôtures brutes, dernière séance commune de chaque titre)
    try:
        con, root = connect(); y = int(today()[:4])
        con.register("s", df[["date", "ticker", "close"]])
        cmp = con.execute(f"""WITH yh AS (SELECT ticker, date, close, adj_close FROM read_parquet({years_glob(root, 'prices_daily', [y])}, union_by_name=true)
                QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1),
            j AS (SELECT s.ticker, s.date, s.close sc, yh.close yc, least(abs(s.close/yh.close-1), coalesce(abs(s.close/yh.adj_close-1), 9)) dev FROM s JOIN yh ON yh.ticker = s.ticker AND yh.date = s.date),
            last AS (SELECT * FROM j QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY date DESC)=1)
            SELECT count(*), median(dev)*100, sum(dev > 0.02), string_agg(CASE WHEN dev > 0.02 THEN ticker END, ', ')
            FROM last WHERE yc > 0""").fetchone()
        run.metrics.update({"recoupes": cmp[0], "ecart_median_pct": round(cmp[1] or 0, 3), "desaccords_2pct": cmp[2] or 0, "exemples_desaccord": (cmp[3] or "")[:300]})
        run.notes.append(f"{len(tick) - len(errs)}/{len(tick)} titres Stooq · {cmp[0]} recoupés avec Yahoo · écart médian {round(cmp[1] or 0, 3)} % · {cmp[2] or 0} en désaccord > 2 %")
    except Exception as e:
        log.warning("recoupement impossible : %s", e); run.notes.append(f"{len(tick) - len(errs)}/{len(tick)} titres Stooq · recoupement impossible")

if __name__ == "__main__":
    main("prices_stooq", collect)
