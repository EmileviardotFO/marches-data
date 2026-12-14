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

def call(run, path, params=None):
    m = today()[:7]
    used = run.state.setdefault("calls", {}).get(m, 0)
    if used >= CAP: raise RuntimeError(f"Plafond mensuel CoinGecko atteint ({used} appels) — arrêt volontaire")
    key = os.environ.get("COINGECKO_KEY")
    r = http_get(BASE + path, params=params, headers={"x-cg-demo-api-key": key} if key else None, backoff=15)
    run.state["calls"][m] = used + 1; time.sleep(2.2)                    # ~27 appels/min, sous la limite
    return r

def collect(run, mode, args):
    if mode == "incremental":
        lst = call(run, "/coins/list").json()
        run.write("crypto_universe", run.stamp(pd.DataFrame(lst), BASE + "/coins/list", today()), name=today())
        rows, page, maxp = [], 1, args.limit or 80
        while page <= maxp:
            j = call(run, "/coins/markets", {"vs_currency": "usd", "per_page": 250, "page": page, "price_change_percentage": "24h,7d,30d"}).json()
            if not j: break
            rows += j; page += 1
        df = pd.DataFrame(rows)
        keep = ["id", "symbol", "name", "current_price", "market_cap", "market_cap_rank", "fully_diluted_valuation", "total_volume",
                "circulating_supply", "total_supply", "max_supply", "ath", "ath_date", "atl", "last_updated",
                "price_change_percentage_24h_in_currency", "price_change_percentage_7d_in_currency", "price_change_percentage_30d_in_currency"]
        df = df[[c for c in keep if c in df.columns]]; df["date"] = today()
        run.write("crypto_markets", run.stamp(df, BASE + "/coins/markets", today()), name=today())
        run.state["top_ids"] = df.sort_values("market_cap_rank").dropna(subset=["market_cap_rank"])["id"].head(1000).tolist()
        run.notes.append(f"{len(lst)} monnaies référencées, {len(df)} avec marché")
    else:
        ids = run.state.get("top_ids") or []
        done = set(run.state.get("backfilled", []))
        todo = [i for i in ids if i not in done][: (args.limit or 150)]
        if not todo: run.notes.append("backfill terminé"); return
        frames = []
        for cid in todo:
            j = call(run, f"/coins/{cid}/market_chart", {"vs_currency": "usd", "days": 365, "interval": "daily"}).json()
            p = pd.DataFrame(j.get("prices", []), columns=["ts", "price"])
            if p.empty: done.add(cid); continue
            mc = pd.DataFrame(j.get("market_caps", []), columns=["ts", "market_cap"]); vol = pd.DataFrame(j.get("total_volumes", []), columns=["ts", "volume"])
            p = p.merge(mc, on="ts", how="left").merge(vol, on="ts", how="left")
            p["date"] = pd.to_datetime(p["ts"], unit="ms").dt.date.astype(str); p["id"] = cid
            frames.append(p.drop(columns="ts")); done.add(cid)
        if frames:
            run.write("crypto_history", run.stamp(pd.concat(frames), BASE + "/coins/{id}/market_chart", today()))
        run.state["backfilled"] = sorted(done); run.notes.append(f"backfill : {len(done)}/{len(ids)} monnaies")

if __name__ == "__main__":
    main("coingecko", collect)
