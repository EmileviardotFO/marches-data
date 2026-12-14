"""Diagnostic à la demande (workflow « Diagnostic ») : n'affiche que des comptages ou des données sous licence ouverte,
car les journaux d'un dépôt public sont lisibles par tous. Jamais de cours Yahoo/CoinGecko/Stooq ici."""
import sys
from mdata.db import connect, years_glob
from mdata.util import today

def main(what):
    con, root = connect(); y = int(today()[:4])
    if what == "openfigi":
        g = years_glob(root, "openfigi", [y])
        q = [f"SELECT status, count(DISTINCT isin) isin, count(*) lignes FROM read_parquet({g}, union_by_name=true) GROUP BY 1",
             f"SELECT n_lignes, count(*) isin FROM (SELECT isin, count(*) n_lignes FROM read_parquet({g}, union_by_name=true) GROUP BY 1) GROUP BY 1 ORDER BY 1 LIMIT 15",
             f"SELECT isin, ticker, exchCode, name, securityType, marketSector FROM read_parquet({g}, union_by_name=true) USING SAMPLE 12"]
    elif what == "firds":
        g = years_glob(root, "firds_instruments", [y])
        q = [f"SELECT substr(cfi,1,2) cfi2, count(*) FROM read_parquet({g}, union_by_name=true) GROUP BY 1 ORDER BY 2 DESC LIMIT 20"]
    else:
        raise SystemExit(f"inconnu : {what}")
    for s in q:
        print("\n# " + s[:120]); print(con.execute(s).df().to_string())

if __name__ == "__main__":
    main(sys.argv[1])
