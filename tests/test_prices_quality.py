"""Cas synthétiques : clôture provisoire, mélange de millésimes, qualification."""
import datetime as dt
import duckdb, pandas as pd, pytest
from checks.prices_quality import analyse
from mdata.prices import create_views

COLS = ["ticker", "date", "close", "adj_close", "volume", "run_id", "collected_at"]

def bar(t, d, c, run, adj=None, vol=1e6, collected=None):
    return (t, d, float(c), float(adj if adj is not None else c), float(vol), run + "-abc123",
            collected or f"{run[:4]}-{run[4:6]}-{run[6:8]}T{run[9:11]}:{run[11:13]}:00+00:00")

def con_with(rows):
    con = duckdb.connect(); con.register("df", pd.DataFrame(rows, columns=COLS)); con.execute("CREATE TABLE src AS SELECT * FROM df"); return con

@pytest.mark.parametrize("ticker,run,final", [
    ("ETN", "20261217T175500", False), ("ETN", "20261217T212900", False), ("ETN", "20261217T213000", True),
    ("SU.PA", "20261217T163000", False), ("SU.PA", "20261217T171000", True), ("^FCHI", "20261217T171000", True),
    ("^GSPC", "20261217T171000", False), ("GC=F", "20261217T230000", False), ("GC=F", "20261218T014705", True), ("^N225", "20261217T230000", False)])
def test_definitif_selon_la_place(ticker, run, final):
    con = con_with([bar(ticker, "2026-12-17", 10, run)]); create_views(con, "src")
    assert con.execute("SELECT is_final FROM px_raw").fetchone()[0] is final

def test_collecte_longue_ne_rend_pas_definitif():
    # téléchargé en séance (démarrage 20:00), écrit après la clôture : reste provisoire
    con = con_with([bar("ETN", "2026-12-17", 10, "20261217T200000", collected="2026-12-17T22:10:00+00:00")]); create_views(con, "src")
    assert con.execute("SELECT count(*) FROM px_final").fetchone()[0] == 0

def test_provisoire_n_efface_pas_le_definitif_et_inverse():
    con = con_with([bar("ETN", "2026-12-16", 100, "20261217T014700"), bar("ETN", "2026-12-17", 90, "20261217T180000"),
                    bar("ETN", "2026-12-17", 101, "20261218T014700")]); create_views(con, "src")
    assert con.execute("SELECT close FROM px_final WHERE d='2026-12-17'").fetchone()[0] == 101

def split_rows():
    # historique à l'ancienne échelle, puis division par 10 le 16 : l'incrémental ne reprend que les derniers jours
    old = [bar("SPL", d, 1000, "20261214T230000") for d in ("2026-12-10", "2026-12-11", "2026-12-14")]
    new = [bar("SPL", d, c, "20261217T230000") for d, c in (("2026-12-14", 100), ("2026-12-15", 101), ("2026-12-16", 102), ("2026-12-17", 103))]
    return old + new

def test_division_fausse_variation_detectee_et_corrigee():
    con = con_with(split_rows() + [bar("^GSPC", "2026-12-17", 5000, "20261217T230000")])
    out = analyse(con, "src", "2026-12-18")
    assert out["extremes"]["total"] == 1 and out["extremes"]["par_cause"]["melange_millesimes"] == 1
    assert out["extremes_lecture_corrigee"] == 0
    assert out["millesimes"]["titres_cours_rechelonnes"] == 1

def test_vraie_chute_reste_visible():
    con = con_with([bar("BIO", d, c, "20261217T230000") for d, c in (("2026-12-15", 50), ("2026-12-16", 50), ("2026-12-17", 10))]
                   + [bar("^GSPC", "2026-12-17", 5000, "20261217T230000")])
    out = analyse(con, "src", "2026-12-18")
    assert out["extremes"]["par_cause"]["a_verifier"] == 1 and out["extremes_lecture_corrigee"] == 1

def test_classes_d_historique():
    days = [d.date().isoformat() for d in pd.bdate_range("2024-01-02", "2026-12-17")]
    run = "20261218T014700"; rows = []
    for i, d in enumerate(days):
        rows += [bar("^GSPC", d, 5000, run), bar("FULL", d, 10, run)]
        if i >= 400: rows.append(bar("RECENT", d, 10, run))
        if i % 10: rows.append(bar("TROUS", d, 10, run))
        if i >= len(days) - 9: rows.append(bar("COURT", d, 10, run))
    con = con_with(rows); analyse(con, "src", "2026-12-18")
    got = dict(con.execute("SELECT ticker, classe FROM qualification").fetchall())
    assert got == {"^GSPC": "A", "FULL": "A", "RECENT": "B", "TROUS": "C", "COURT": "D"}
    assert con.execute("SELECT motifs FROM qualification WHERE ticker='TROUS'").fetchone()[0] == "seances_manquantes"

def test_bilan_public_sans_cours():
    out = str(analyse(con_with(split_rows()), "src", "2026-12-18"))
    assert "SPL" not in out and "'close'" not in out

def test_fraicheur_compte_les_titres_sans_derniere_seance():
    run = "20261218T014700"
    con = con_with([bar("^GSPC", "2026-12-17", 5000, run), bar("OKK", "2026-12-17", 10, run), bar("OLD", "2026-12-16", 10, run)])
    f = analyse(con, "src", "2026-12-18")["fraicheur_US"]
    assert (f["titres_a_jour"], f["titres_actifs_7j"], f["pct"]) == (1, 2, 50.0)

def test_recoupement_des_cas_a_verifier():
    from checks.prices_quality import RECOUP_SQL
    run = "20261217T230000"
    con = con_with([bar("BIO", "2026-12-16", 50, run), bar("BIO", "2026-12-17", 10, run), bar("^GSPC", "2026-12-17", 5000, run)])
    analyse(con, "src", "2026-12-18")
    con.execute("CREATE TABLE chk AS SELECT * FROM (VALUES ('tiingo','BIO','2026-12-16',50.0,'x'),('tiingo','BIO','2026-12-17',10.1,'x')) t(provider,ticker,date,close,collected_at)")
    assert con.execute(RECOUP_SQL.format(src="chk")).fetchone() == (1, 1)
