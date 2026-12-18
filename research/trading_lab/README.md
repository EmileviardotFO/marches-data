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

## Diagnostic de disponibilité et simulation intrajournalière

Sur la période ouverte en janvier 2024, le calendrier XNYS exclut le jour en cours à New York. À 9 h 25 locales, chaque action dont la dernière clôture dépasse la précédente reçoit un tiers du capital. Le solde reste en espèces non rémunérées. Achat à l’ouverture et sortie à la clôture du jour, convention théorique sans garantie d’exécution. Coût de 5 points de base sur chaque montant échangé. Aucune optimisation sur les résultats. Comparateurs sur les mêmes séances, panier à parts égales avec les mêmes frais et indice de prix S&P 500 brut, non négociable tel quel.

- **asof_inputs** utilise pour chaque signal la dernière version reçue strictement avant la décision. Une ligne collectée avant 16 h locales est écartée par prudence, même lors des séances courtes. Les deux clôtures doivent exister pour chaque action. Le S&P 500 ne sert pas au signal.
- **reconstructed** applique la même règle sur les versions connues à la date du calcul. Il peut donc y avoir des révisions rétrospectives.
- Les deux calculs mesurent les résultats avec les ouvertures et clôtures connues au moment du calcul. Les données absentes excluent la séance entière. Les rendements composés sur les séances retenues ne constituent pas un historique continu garanti. Aucun prix ajusté de dividendes, ratio, fiche ou donnée macro dans le signal. La sélection actuelle des sociétés et les ajustements du fournisseur limitent la portée du test.

Le workflow Benchmark GSPC reprend à la demande l’historique Yahoo de ^GSPC. L’actualisation courante reste celle de prices_yahoo. Le workflow Trading Lab exécute ensuite l’inventaire et le diagnostic en lecture seule. Les journaux ne contiennent que des statistiques agrégées.

## 18/12/2026 — Qualification et score de prévision
- WDI : [reprise 17/12](https://github.com/EmileviardotFO/marches-data/actions/runs/50180228752) vérifiée par lecture du manifeste de l'action : 6/6 séries, 58 251 lignes relues et 11 544 ajoutées. Remplace le statut partiel du 17 au matin ; dates historiques de disponibilité inconnues.
- BCE hors FX : `collectors/ecb_policy.py`, trois taux officiels FM D.U2.EUR.4F.KR.(DFR|MRR_RT|MLFR).LEV ; [API CSV](https://data.ecb.europa.eu/help/api/data-examples), [politique de réutilisation](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html). Aucun compte requis, quota numérique ND. [Backfill vérifié](https://github.com/EmileviardotFO/marches-data/actions/runs/50245370059), 30 642 lignes relues en Parquet et comparées à l'écriture, 28 objets, 251 865 octets, 3 tentatives HTTP, 42,5 s ; 3/3 séries depuis 1999-01-01. Dates d'effet, pas de publication historique. Aucune valeur ni secret publié ici. Les deux modes relisent volontairement le petit historique complet pour capturer les révisions. [Workflow hebdomadaire](https://github.com/EmileviardotFO/marches-data/commit/7f16ddeff05473883847a180a12aa5fe47dac5b8) écrit, [incrément vérifié](https://github.com/EmileviardotFO/marches-data/actions/runs/50245716966) à 07:10 UTC, mêmes 30 642 lignes relues, 3 tentatives et 40,5 s ; snapshots successifs, ne pas additionner en lignes uniques. Premier passage planifié encore non observé.
- `research/trading_lab/forecast_contract.py` : prototype pur v1, rendement ouverture-clôture en décimal, émission avant ouverture, MSE et résidu, référence prévision nulle, rejet de dates incohérentes et résultat en attente si indisponible. Aucun branchement au moteur existant ni registre persistant. [CI initiale 21 tests](https://github.com/EmileviardotFO/marches-data/actions/runs/50245657635) ; [CI version renforcée 21 tests réussis](https://github.com/EmileviardotFO/marches-data/actions/runs/50245808285). Tests synthétiques uniquement, aucune preuve d'alpha. Le calendrier de marché et la preuve de disponibilité réelle des entrées restent à valider avant usage.
