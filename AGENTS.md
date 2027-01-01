# AGENTS.md — marches-data (socle de données d'Invest Outlook)

À lire en entier par toute IA (Claude, ChatGPT, modèle local) avant de modifier ce dépôt. Ce fichier fait foi.

## 1. But
Accumuler en continu, sans token et pour 0 à 10 € par mois, un historique fiable de tous les actifs financiers accessibles
(actions, ETF, obligations, crypto, devises, matières premières, indices) pour qu'une IA puisse chaque jour repérer
ce qui bouge et les opportunités. Propriétaire : Emile Viardot. **Aucun abonnement payant sans son accord.**

## 2. Architecture
```
sources publiques ─► collectors/ (GitHub Actions, planifiés) ─► Cloudflare R2 (privé, Parquet) ─► DuckDB
                                                                                   │
                     checks/ + screeners/ (chaque matin) ◄─────────────────────────┘
                                   │
                                   ▼
                docs/rapports/ (GitHub Pages : lisible sur iPhone, Mac éteint)
                + copie dans le coffre Obsidian « Cerveau » par la synchro du Mac
```
- **Ce dépôt est PUBLIC** (exécutions GitHub Actions gratuites) : il contient le code et les rapports, **jamais de données**.
- **Les données vivent dans R2** (bucket `marches-data`, privé). Secrets dans GitHub › Settings › Secrets › Actions :
  `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `COINGECKO_KEY`, `SEC_USER_AGENT`.
- Sans secrets R2, le code écrit dans `./data` (tests locaux).

## 3. Arborescence R2
| Préfixe | Contenu |
|---|---|
| `raw/<source>/<AAAA-MM-JJ>/` | fichiers originaux, seulement si la licence le permet (`keep_raw` dans `config/sources.json`) |
| `curated/<dataset>/year=<AAAA>/<nom>.parquet` | données normalisées ; **année = année de la donnée** (pas de la collecte) |
| `manifests/<source>/<AAAA-MM>.jsonl` | une ligne par exécution : statut, lignes, durée, fichiers, erreur |
| `state/<source>.json` | curseur incrémental et avancement du backfill |

Chaque ligne porte sa **provenance** : `source`, `source_url`, `published_at`, `collected_at`, `run_id`.
**Doublons** : on n'écrase jamais un fichier existant ; on ajoute. Le dédoublonnage se fait à la lecture
(dernière `collected_at` par clé, voir `sql/mac_setup.sql`). Une relance ne casse donc rien.

## 4. Collecteurs (`python -m collectors.<nom> --mode backfill|incremental [--limit N]`)
| Collecteur | Dataset(s) | Incrémental | Backfill | Planning (UTC) |
|---|---|---|---|---|
| `ecb_fx` | `fx_ecb` | depuis la dernière date − 7 j | depuis 1999 | lun-ven 16:37 |
| `sec_tickers` | `sec_tickers` | instantané du jour | idem (la SEC ne publie que l'état courant) | tous les jours 06:13 |
| `sec_facts` | `sec_facts` | faits déposés après le dernier passage | tout l'historique XBRL | dimanche 03:23 |
| `coingecko` | `crypto_universe`, `crypto_markets`, `crypto_history` | liste + marché de toutes les monnaies | 365 j des 1 000 premières, par tranches | tous les jours 00:17 ; backfill toutes les 3 h |
| `firds` | `firds_instruments`, `firds_venues` | dernier fichier complet hebdomadaire (actions, fonds/ETF, dette) | idem (instantanés) | lundi 05:47 |
| `prices_yahoo` | `prices_daily` | 7 derniers jours de tout l'univers | historique complet, 1 500 tickers par passage | lun-ven 22:43 ; backfill toutes les 3 h |

Tout nouveau collecteur DOIT : utiliser `mdata.run.main`, offrir les deux modes, horodater (`run.stamp`), écrire par année
de donnée (`write_by_year`), mettre à jour `state`, respecter quotas et licences, avoir un workflow et une ligne dans `config/sources.json`.

## 5. Contrôles et rapports (`reports.yml`, chaque jour 06:53 UTC)
- `checks/health.py` : **fraîcheur** (âge de la dernière réussite contre la cadence attendue), **couverture** (titres avec un cours
  de moins de 7 jours / univers ; instruments FIRDS ; avancement des backfills), **qualité** (cours nuls, variations > 50 %),
  **coûts** (stockage R2 contre 10 Go gratuits, écritures, appels CoinGecko contre 10 000/mois). Sortie : `docs/rapports/sante/`.
- `screeners/daily.py` : hausses/baisses, plus hauts/bas 52 semaines, volumes anormaux, fortes décotes, crypto. Sortie : `docs/rapports/screeners/`.
- Une alerte « erreur » fait échouer le workflow → GitHub envoie un e-mail à Emile.

## 6. Licences (règle absolue)
- Republiables : BCE, SEC, ESMA (avec mention). Conservées en brut quand c'est utile.
- **Cours Yahoo et données CoinGecko : usage personnel, jamais publiés dans ce dépôt** (seulement des classements agrégés dans les rapports).
- Avant toute nouvelle source : pays, classe d'actifs, couverture réelle, historique, quota, coût, droits d'archivage et de redistribution.

## 7. Coûts (plafonds)
GitHub Actions : 0 $ (dépôt public). R2 : rester sous 10 Go et 1 M d'écritures/mois (alerte à 80 %). CoinGecko : arrêt volontaire à 8 500 appels/mois.
Tout service payant : proposer à Emile, ne jamais souscrire.

## 8. Sur le Mac (lecture et IA locale)
`brew install duckdb`, exporter les trois variables R2, puis `duckdb -init sql/mac_setup.sql` : vues `prices`, `fx`, `crypto`, `sec_facts`, `firds`.
L'IA locale interroge ces vues et écrit ses synthèses dans le coffre Obsidian (`80 Journal`).

## 9. Feuille de route
1. ✅ Socle : 6 collecteurs, contrôles, screeners, rapports Pages.
2. Listes officielles des bourses (Euronext, Xetra, Nasdaq Trader) pour élargir l'univers des cours ; OpenFIGI (ISIN ↔ ticker) ; GLEIF.
3. ETF : émetteurs (frais, PEA, compositions), regroupement par indice suivi.
4. Macro (FRED, Eurostat), obligations (cours), événements (RSS, GDELT).
5. Signaux par horizon, rapport de marché quotidien, IA locale.

## Complétude : une exécution verte n'est pas une collecte complète (14/12/2026)
- Chaque écriture est **relue** dans R2 (`Store.size`) ; une écriture non confirmée fait échouer l'exécution. Le manifeste garde `bytes_verified`.
- `config/sources.json → seuils.<mode>` : `min_lignes`, `min_couverture_pct`. Sous le seuil, statut **`partiel`**, code de sortie 3, workflow rouge (courriel GitHub).
- `obs_max_date` (manifeste) = date de la **dernière observation** (cotation, dépôt SEC, publication ESMA), pas l'heure du passage. Le rapport de santé la compare à `fraicheur_jours_ouvres`.
- L'état (`state/<source>.json`) est sauvegardé aussi en cas d'échec et en cours de route (`run.checkpoint()`).

## Yahoo : échecs temporaires vs instruments inconnus (`mdata/quality.py`)
- Lot entièrement vide = limitation de débit → erreur **temporaire**, jamais imputée aux titres.
- Absent hors limitation : un échec compté par jour. 3 jours distincts → « inconnu présumé » : non redemandé chaque jour mais **retesté chaque semaine** ; jamais classé définitivement. Il sort du registre dès qu'il renvoie des données.
- Backfill : seul un ticker revenu **avec des données** est marqué traité.

## Types
- Schémas pyarrow explicites : `prices_daily` (float64), `crypto_*` (float64 + texte), `sec_facts_exact` (`value` en **decimal128(38,10)**, exact, plus d'arrondi au-delà de 2^53).
- La conversion générique `_clean_types` reste un filet de secours et écrit un avertissement : tout avertissement = schéma à écrire.
- `sec_facts` (ancien jeu, valeurs en float64) est remplacé par `sec_facts_exact`. Relecture incrémentale avec **recouvrement de 14 jours**, dédoublonnage à l'écriture et à la lecture sur (cik, taxonomy, concept, unit, start, end, fy, fp, form, accn, frame).

## Confidentialité des screeners
- Les screeners contiennent des cours Yahoo/CoinGecko : **jamais dans ce dépôt public**. Sorties : R2 `reports/screeners/` et coffre privé `cerveau` (`20 Patrimoine/Bourse/Marchés quotidiens/Screeners/`) via le secret `CERVEAU_TOKEN` (jeton GitHub à grain fin, droit Contents en écriture sur `cerveau` seulement).
- Un garde-fou du workflow `reports` échoue si du contenu de marché apparaît dans `docs/`.
- Règles : cours ajustés ; ≥ 22 séances (variations courtes) et ≥ 250 (52 semaines) ; liquidité ≥ 5 M€/jour convertie au taux BCE ; baisse de cours ≠ sous-valorisation (section fondamentale à venir).

## Prochaines sources (ordre validé par Emile)
OpenFIGI (identifiants), GLEIF (LEI des émetteurs), FRED (macro US, CSV sans clé), source de cours alternative pour recouper Yahoo.

## Nouvelles sources (14/12/2026)
| Source | Contenu | Cadence (UTC) | Volume au premier passage |
|---|---|---|---|
| `fred` | 39 séries macro US (`config/fred_series.txt`), CSV public sans clé | lun-ven 21:27 | 190 684 observations |
| `gleif` | entités LEI (golden copy) + correspondance ISIN→LEI, CC0 | dim. 04:41 | 3 527 236 entités · 9 596 285 ISIN→LEI |
| `openfigi` | ISIN FIRDS (actions ES/EP/EC/EF/EL/ED, fonds/ETF CE/CI — **pas EY**, produits structurés) → tickers, places, FIGI | toutes les 2 h jusqu'à couverture, puis rafraîchissement à 90 jours | ≈ 49 cotations par ISIN, 97,6 % rapprochés |
| `prices_stooq` | recoupement des cours Yahoo | **désactivé** (`actif: false`) : vérifie le navigateur du visiteur (vu le 25/12/2026, même page que l'échec du 14/12) et demande une clé gratuite, secret `STOOQ_KEY` (obtenue par captcha sur `https://stooq.com/q/d/?s=aapl.us&get_apikey`). Passage manuel, ou lancé par Noé ; `actif: true` après un premier succès | — |

