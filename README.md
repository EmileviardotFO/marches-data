# marches-data

Socle de données de marché d'Invest Outlook : collecte automatique (GitHub Actions) → Cloudflare R2 (Parquet, privé) → DuckDB.
Rapports quotidiens : https://emileviardotfo.github.io/marches-data/

Tout est décrit dans [AGENTS.md](AGENTS.md).

### Reprise et surveillance du pilote

- Banque mondiale WDI, six indicateurs. Mardi à 03 h 17 UTC, mise à jour des onze dernières années civiles. Reprise historique depuis 1960 via le mode manuel backfill. Les réponses JSON doivent tenir en une page complète et portent le code source WDI. Le ZIP par indicateur reste disponible en secours. Les six séries doivent être relues dans R2 pour lever une alerte de couverture. La date de référence annuelle ne prouve aucune date de disponibilité.
- Benchmark GSPC, reprise manuelle isolée du curseur Yahoo habituel. L’incrément quotidien reste assuré par prices_yahoo. Le rapport de santé vérifie le succès de la réparation sans appliquer de fréquence à une tâche ponctuelle.
- [Simulation expérimentale et hypothèses](research/trading_lab/README.md). Les tests utilisent des données synthétiques. Les workflows de collecte réelle sont indépendants des commits de développement pour WDI et la reprise GSPC.
