# Power BI Desktop — modèle analytique

Le kit de thème, mesures et visuels Deneb se trouve dans `docs/powerbi/`. Le PBIX doit être assemblé manuellement dans Power BI Desktop; aucune connexion n'est prétendue établie. Prévoir environ 45 minutes si PostgreSQL est déjà démarré.

## Connexion locale

Power BI Desktop se connecte directement à PostgreSQL via le connecteur PostgreSQL natif. Le port Compose est lié à `127.0.0.1:5432`; seuls les processus de la machine locale peuvent y accéder. Utiliser l'hôte `127.0.0.1`, le port `5432`, la base et l'utilisateur configurés dans l'environnement Compose. Ne pas publier les identifiants dans un rapport ou un dépôt.

Dans Power BI Desktop : **Obtenir des données → Base de données PostgreSQL**, renseigner le serveur et la base, choisir Import pour une démonstration locale ou DirectQuery si la configuration et le volume le justifient, puis sélectionner `bi_dim_equipment`, `bi_dim_date`, `bi_fact_inspections`, `bi_fact_detections`, `bi_fact_validations`, `bi_fact_model_signals` et `bi_fact_processing_events`.

La connexion Power BI n'est pas testée depuis ce dépôt et Power BI Desktop n'a pas été détecté sur le poste durant l'audit. Un export CSV réel est également disponible sur `GET /analytics/export.csv`.

## Vues et grain

| Vue | Grain | Colonnes principales | Précautions |
|---|---|---|---|
| `bi_fact_inspections` | Une ligne par inspection | `inspection_id`, `created_at`, `status`, `conflict_flag`, `equipment_name`, `detector`, `defect_count`, `has_transcript` | `defect_count` est le nombre de détections YOLO ou un indicateur binaire PatchCore; ce ne sont pas des unités équivalentes. |
| `bi_fact_detections` | Une ligne par boîte YOLO | `inspection_id`, `created_at`, `equipment_name`, `defect_class`, `raw_score`, `bounding_box`, `provenance` | `raw_score` n'est pas une probabilité calibrée ni une sévérité. PatchCore n'a pas de boîte par défaut dans cette vue. |
| `bi_fact_processing_events` | Un événement horodaté | `correlation_id`, `inspection_id`, `event_type`, `occurred_at`, `duration_ms`, `details` | Les événements de session live peuvent n'avoir aucun `inspection_id`. |

Dimensions recommandées dans le rapport : calendrier basé sur `created_at`, équipement basé sur `equipment_name`, catégorie depuis `defect_class`, statut depuis `status`, modèle depuis `detector`. Les dimensions date/équipement devraient être des tables Power Query/DAX séparées, reliées en 1-à-plusieurs. Les tables de faits gardent leur grain propre.

## Mesures DAX indicatives

```DAX
Total Inspections = DISTINCTCOUNT(bi_fact_inspections[inspection_id])

Inspections Validées =
CALCULATE([Total Inspections], bi_fact_inspections[status] = "validated")

Taux de validation = DIVIDE([Inspections Validées], [Total Inspections])

Inspections avec anomalie =
CALCULATE([Total Inspections], bi_fact_inspections[defect_count] > 0)

Taux d'inspections avec détection =
DIVIDE([Inspections avec anomalie], [Total Inspections])

Total boîtes YOLO = COUNTROWS(bi_fact_detections)

Contradictions =
CALCULATE([Total Inspections], bi_fact_inspections[conflict_flag] = TRUE())

Durée moyenne inférence (ms) =
AVERAGE(bi_fact_processing_events[duration_ms])
```

La durée moyenne doit être filtrée sur `event_type` correspondant à l'étape voulue. Le taux de détection signifie ici la proportion d'inspections avec une détection observée, pas la précision statistique du modèle. Precision, recall, mAP, gravité et causalité ne sont pas calculées par ces vues sans vérité terrain/annotations correspondantes.

## Pages de rapport recommandées

1. **Vue d'ensemble** : inspections, validations, contradictions et évolution; signet « période récente ».
2. **Défauts** : catégories, scores bruts et visuel Deneb flux; infobulle classe/équipement/provenance.
3. **Équipements** : volume, calendrier Deneb et parcours de détails par équipement.
4. **Qualité IA** : latences et signaux disponibles; précision/recall seulement depuis des évaluations annotées distinctes.
5. **Triage** : statuts, validations, contradictions et exploration détaillée.

## Assemblage rapide (Power BI Desktop)

1. Lancer le backend et PostgreSQL avec `docker compose up -d db backend` depuis PowerShell. Vérifier `http://127.0.0.1:8000/health`.
2. **Accueil → Obtenir des données → PostgreSQL**; hôte `127.0.0.1:5432`, base `copilote`, mode Import. Utiliser les identifiants configurés localement dans `.env`; ne pas les intégrer au PBIX partagé.
3. Charger les sept vues listées plus haut. Dans la vue Modèle, relier les identifiants de faits à leurs dimensions si une clé commune est présente; conserver les grains distincts.
4. Importer le thème JSON `docs/powerbi/vistara-theme.json` (Affichage → Thèmes → Parcourir), puis copier les mesures de `docs/powerbi/mesures.dax` une par une.
5. Construire les cinq pages ci-dessus. Pour les deux spécifications Deneb, ajouter le visuel personnalisé Deneb, choisir Vega-Lite, coller le JSON correspondant et associer les champs requis (`created_at`, `inspection_id`, `defect_class`, `raw_score`, `provenance`, `equipment_name`).
6. Ajouter filtres provenance, date, classe et équipement. Configurer les interactions croisées, un signet de vue initiale, une page d'infobulle et un drill-through équipement.
7. Enregistrer le PBIX localement. Tester les filtres sur les lignes actuelles; ne pas utiliser « Publier sur le web ».

Les visuels sont des spécifications préparées; ils n'ont pas été rendus dans Power BI ici. Vérifier les noms de champs au moment de l'import selon la version des vues SQL et la version de Deneb installée.


Le champ `provenance` est expose dans les faits inspections et detections depuis la migration additive `20261215_0003`. Pour les KPI authentiques, filtrer sur `reelle` et traiter cette valeur comme une declaration operateur tant que l authentification n est pas activee. Les lignes `non_verifiee`, `demo` et `test` restent disponibles pour audit et exclusion.
