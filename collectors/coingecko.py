"""CoinGecko (clé Demo gratuite) — univers et cours des crypto.
incrémental : liste complète des monnaies + marché de toutes les monnaies classées (lots de 250) · 1 instantané/jour.
backfill : historique quotidien 365 jours (limite du plan Demo) des N premières capitalisations, par tranches.
Garde-fou de coût : plafond d'appels mensuels (10 000 inclus dans le plan Demo), arrêt à 8 500."""
import os, time
import pandas as pd
from mdata.run import main
from mdata.util import http_get, today, log

BASE = "https://api.coingecko.com/api/v3"
CAP = 8500

NUM_MARKETS = ["current_price", "market_cap", "market_cap_rank", "fully_diluted_valuation", "total_volume", "circulating_supply",
               "total_supply", "max_supply", "ath", "atl", "price_change_percentage_24h_in_currency",
               "price_change_percentage_7d_in_currency", "price_change_percentage_30d_in_currency"]
TXT_MARKETS = ["id", "symbol", "name", "ath_date", "last_updated", "date"]
PROV = ["source", "source_url", "published_at", "collected_at", "run_id"]

def schema(num, txt):
    import pyarrow as pa
    return pa.schema([(c, pa.string()) for c in txt] + [(c, pa.float64()) for c in num] + [(c, pa.string()) for c in PROV])

def typed(df, num, txt):
    """Schéma explicite : montants et quantités en float64 (une capitalisation n'a pas besoin d'une précision à l'unité), le reste en texte."""
    df = df.reindex(columns=txt + num + [c for c in PROV if c in df.columns])
    for c in num: df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in txt: df[c] = df[c].astype("string")
    return df

def call(run, path, params=None):
    """Chaque tentative HTTP (relances comprises) est comptée et le compteur est sauvegardé régulièrement, même si l'exécution échoue ensuite."""
    m = today()[:7]
    calls = run.state.setdefault("calls", {})
    if calls.get(m, 0) >= CAP: raise RuntimeError(f"Plafond mensuel CoinGecko atteint ({calls[m]} appels) — arrêt volontaire")
    def tick():
        calls[m] = calls.get(m, 0) + 1
        if calls[m] % 25 == 0: run.checkpoint()
    key = os.environ.get("COINGECKO_KEY")
    r = http_get(BASE + path, params=params, headers={"x-cg-demo-api-key": key} if key else None, backoff=15, on_attempt=tick)
    time.sleep(2.2)                                                      # ~27 appels/min, sous la limite
    return r

def collect(run, mode, args):
    if mode == "incremental":
        lst = call(run, "/coins/list").json()
        u = pd.DataFrame(lst).reindex(columns=["id", "symbol", "name"]).astype("string")
        run.write("crypto_universe", run.stamp(u, BASE + "/coins/list", today()), name=today(), schema=schema([], ["id", "symbol", "name"]))
        rows, page, maxp = [], 1, args.limit or 80
        while page <= maxp:
            j = call(run, "/coins/markets", {"vs_currency": "usd", "per_page": 250, "page": page, "price_change_percentage": "24h,7d,30d"}).json()
            if not j: break
            rows += j; page += 1
        df = pd.DataFrame(rows)
        keep = ["id", "symbol", "name", "current_price", "market_cap", "market_cap_rank", "fully_diluted_valuation", "total_volume",
                "circulating_supply", "total_supply", "max_supply", "ath", "ath_date", "atl", "last_updated",
                "price_change_percentage_24h_in_currency", "price_change_percentage_7d_in_currency", "price_change_percentage_30d_in_currency"]
        df["date"] = today()
        out = typed(run.stamp(df, BASE + "/coins/markets", today()), NUM_MARKETS, TXT_MARKETS)
        run.write("crypto_markets", out, name=today(), schema=schema(NUM_MARKETS, TXT_MARKETS))
        lu = pd.to_datetime(df.get("last_updated"), errors="coerce", utc=True).max()
        run.obs_max = str(lu)[:10] if pd.notna(lu) else None             # fraîcheur réelle des cotations, pas l'heure du passage
        run.metrics["coverage_pct"] = round(100 * len(df) / max(len(lst), 1), 1)
        run.state["top_ids"] = df.sort_values("market_cap_rank").dropna(subset=["market_cap_rank"])["id"].head(1000).tolist()
        run.notes.append(f"{len(lst)} monnaies référencées, {len(df)} avec marché")
    else:
        ids = run.state.get("top_ids") or []
        done = set(run.state.get("backfilled", []))
        todo = [i for i in ids if i not in done][: (args.limit or 150)]
        if not todo: run.notes.append("backfill terminé"); return
        frames = []
        for cid in todo:
            run.checkpoint() if len(done) % 20 == 0 else None
            j = call(run, f"/coins/{cid}/market_chart", {"vs_currency": "usd", "days": 365, "interval": "daily"}).json()
            p = pd.DataFrame(j.get("prices", []), columns=["ts", "price"])
            if p.empty: done.add(cid); continue
            mc = pd.DataFrame(j.get("market_caps", []), columns=["ts", "market_cap"]); vol = pd.DataFrame(j.get("total_volumes", []), columns=["ts", "volume"])
            p = p.merge(mc, on="ts", how="left").merge(vol, on="ts", how="left")
            p["date"] = pd.to_datetime(p["ts"], unit="ms").dt.date.astype(str); p["id"] = cid
            frames.append(p.drop(columns="ts")); done.add(cid)
        if frames:
            h = typed(run.stamp(pd.concat(frames), BASE + "/coins/{id}/market_chart", today()), ["price", "market_cap", "volume"], ["date", "id"])
            run.write("crypto_history", h, schema=schema(["price", "market_cap", "volume"], ["date", "id"]), datecol="date")
        run.state["backfilled"] = sorted(done); run.notes.append(f"backfill : {len(done)}/{len(ids)} monnaies")

if __name__ == "__main__":
    main("coingecko", collect)