Clé facultative `OPENFIGI_KEY` (gratuite) : 100 fois plus rapide. Une source alternative de cours à clé gratuite reste à choisir pour le recoupement.
Diagnostic : workflow « Diagnostic » (`checks/inspect.py`) — comptages et données ouvertes uniquement, car les journaux du dépôt public sont lisibles par tous.

## Calendrier quotidien (UTC = heure des Féroé en hiver)
00:17 CoinGecko · toutes les 2 h OpenFIGI (tant qu'il reste des ISIN) · toutes les 3 h backfill cours + crypto (s'arrête seul quand fini) ·
lun. 05:47 FIRDS · dim. 03:23 SEC Facts · dim. 04:41 GLEIF · 06:13 SEC tickers · 06:53 rapports (santé publique, screeners → cerveau) ·
lun-ven 16:37 BCE · lun-ven 21:27 FRED · lun-ven 22:43 cours Yahoo · toutes les heures à :29 suivi des analyses Invest → cerveau.

## Recoupement des cours : `prices_check` (Tiingo + Twelve Data)
Actions US seulement (les offres gratuites ne couvrent pas l'Europe). Tiingo : panel fixe de 450 grandes valeurs, 45 par jour en rotation (plafond ≈ 500 titres/mois).
Twelve Data : ≈ 250 titres tirés au hasard chaque jour (8 crédits/min, 800/j). Mardi-samedi 06:17 UTC (les clôtures de la veille sont disponibles après minuit, heure de New York).
Vote à trois : si Tiingo et Twelve Data s'accordent entre eux et contredisent Yahoo de plus de 2 %, l'erreur est imputée à Yahoo (`erreurs_yahoo_confirmees`).
Secrets : `TIINGO_KEY`, `TWELVEDATA_KEY` (une source sans clé est sautée).

## Suivi des analyses Invest Outlook → Cerveau (15/12/2026)
`suivi_cerveau.yml`, toutes les heures à :29 UTC : recopie tel quel `data/suivi/` du dépôt public Invest (planning des passes de nuit,
avancement, brief du double contrôle, `suivi.json`, générés par `scripts/suivi.py` de ce dépôt-là) dans
`20 Patrimoine/Bourse/Invest Outlook/Suivi/` du coffre privé `cerveau`, via `CERVEAU_TOKEN`. Ne lit aucune donnée R2, n'écrit rien ici ;
pas de commit s'il n'y a rien de nouveau. Les notes se corrigent dans le script d'Invest, jamais dans le coffre.

## Qualification des cours (18/12/2026) — `mdata/prices.py` + `checks/prices_quality.py`
Lecture seule de `prices_daily` ; aucun collecteur modifié. Workflow `prices_quality.yml`, mardi-samedi 05:37 UTC (+ retard GitHub).
- **Clôture définitive** : passage DÉMARRÉ (heure dans `run_id`) après la clôture + 30 min. Limites UTC fixes : Europe 17:00, États-Unis 21:30,
  le reste (contrats à terme, devises, crypto, autres places) lendemain 00:30. Ne pas utiliser `collected_at`, posé à l'écriture.
- **Rendements** : `px_ret` ne compare que deux séances d'un même passage. La lecture simple « dernière collecte » mélange des échelles après une division ou un dividende.
- **Tout nouveau calcul sur les cours passe par `create_views`** (`px_final`, `px_ret`). Les screeners et `health.py` utilisent encore la lecture simple.
- **Causes des variations > 50 %** (première vérifiée) : provisoire, melange_millesimes, trou_de_cotation, aller_retour, operation_sur_titre, bon_ou_droit, cours_sous_1, peu_liquide, a_verifier.
  Ce sont des règles de tri, pas des preuves : `aller_retour` peut être un vrai mouvement, `a_verifier` demande une source.
- **Classes d'historique** (titres US, trois années civiles, calendrier = séances de `^GSPC`) : A complet et sans réserve ; B au moins 250 séances, plus court, sans réserve ;
  C avec motifs ; D moins de 250 séances. Aucune classe ne prouve la disponibilité à la date (point-in-time) ni l'absence de biais de survie.
- **Fraîcheur** : part des titres US ayant la clôture de la dernière séance de `^GSPC`. `coverage_pct` du collecteur compte tout titre ayant au moins une ligne sur 7 jours : il ne la mesure pas.
- Sorties R2 privées : `curated/price_extremes/`, `curated/price_qualification/`, `reports/quality/prices_latest.json`. Journal public : comptages seulement.
