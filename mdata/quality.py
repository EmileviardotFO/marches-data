"""Règles de qualité pures (sans réseau ni stockage), testables isolément."""

PRESUME_INCONNU_JOURS = 3      # absent sur 3 jours distincts hors limitation de débit → « inconnu présumé » (jamais définitif)
RETEST_JOURS = 7               # un inconnu présumé est redemandé au moins une fois par semaine

def update_failures(fails, got, missing, throttled, day):
    """Met à jour le registre d'échecs par ticker.
    - got : tickers revenus avec des données → sortis du registre (ils redeviennent normaux) ;
    - throttled : absents dans un lot entièrement vide (limitation de débit Yahoo) → erreur temporaire, non comptée ;
    - autres absents : un échec compté au plus une fois par jour.
    Renvoie les compteurs {temporaires, nouveaux_echecs, inconnus_presumes}."""
    for t in got:
        fails.pop(t, None)
    tmp = new = 0
    for t in missing:
        if t in throttled:
            tmp += 1; continue
        f = fails.setdefault(t, {"days": [], "last": None})
        if day not in f["days"]:
            f["days"] = (f["days"] + [day])[-10:]; new += 1
        f["last"] = day
    presumed = sum(1 for f in fails.values() if len(f["days"]) >= PRESUME_INCONNU_JOURS)
    return {"temporaires": tmp, "nouveaux_echecs": new, "inconnus_presumes": presumed}

def is_presumed_unknown(f, day):
    """Vrai si le ticker est présumé inconnu ET a été retesté il y a moins d'une semaine (sinon on le redemande)."""
    import datetime as dt
    if not f or len(f["days"]) < PRESUME_INCONNU_JOURS: return False
    return (dt.date.fromisoformat(day) - dt.date.fromisoformat(f["last"])).days < RETEST_JOURS

