"""Recoupement des cours Yahoo par DEUX sources indépendantes à clé gratuite (actions US uniquement : leurs plans gratuits ne couvrent pas l'Europe).
  - Tiingo (TIINGO_KEY)          : 50 requêtes/h, 1 000/j, ≈ 500 titres différents/mois → panel FIXE de 450 grandes valeurs US,
                                   45 titres par jour en rotation (chaque titre revu tous les 10 jours ouvrés environ) ;
  - Twelve Data (TWELVEDATA_KEY) : 8 crédits/min, 800/j → les 45 titres Tiingo du jour (pour le vote à trois) + ≈ 200 titres tirés au hasard.
Les 30 derniers jours de chaque titre sont comparés aux clôtures Yahoo (brutes ou ajustées, la plus proche).
Vote : si les deux sources secondaires s'accordent entre elles et contredisent Yahoo de plus de 2 %, l'erreur est attribuée à Yahoo.
Une source sans clé est simplement sautée (pas d'erreur). Licences : usage interne → stockage privé R2, aucune donnée dans les journaux."""
import os, time, random
import pandas as pd
from mdata.run import main, write_by_year
from mdata.db import connect, years_glob
from mdata.util import http_get, today, log

TOL = 0.02

def schema():
    import pyarrow as pa
    return pa.schema([("date", pa.string()), ("ticker", pa.string()), ("provider", pa.string())] +
                     [(c, pa.float64()) for c in ["open", "high", "low", "close", "adj_close", "volume"]] +
                     [(c, pa.string()) for c in ["source", "source_url", "published_at", "collected_at", "run_id"]])

def us_universe(run):
    st = run.store; keys = sorted(k for k, _ in st.list("curated/sec_tickers/"))
    df = st.get_parquet(keys[-1])
    df = df[df["exchange"].astype(str).str.contains("NYSE|Nasdaq", case=False, na=False)] if "exchange" in df.columns else df
    return df["ticker"].dropna().astype(str).str.replace(".", "-", regex=False).tolist()   # même convention que Yahoo (BRK-B)

