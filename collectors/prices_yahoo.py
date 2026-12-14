"""Cours quotidiens (Yahoo Finance via yfinance) — première source de cours, gratuite mais non officielle.
Licence : usage personnel, pas de redistribution → stockage privé R2 uniquement, jamais dans le dépôt public.
Univers : tickers SEC (actions US) + config/extra_tickers.txt (Europe, ETF, indices…).
incrémental : 7 derniers jours de tous les tickers (les doublons sont écartés à la lecture).
backfill : tout l'historique, par tranches (--limit tickers par exécution), reprise là où on s'est arrêté."""
import time, pathlib
import pandas as pd
from mdata.run import main, write_by_year
from mdata.util import today, log

SRC = "https://finance.yahoo.com (yfinance)"

def universe(run):
    st = run.store
    keys = sorted(k for k, _ in st.list("curated/sec_tickers/"))
    tick = []
    if keys:
        df = st.get_parquet(keys[-1]); tick = df["ticker"].dropna().astype(str).str.replace(".", "-", regex=False).tolist()
    extra = pathlib.Path("config/extra_tickers.txt")
    if extra.exists():
        tick += [l.strip() for l in extra.read_text().splitlines() if l.strip() and not l.startswith("#")]
    return sorted(set(tick))

def download(tickers, period):
    import yfinance as yf
    d = yf.download(tickers, period=period, interval="1d", group_by="ticker", auto_adjust=False, threads=True, progress=False)
    if d is None or d.empty: return pd.DataFrame()
    if not isinstance(d.columns, pd.MultiIndex):
        d.columns = pd.MultiIndex.from_product([[tickers[0]], d.columns])
    out = d.stack(level=0, future_stack=True).reset_index()
    out.columns = [str(c).lower().replace(" ", "_") for c in out.columns]
    out = out.rename(columns={"level_1": "ticker", "ticker": "ticker"})
    if "date" not in out.columns: out = out.rename(columns={out.columns[0]: "date"})
    out = out.dropna(subset=["close"])
    out["date"] = pd.to_datetime(out["date"]).dt.date.astype(str)
    return out[[c for c in ["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"] if c in out.columns]]

def collect(run, mode, args):
    tick = universe(run)
    if not tick: raise RuntimeError("Univers vide : lancer d'abord sec_tickers")
    if mode == "incremental":
        todo, period = tick, "7d"
    else:
        done = set(run.state.get("backfilled", []))
        todo = [t for t in tick if t not in done][: (args.limit or 1500)]; period = "max"
        if not todo: run.notes.append("backfill terminé"); return
    frames, failed = [], 0
    for i in range(0, len(todo), 200):
        chunk = todo[i:i + 200]
        try:
            df = download(chunk, period)
            frames.append(df)
        except Exception as e:
            failed += len(chunk); log.warning("lot %s en échec : %s", i, e)
        time.sleep(2)
        if mode == "backfill" and frames and sum(len(f) for f in frames) > 2_000_000:
            write_by_year(run, "prices_daily", run.stamp(pd.concat(frames), SRC, today()), "date", name=f"{run.id}-{i}"); frames = []
    if frames:
        write_by_year(run, "prices_daily", run.stamp(pd.concat(frames), SRC, today()), "date")
    if mode == "backfill":
        run.state["backfilled"] = sorted(set(run.state.get("backfilled", [])) | set(todo))
    run.state["universe"] = len(tick)
    run.notes.append(f"{len(todo)} tickers demandés, {failed} en échec, univers {len(tick)}")

if __name__ == "__main__":
    main("prices_yahoo", collect)
