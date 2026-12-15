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
