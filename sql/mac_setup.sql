-- Sur le Mac : `brew install duckdb`, puis `duckdb -init sql/mac_setup.sql`
-- Remplacer les trois valeurs (jamais commitées) ou les lire depuis l'environnement.
INSTALL httpfs; LOAD httpfs;
CREATE SECRET r2s (TYPE r2, KEY_ID getenv('R2_ACCESS_KEY_ID'), SECRET getenv('R2_SECRET_ACCESS_KEY'), ACCOUNT_ID getenv('R2_ACCOUNT_ID'));
-- Vues dédoublonnées (on garde la dernière collecte pour une même clé)
CREATE OR REPLACE VIEW prices AS SELECT * FROM read_parquet('r2://marches-data/curated/prices_daily/*/*.parquet', union_by_name=true)
  QUALIFY row_number() OVER (PARTITION BY ticker, date ORDER BY collected_at DESC)=1;
CREATE OR REPLACE VIEW fx AS SELECT * FROM read_parquet('r2://marches-data/curated/fx_ecb/*/*.parquet', union_by_name=true)
  QUALIFY row_number() OVER (PARTITION BY currency, date ORDER BY collected_at DESC)=1;
CREATE OR REPLACE VIEW crypto AS SELECT * FROM read_parquet('r2://marches-data/curated/crypto_markets/*/*.parquet', union_by_name=true);
CREATE OR REPLACE VIEW sec_facts AS SELECT * FROM read_parquet('r2://marches-data/curated/sec_facts_exact/*/*.parquet', union_by_name=true)
  QUALIFY row_number() OVER (PARTITION BY cik, taxonomy, concept, unit, start, "end", fy, fp, form, accn, frame ORDER BY collected_at DESC)=1;
CREATE OR REPLACE VIEW firds AS SELECT * FROM read_parquet('r2://marches-data/curated/firds_instruments/*/*.parquet', union_by_name=true);
-- Exemple : SELECT ticker, date, close FROM prices WHERE ticker='AAPL' ORDER BY date DESC LIMIT 5;
