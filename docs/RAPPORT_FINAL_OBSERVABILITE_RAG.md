# Rapport final — Observabilité, monitoring IA et RAG

Date de constat : 22 décembre 2026. Les constats distinguent les essais exécutés de la configuration présente dans les fichiers. Aucun résultat de test indisponible n'est extrapolé.

## Synthèse

Les changements instrumentent les parcours backend IA et ajoutent un dashboard, des règles Prometheus, des contrôles de citation et un protocole d'évaluation RAG. Les tests ciblés déjà exécutés dans le conteneur ont passé (51). À la vérification finale, Docker Desktop refusait l'accès au socket `npipe`; il n'a donc pas été possible de redémarrer les services, de revalider en direct les métriques et les règles, ni de rejouer le benchmark. Les exécutions live de Grafana/Prometheus après ces changements restent à confirmer.

## Observabilité des modèles et du pipeline

| Point | Fichiers | Preuve / résultat | Statut |
|---|---|---|---|
| YOLO : compteur, durée, issues, hash de modèle, compte des détections | `backend/app/main.py` | Appels d'inférence instrumentés; sortie `/metrics` définit des compteurs et histogrammes avec labels bornés `model`, `model_version`, `outcome`. Test ciblé antérieur : suite incluse dans 51 tests réussis. Pas de nouvelle série live vérifiée pendant le blocage Docker. | Partiel — code et tests ciblés, live non vérifié |
| Quantiles d'inférence | `backend/app/main.py`, dashboard `ops/grafana/provisioning/dashboards/vistara-ai.json` | Buckets cumulés jusqu'à 10 s et `+Inf`; `histogram_quantile` permet des estimations p50/p95/p99, pas des percentiles exacts. La présence de valeurs dépend du trafic réellement observé. | Partiel — instrumentation présente, séries/dashboard après redémarrage non vérifiés |
| PatchCore : durée, erreurs, scores bruts | `backend/app/main.py` | Mesure de score d'anomalie renvoyé par le modèle et histogramme de score distinct; ce score n'est pas une probabilité ni une gravité calibrée. Aucun seuil métier n'est défini. | Partiel — instrumenté, exécution live récente non vérifiée |
| Whisper / étapes multimodales | `backend/app/main.py` | Durée et issue Whisper; étapes validation fichier, fusion, recherche RAG, génération, brouillon et revue technicien sont exposées selon le code instrumenté. Certaines étapes n'ont pas d'issue d'échec distincte sur toutes les branches. | Partiel |
| PostgreSQL, Redis et ressources | `backend/app/main.py`, `backend/app/db.py` | Gauge de santé basée sur `SELECT 1` et `PING` à timeout borné; CPU et mémoire lus depuis cgroup v2 du backend. Ces valeurs couvrent le conteneur, pas l'hôte Windows. Aucun Node Exporter/cAdvisor n'est configuré. | Partiel — mesures limitées au backend |

Les compteurs personnalisés résident en mémoire du processus et repartent à zéro au redémarrage. Prometheus conserve ses propres séries dans son volume. Les labels n'emploient pas les textes de document, les noms d'équipement ou les IDs d'inspection.

## Prometheus, Grafana et alertes

| Point | Fichiers | Preuve / résultat | Statut |
|---|---|---|---|
| Scrape backend protégé | `ops/prometheus/prometheus.yml`, `ops/prometheus/api_key`, `docker-compose.yml` | Configuration de scrape sur `/metrics` avec credential file monté en lecture seule. L'endpoint est protégé par clé côté API. Avant les derniers changements, le target backend était `up` et les métriques HTTP étaient visibles. | Partiel — état antérieur prouvé, configuration mise à jour non redémarrée |
| Alertes | `ops/prometheus/alerts.yml`, `ops/prometheus/prometheus.yml` | Règles backend down, PostgreSQL/Redis down, HTTP 5xx, erreurs d'inférence et erreurs RAG. Les seuils sont des fenêtres techniques de détection, sans seuil de qualité ou de latence arbitraire. Aucune livraison à Alertmanager/canal n'est configurée. | Partiel — fichiers présents, `promtool`/état firing non vérifiés dans cette session |
| Dashboard IA | `ops/grafana/provisioning/dashboards/vistara-ai.json` | Provisioning contient les panneaux YOLO, détections, PatchCore, RAG, Whisper, pipeline, dépendances et cgroup. La configuration du dashboard est persistée par provisioning en lecture seule; l'état Grafana utilise `grafana_data`. | Partiel — JSON à vérifier, provisioning live non confirmé |
| Dashboard overview existant | `ops/grafana/provisioning/dashboards/vistara-overview.json` | Le dashboard overview reste présent. | Partiel — présence fichier constatée, après-redémarrage non vérifié |

