# Observabilité locale de Vistara Industria

## Architecture

Le middleware FastAPI garde les compteurs HTTP par méthode, route FastAPI stable et code de statut; il ne met pas l’identifiant de corrélation, les identifiants d’inspection, le nom d’équipement, la transcription ni le texte documentaire dans les labels. `/metrics` reste protégé par `X-API-Key`; Prometheus utilise `ops/prometheus/api_key` en lecture seule. Le middleware conserve `X-Correlation-ID` et les logs applicatifs existants.

Les métriques sont en mémoire du processus et repartent à zéro lors d’un redémarrage. Prometheus les agrège toutes les 15 secondes et persiste ses blocs dans `prometheus_data`. Les dashboards provisionnés sont montés en lecture seule depuis `ops/grafana/provisioning/`; Grafana persiste son état dans `grafana_data`.

Les durées IA et par étape sont exposées comme histogrammes Prometheus standards à buckets cumulés (5 ms, 10 ms, 25 ms, 50 ms, 100 ms, 250 ms, 500 ms, 1 s, 2,5 s, 5 s, 10 s, `+Inf`). P50/P95/P99 sont estimés par `histogram_quantile` à partir de ces buckets; ce ne sont pas des percentiles exacts. Le score PatchCore a ses propres buckets et reste un score brut non calibré.

## Catalogue des métriques

| Métrique | Type | Labels bornés | Usage |
|---|---|---|---|
| `vistara_http_requests_total` | Counter | `method`, route FastAPI, `status` | Requêtes HTTP et erreurs 5xx |
| `vistara_http_request_duration_seconds_sum` | Counter (somme cumulée) | `method`, route, `status` | Moyenne HTTP; pas de P95 HTTP car aucun bucket HTTP n’est exporté |
| `vistara_model_inferences_total` | Counter | `model`, hash `model_version`, `outcome` | YOLO/PatchCore, succès et erreur |
| `vistara_model_inference_duration_seconds` | Histogramme | `model`, hash `model_version`, `outcome` | Durée YOLO/PatchCore; `histogram_quantile` |
| `vistara_yolo_detections_total` | Counter | hash `model_version` | Nombre de détections retournées, y compris les zéros |
| `vistara_patchcore_anomaly_score` | Histogramme | hash `model_version` | `image_score` réel; jamais présenté comme probabilité ou gravité |
| `vistara_inspection_pipeline_total` | Counter | `outcome` | Pipeline complet d’inspection |
| `vistara_inspection_pipeline_duration_seconds` | Histogramme | `outcome` | Durée end-to-end |
| `vistara_pipeline_stage_total` / `vistara_pipeline_stage_duration_seconds` | Counter / Histogramme | `stage`, `outcome` | Validation fichier, inférence, Whisper, fusion, RAG, génération, citation, brouillon, revue technicien |
| `vistara_transcriptions_total` / `vistara_transcription_duration_seconds` | Counter / Histogramme | `outcome` | Faster-Whisper réellement appelé |
| `vistara_rag_searches_total` / `vistara_rag_search_duration_seconds` | Counter / Histogramme | `outcome` | Recherche RAG; génération Ollama mesurée séparément comme `local_generation` |
| `vistara_dependency_up` | Gauge | `dependency=postgresql|redis` | `SELECT 1` et `PING` bornés à une seconde/0,5 s |
| `vistara_container_cpu_usage_seconds_total` | Counter | aucun | Temps CPU cgroup v2 du conteneur backend |
| `vistara_container_memory_bytes` | Gauge | aucun | Mémoire cgroup v2 du backend |
| `vistara_container_memory_limit_bytes` | Gauge | aucun | Limite cgroup, seulement si déclarée |

Les labels ne contiennent ni utilisateur, ni nom de fichier, ni document, ni équipement, ni ID. La version est l’empreinte stable des poids au sein d’un processus; elle change quand le bundle de modèle change.

## Requêtes PromQL

```promql
# YOLO P50 / P95 / P99 en secondes
histogram_quantile(0.50, sum by (le) (rate(vistara_model_inference_duration_seconds_bucket{model="yolo11"}[5m])))
histogram_quantile(0.95, sum by (le) (rate(vistara_model_inference_duration_seconds_bucket{model="yolo11"}[5m])))
histogram_quantile(0.99, sum by (le) (rate(vistara_model_inference_duration_seconds_bucket{model="yolo11"}[5m])))

# Détections et erreurs YOLO
sum by (model_version) (rate(vistara_yolo_detections_total[5m]))
sum(increase(vistara_model_inferences_total{model="yolo11",outcome="error"}[5m]))

# PatchCore P95 et score P95
histogram_quantile(0.95, sum by (le) (rate(vistara_model_inference_duration_seconds_bucket{model="patchcore"}[5m])))
histogram_quantile(0.95, sum by (le) (rate(vistara_patchcore_anomaly_score_bucket[5m])))

# RAG et Whisper P95
histogram_quantile(0.95, sum by (le,outcome) (rate(vistara_rag_search_duration_seconds_bucket[5m])))
histogram_quantile(0.95, sum by (le,outcome) (rate(vistara_transcription_duration_seconds_bucket[5m])))

# Dépendances, CPU backend en cores, mémoire du conteneur
vistara_dependency_up
rate(vistara_container_cpu_usage_seconds_total[5m])
vistara_container_memory_bytes
```

## Dashboards et alertes

`vistara-overview` conserve les panneaux backend et HTTP. `vistara-ai` montre les quantiles d’inférence YOLO, les compteurs de détection/erreur, PatchCore, RAG, Whisper, étapes pipeline, disponibilité PostgreSQL/Redis et ressources du conteneur.

Les règles Prometheus de `ops/prometheus/alerts.yml` couvrent backend down, PostgreSQL/Redis indisponibles, HTTP 5xx, échec d’inférence et échec RAG. Les fenêtres de 1–2 minutes servent à ignorer un scrape isolé; les conditions d’erreur reposent sur au moins un échec mesuré dans les 5 dernières minutes. Aucun seuil de latence n’est créé sans SLO approuvé. Ces règles sont évaluées localement par Prometheus; aucun Alertmanager ou canal de notification n’est configuré.

Node Exporter/cAdvisor ne sont pas installés : Windows Docker Desktop expose une VM Linux intermédiaire, et un collecteur Linux ne donnerait pas une mesure fiable du CPU/RAM de l’hôte Windows sans configuration et droits spécifiques. Les valeurs cgroup affichées concernent le conteneur backend, pas le poste Windows. `up` mesure le scrape Prometheus et les gauges API sondent PostgreSQL/Redis; ce n’est pas un inventaire de santé de tous les conteneurs Docker.

## Commandes PowerShell

```powershell
docker compose up -d
docker compose --profile observability up -d prometheus grafana
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod 'http://127.0.0.1:9090/api/v1/query?query=up%7Bjob%3D%22vistara-backend%22%7D'
Invoke-RestMethod http://127.0.0.1:9090/api/v1/rules
```

Les métriques nécessitent la clé API; ne pas afficher cette valeur dans un terminal partagé. `docker compose down -v` n’est pas une procédure de redémarrage et supprimerait les volumes persistants.
