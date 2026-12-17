# Trading Lab — pilote expérimental

Autorisé le 15 décembre 2026. Bilan cible : 23 décembre 2026.

Module isolé, sans modification des collecteurs. Réutiliser R2 en lecture seule et DuckDB. Ne jamais publier de données de marché sous licence, secrets ou données personnelles. Aucun ordre réel, aucun service payant.

## Étapes
- [ ] Inventaire des séries et dates de disponibilité
- [ ] Audit des fiches et ratios
- [ ] Rejeu historique point-in-time et baseline
- [ ] Comparaison des facteurs macro et sectoriels
- [ ] Rapport des erreurs, résidus et données manquantes

## Journal
- 15/12 : initialisation. Diagnostic existant 49416395407 confirme lecture Parquet R2 via Actions. Lecture spécifique du pilote et backtests non exécutés. Recoupement Tiingo/Twelve Data en échec, hors périmètre du module.

Échantillon cible : électrification (10), semi-conducteurs (5), santé (8), saumon (4), crypto (3). Sélection conditionnelle aux historiques. Les fiches actuelles ne doivent jamais être utilisées comme données historiques. Calculs incrémentaux sans LLM, validation chronologique et coûts de transaction. Documentation stratégique dans CERVEAU, fiche Invest Outlook — Projet.

## 17/12/2026 — Préparation des données
- Eurostat : `une_rt_m`, chômage mensuel total CVS, [backfill vérifié](https://github.com/EmileviardotFO/marches-data/actions/runs/49997301971) et [incrément vérifié](https://github.com/EmileviardotFO/marches-data/actions/runs/49997659245), relecture intégrale Parquet R2, planification hebdomadaire. Ne jamais utiliser un historique macro révisé comme millésime historique. Conserver les snapshots prospectifs.
- Banque mondiale : premier JSON paginé en échec réseau ; nouvelle voie ZIP CSV avec écritures indépendantes par indicateur, relecture Parquet et seuil 6/6. Terminé à 07:13 UTC : **partiel, 4/6 indicateurs**, 48 295 lignes dans 263 fichiers Parquet écrits et relus dans R2 ([journal de l’action](https://github.com/EmileviardotFO/marches-data/actions/runs/49997158546/job/154114449753)). Les deux séries importations/PIB (`NE.IMP.GNFS.ZS`) et crédit au secteur privé/PIB (`FS.AST.PRVT.GD.ZS`) ont expiré ; le workflow est rouge car le seuil exige 6/6. Dates de publication non établies ; pas utilisable comme donnée historique disponible à la date de décision.
- Inventaire de prix en lecture seule : `python -m research.trading_lab.inventory`, [Action](https://github.com/EmileviardotFO/marches-data/actions/runs/49998135751). ETN, AVGO, ISRG et ^GSPC (indice de prix, pas total return), trois années civiles. Comptages, dates, doublons, révisions et trous seulement, jamais de cours dans les logs. Admissibilité PIT non démontrée : ajustements rétrospectifs et timestamps de collecte ne prouvent pas la disponibilité historique. Ce petit panel est technique, non représentatif du secteur ni de l'univers 30. Aucun backtest exécuté.