## RAG

| Point | Fichiers | Preuve / résultat | Statut |
|---|---|---|---|
| Ingestion et persistance | `backend/app/rag.py`, route d'ingestion dans `backend/app/main.py` | PDF/TXT/MD/DOCX, nettoyage, chunks de 1 200 caractères avec chevauchement 180, métadonnées, hash SHA-256 pour dédoublonnage; embeddings locaux normalisés et recherche cosinus avec ancre lexicale. Les fichiers présents dans un répertoire ne sont pas indexés automatiquement. | Partiel — code et cas unitaires ciblés vérifiés |
| Guide acier explicitement demandé | `data/documents/rag/Guide_RAG_detection_defauts_acier.pdf`, `docs/rag-demo/README.md` | Import manuel local par API vérifié : document 7, 10 chunks, version `guide_rag_non_normatif_non_procedure_2026-12-22`. Le texte avertit que ce n'est ni une procédure ni un standard d'acceptation. Son statut est inclus en métadonnée. | Terminé pour instance locale observée; pas d'auto-ingestion |
| Recherche, sources et citations | `backend/app/rag.py`, `backend/app/main.py` | Les références indiquent document/chunk et localisation disponible. La garde exige citation connue par phrase et recouvrement lexical. Elle ne prouve pas l'implication sémantique. | Partiel |
| Benchmark de recherche | `scripts/evaluate_rag.py`, `docs/rag-demo/evaluation-2026-12-22-observability-rag.json` | Dernier artefact préexistant : 20 questions, recall@3 1,00; source attendue top1 0,95; MRR 0,975; précision documentaire@3 0,70; proxy de fait top1 0,65; citation document+chunk 1,00; hors périmètre refusé 3/3. Six ambiguïtés : quatre sans source, deux récupèrent le guide. | Partiel — résultat réel mais antérieur au guide et à la dernière version du script |
| Fidélité et réponses ambiguës | mêmes fichiers, `docs/rag-demo/REVUE_HUMAINE_TEMPLATE.md` | Score sémantique automatisé nul/non évalué. Le 4/6 est le taux d'absence de source, non la fidélité. Deux questions de seuil récupèrent un document qui dit justement qu'il n'est pas un seuil normatif; une réponse générée doit être inspectée. | Partiel — grille humaine fournie, revue non exécutée |
| Parcours multimodal | `backend/app/main.py` | Le pipeline associe contexte d'inspection, transcription/résultats et recherche RAG selon le chemin; les sources documentaires sont distinctes des faits d'inspection. Pas de test E2E voix/RAG final exécuté après modifications. | Partiel |

## Tests et blocage d'exécution

Tests ciblés précédemment exécutés dans le service backend : `tests/test_rag.py`, `tests/test_analytics_live.py`, `tests/test_reports_api.py`, `tests/test_ai_observability.py` — **51 réussis**. Lors de la vérification finale, `docker compose` échoue avec permission refusée sur `npipe:////./pipe/docker_engine`; le Python de `.venv` ne contient pas `pytest`. Par conséquent, aucune suite complète récente, aucun contrôle `promtool`, aucune vérification API Prometheus/Grafana ni nouveau benchmark ne peut être attesté ici. Les configurations et expressions n'ont pas été prétendues exécutées.

## Actions de finition recommandées

1. Avec Docker Desktop accessible, lancer le profil observabilité sans supprimer de volume, vérifier la configuration/règles Prometheus et le statut du target.
2. Vérifier l'import du dashboard IA via Grafana, et confirmer que les panneaux produisent des séries après trafic représentatif sur chaque étape IA.
3. Relancer `scripts/evaluate_rag.py` contre l'instance qui contient le guide acier; examiner manuellement les six cas ambigus et annoter la fidélité séparément.
4. Ajouter un test Playwright voix/RAG et compléter les issues d'échec des étapes de génération/brouillon avant de qualifier l'observabilité de complète.

## Documents

Le détail opératoire est dans `docs/OBSERVABILITE.md`. Le protocole et les limites d'évaluation RAG sont dans `docs/rag-demo/README.md`. Ce rapport ne remplace pas l'ancien rapport de finalisation; il en constitue le complément ciblé observabilité/RAG.
