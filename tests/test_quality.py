from mdata.quality import update_failures, is_presumed_unknown, PRESUME_INCONNU_JOURS

def test_limitation_de_debit_non_comptee():
    f = {}
    s = update_failures(f, got=set(), missing=["A", "B"], throttled={"A", "B"}, day="2026-12-14")
    assert f == {} and s["temporaires"] == 2

def test_un_echec_par_jour_et_jamais_definitif():
    f = {}
    for d in ["2026-12-14", "2026-12-14", "2026-12-15", "2026-12-16"]:
        update_failures(f, set(), ["X"], set(), d)
    assert len(f["X"]["days"]) == PRESUME_INCONNU_JOURS
    assert is_presumed_unknown(f["X"], "2026-12-17")            # mis de côté...
    assert not is_presumed_unknown(f["X"], "2026-12-23")        # ...mais retesté au bout d'une semaine
    update_failures(f, {"X"}, [], set(), "2026-12-23")          # revient avec des données → sort du registre
    assert "X" not in f