def panel(run, n=450):
    """Panel fixe Tiingo : les plus gros volumes échangés (moyenne 20 séances) selon Yahoo, figé dans l'état pour respecter le plafond mensuel."""
    p = run.state.get("tiingo_panel")
    if p: return p
    con, root = connect(); y = int(today()[:4])
    us = set(us_universe(run))
    rows = con.execute(f"""SELECT ticker, avg(close*volume) dv FROM read_parquet({years_glob(root, 'prices_daily', [y])}, union_by_name=true)
        WHERE CAST(date AS DATE) >= current_date - 40 GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    p = [t for t, _ in rows if t in us][:n]; run.state["tiingo_panel"] = p
    return p

def tiingo(key, tickers, start, errs):
    out = []
    for t in tickers:
        try:
            r = http_get(f"https://api.tiingo.com/tiingo/daily/{t.lower()}/prices",       # Tiingo écrit brk-b, comme Yahoo
                         params={"startDate": start, "token": key}, timeout=30, tries=2)
        except Exception as e:
            errs[f"tiingo:{t}"] = str(e)[-60:]
            if "429" in str(e):                                               # plafond horaire atteint : on arrête Tiingo pour ce passage
                errs["tiingo:arret"] = "plafond horaire atteint"; break
            time.sleep(1); continue                                           # un titre introuvable ne bloque pas le passage
        for d in r.json():
            out.append({"date": d["date"][:10], "ticker": t, "open": d.get("open"), "high": d.get("high"), "low": d.get("low"),
                        "close": d.get("close"), "adj_close": d.get("adjClose"), "volume": d.get("volume")})
        time.sleep(1)
    return out

def twelvedata(key, tickers, budget_s, errs):
    out, t0 = [], time.time()
    for i in range(0, len(tickers), 8):                               # 8 crédits par minute = 8 titres par minute
        if time.time() - t0 > budget_s: break
        batch = tickers[i:i + 8]; back = {t.replace("-", "."): t for t in batch}   # Twelve Data écrit BRK.B
        try:
            r = http_get("https://api.twelvedata.com/time_series",
                         params={"symbol": ",".join(back), "interval": "1day", "outputsize": 30, "apikey": key}, timeout=60, tries=2)
            j = r.json()
        except Exception as e:
            errs[f"twelvedata:{','.join(batch)}"] = str(e)[-60:]; time.sleep(61); continue
        if isinstance(j, dict) and j.get("status") == "error" and len(batch) > 1 and "code" in j:
            errs[f"twelvedata:lot"] = str(j.get("message"))[:80]; time.sleep(61); continue
        if len(batch) == 1: j = {next(iter(back)): j}
        for sym, v in j.items():
            t = back.get(sym, sym)
            if not isinstance(v, dict) or v.get("status") != "ok": continue
            for d in v.get("values", []):
                out.append({"date": d["datetime"][:10], "ticker": t, "open": d.get("open"), "high": d.get("high"), "low": d.get("low"),
                            "close": d.get("close"), "adj_close": None, "volume": d.get("volume")})
        time.sleep(61)
    return out

def collect(run, mode, args):
    tk, td = os.environ.get("TIINGO_KEY"), os.environ.get("TWELVEDATA_KEY")
    if not tk and not td:
        raise RuntimeError("aucune clé (TIINGO_KEY, TWELVEDATA_KEY) : rien à recouper")
    start = (pd.Timestamp.today() - pd.Timedelta(days=30)).date().isoformat()
    rows, asked, errs = [], {}, {}
    tiingo_today = []
    if tk:
        p = panel(run); k = run.state.get("tiingo_cursor", 0)
        todo = [p[(k + i) % len(p)] for i in range(min(45, len(p)))]; run.state["tiingo_cursor"] = (k + len(todo)) % max(len(p), 1)
        rows += [dict(r, provider="tiingo") for r in tiingo(tk, todo, start, errs)]; asked["tiingo"] = len(todo); tiingo_today = todo
    if td:
        rnd = random.Random(today()); u = us_universe(run)
        # les titres Tiingo du jour d'abord (vote à trois possible), puis un tirage dans tout l'univers US
        todo = list(dict.fromkeys(tiingo_today + rnd.sample(u, min(args.limit or 200, len(u)))))
        rows += [dict(r, provider="twelvedata") for r in twelvedata(td, todo, 25 * 60, errs)]; asked["twelvedata"] = len(todo)
    df = pd.DataFrame(rows)
    if df.empty: raise RuntimeError("aucune donnée renvoyée par les sources de recoupement")
    for c in ["open", "high", "low", "close", "adj_close", "volume"]: df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    write_by_year(run, "prices_check", run.stamp(df, "tiingo + twelvedata", today()), "date", schema=schema())
    got = df.groupby("provider")["ticker"].nunique().to_dict()
    run.metrics["coverage_pct"] = round(100 * sum(got.values()) / max(sum(asked.values()), 1), 1)
    run.metrics.update({f"{p}_titres": got.get(p, 0) for p in asked})
    run.metrics["erreurs"] = len(errs); run.metrics["exemples_erreurs"] = dict(list(errs.items())[:5])
    # Comparaison et vote (dernière séance commune de chaque titre)
    con, root = connect(); y = int(today()[:4]); con.register("c", df)
    r = con.execute(f"""WITH yh AS (SELECT ticker, date, close, adj_close FROM read_parquet({years_glob(root, 'prices_daily', [y])}, union_by_name=true)
            QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1),
        j AS (SELECT c.provider, c.ticker, c.date, c.close sc, least(abs(c.close/yh.close-1), coalesce(abs(c.close/yh.adj_close-1), 9),
                     coalesce(abs(coalesce(c.adj_close, c.close)/yh.adj_close-1), 9)) dev
              FROM c JOIN yh ON yh.ticker = c.ticker AND yh.date = c.date WHERE yh.close > 0),
        last AS (SELECT * FROM j QUALIFY row_number() OVER (PARTITION BY provider, ticker ORDER BY date DESC)=1),
        trio AS (SELECT a.ticker, a.dev da, b.dev db, abs(a.sc/b.sc-1) dab FROM last a JOIN last b ON a.ticker=b.ticker AND a.date=b.date
                 WHERE a.provider='tiingo' AND b.provider='twelvedata')
        SELECT (SELECT count(*) FROM last), (SELECT median(dev)*100 FROM last), (SELECT sum(dev > {TOL}) FROM last),
               (SELECT count(*) FROM trio), (SELECT sum(da > {TOL} AND db > {TOL} AND dab <= {TOL}) FROM trio)""").fetchone()
    run.metrics.update({"recoupes": r[0], "ecart_median_pct": round(r[1] or 0, 3), "desaccords_2pct": int(r[2] or 0),
                        "votes_a_trois": r[3], "erreurs_yahoo_confirmees": int(r[4] or 0)})
    run.notes.append(f"{r[0]} recoupements · écart médian {round(r[1] or 0, 3)} % · {int(r[2] or 0)} désaccords > 2 % · "
                     f"{int(r[4] or 0)} erreurs Yahoo confirmées par les deux sources (sur {r[3]} votes à trois)")

if __name__ == "__main__":
    main("prices_check", collect)
