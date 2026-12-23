"""Cours quotidiens (Yahoo Finance via yfinance) — première source de cours, gratuite mais non officielle.
Licence : usage personnel, pas de redistribution → stockage privé R2 uniquement, jamais dans le dépôt public.
Univers : tickers SEC (actions US) + config/extra_tickers.txt (Europe, ETF, indices…).
incrémental : 7 derniers jours de tous les tickers (les doublons sont écartés à la lecture).
backfill : tout l'historique, par tranches (--limit tickers par exécution), reprise là où on s'est arrêté."""
import os, time, pathlib
import pandas as pd
from mdata.run import main, write_by_year
from mdata.util import today, log
from mdata.quality import update_failures, is_presumed_unknown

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

import pyarrow as pa
SCHEMA = pa.schema([("date", pa.string()), ("ticker", pa.string()), ("open", pa.float64()), ("high", pa.float64()), ("low", pa.float64()),
                    ("close", pa.float64()), ("adj_close", pa.float64()), ("volume", pa.float64()),
                    ("source", pa.string()), ("source_url", pa.string()), ("published_at", pa.string()), ("collected_at", pa.string()), ("run_id", pa.string())])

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
    out = out.reindex(columns=["date", "ticker", "open", "high", "low", "close", "adj_close", "volume"])
    for c in ["open", "high", "low", "close", "adj_close", "volume"]: out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    return out

def collect(run, mode, args):
    tick = universe(run)
    if not tick: raise RuntimeError("Univers vide : lancer d'abord sec_tickers")
    day = today(); fails = run.state.setdefault("fails", {})
    skip = {t for t in tick if is_presumed_unknown(fails.get(t), day)}
    if mode == "incremental":
        todo, period = [t for t in tick if t not in skip], "7d"
    else:
        done = set(run.state.get("backfilled", []))
        pending = [t for t in tick if t not in done and t not in skip]
        # Rotation des candidats non traites pour eviter de bloquer sur le meme lot.
        cursor = run.state.get("backfill_cursor", "")
        pending = [t for t in pending if t > cursor] + [t for t in pending if t <= cursor]
        todo = pending[: (args.limit or 1500)]; period = "max"
        if not todo:
            still_pending = set(tick) - done
            run.notes.append("backfill: aucun candidat actuellement eligible" if still_pending else "backfill: tous les titres ont deja renvoye des donnees (profondeur non certifiee)")
            run.metrics.update({"coverage_pct": 0.0 if still_pending else 100.0, "demandes": 0, "restant_backfill": len(still_pending)})
            return
    frames, got, missing, throttled = [], set(), [], set()
    stopped = False
    dates_by_ticker = {}
    deadline = time.time() + 60 * float(os.environ.get("BUDGET_MIN", 100 if mode == "incremental" else 130))   # marge sous les 120 / 150 min des workflows
    part = [0]

    def flush():
        if frames:
            write_by_year(run, "prices_daily", run.stamp(pd.concat(frames), SRC, day), "date", name=f"{run.id}-{part[0]}", schema=SCHEMA)
            frames.clear(); part[0] += 1

    def fetch(batch, pause):
        nonlocal stopped
        ok = set()
        try:
            df = download(batch, period)
            if not df.empty:
                frames.append(df); ok = set(df["ticker"].unique())
                if mode == "backfill":
                    for ticker, group in df.groupby("ticker"):
                        days = dates_by_ticker.setdefault(ticker, set())
                        if len(days) < 2:
                            days.update(group["date"].dropna().unique()[:2])
        except Exception as e:
            log.warning("lot en échec : %s", e)
            stopped = True
        if not ok and len(batch) >= 10:
            # Lot entier vide : cause inconnue (limitation possible). Pas de nouvelle
            # demande a ce fournisseur pendant ce passage ni d'echec impute au titre.
            stopped = True
        if stopped:
            throttled.update(set(batch) - ok)
        got.update(ok)
        if not stopped:
            time.sleep(pause)
        return [t for t in batch if t not in ok]

    not_tried = []
    for i in range(0, len(todo), 100):
        if stopped or time.time() > deadline: not_tried += todo[i:]; break
        batch = todo[i:i + 100]
        missing += fetch(batch, 3)
        if mode == "backfill": run.state["backfill_cursor"] = batch[-1]
        if sum(len(f) for f in frames) > (2_000_000 if mode == "backfill" else 50_000): flush()   # écriture au fil de l'eau
    # Seconde passe : Yahoo limite le débit (429) sans lever d'erreur — on redemande les absents, plus lentement.
    if missing and not stopped and time.time() + 60 < deadline:
        log.info("%s tickers sans données, seconde passe", len(missing)); time.sleep(60)
        retry, missing = missing, []
        for i in range(0, len(retry), 25):
            if stopped or time.time() > deadline: missing += retry[i:]; throttled.update(retry[i:]); break
            missing += fetch(retry[i:i + 25], 5)
    if stopped:
        throttled.update(missing)  # ne pas conclure sur les titres lors d'un passage interrompu
    missing += not_tried; throttled.update(not_tried)      # pas eu le temps : temporaire, pas un défaut du titre
    throttled -= got
    flush()
    stats = update_failures(fails, got, missing, throttled, day)
    if mode == "backfill":
        # Une ligne seule ne constitue pas un historique. Deux dates restent un
        # minimum technique, pas un certificat de profondeur ni de continuite.
        eligible = {t for t, ds in dates_by_ticker.items() if len(ds) >= 2}
        run.state["backfilled"] = sorted(set(run.state.get("backfilled", [])) | eligible)
        run.metrics["backfill_une_date"] = len(got - eligible)
        run.metrics["restant_backfill"] = len(set(tick) - set(run.state["backfilled"]))
        run.metrics["coverage_pct_history_minimum"] = round(100 * len(eligible) / len(todo), 1) if todo else 0.0
    run.state["universe"] = len(tick)
    cov = round(100 * len(got) / len(todo), 1) if todo else 100.0
    run.metrics.update({"coverage_pct": run.metrics.get("coverage_pct_history_minimum", cov), "coverage_access_pct": cov, "demandes": len(todo), "avec_cours": len(got), "sans_donnees": len(missing),
                        "dont_limitation_debit": stats["temporaires"],  # compatibilite : temporaires, quota non prouve
                        "temporaires_ou_non_tentes": stats["temporaires"], "arret_preventif": stopped,
                        "non_tentes_budget": len(not_tried) if not stopped else 0, "non_tentes_arret": len(not_tried) if stopped else 0, "inconnus_presumes_exclus": len(skip),
                        "inconnus_presumes_total": stats["inconnus_presumes"]})
    run.notes.append(f"{len(todo)} demandés · {len(got)} avec cours ({cov} %) · {len(missing)} sans données dont {stats['temporaires']} temporaires/non tentés (cause ND) · "
                     f"{len(skip)} inconnus présumés non redemandés cette fois (retest hebdo) · univers {len(tick)}")

if __name__ == "__main__":
    main("prices_yahoo", collect)
