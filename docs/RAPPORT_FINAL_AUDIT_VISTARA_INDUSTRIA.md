# Vistara Industria — audit global final

**Date de constat : 22 décembre 2026.** Audit de l'arborescence locale et des artefacts présents. L'audit n'a ni modifié les bases, ni supprimé de données, ni touché au PBIX. Aucun commit, push, reset ou rebase n'a été lancé. L'état Git a été lu en mode lecture seule.

## 1. État initial et limites d'accès

Le dépôt contient une application FastAPI avec une interface statique, des modules vision, voix, RAG et analytics; des configurations Docker Compose; des données/modèles locaux; des scripts et rapports MLOps; et plusieurs documents de projet. Des travaux antérieurs avaient déjà modifié de nombreux fichiers avant cette passe.

Les services ne sont pas vérifiables en fonctionnement dans cette session : Docker refuse l'accès au socket Windows `npipe:////./pipe/docker_engine`. `kubectl` est installé, mais aucun contexte courant n'est configuré; ses requêtes tentent `localhost:8080` et échouent. L'API web, PostgreSQL, Redis, Prometheus, Grafana, l'interface et les tests dans les conteneurs n'ont donc pas pu être interrogés à nouveau. Les preuves historiques sont signalées comme telles ci-dessous.

## 2. Architecture réelle constatée

- API : FastAPI et SQLAlchemy, PostgreSQL en Compose; Redis déclaré comme dépendance; routes d'inspection, de transcription, d'analyse, RAG, rapports, validation et analytics.
- Vision : modèle YOLO ONNX existant, module PatchCore local avec poids configurés sous `patchcore/models`.
- Voix : module `backend/app/voice.py` charge faster-whisper à la demande depuis un répertoire local, sans téléchargement implicite; lexique métier optionnel.
- RAG : ingestion manuelle, stockage persistant dans l'application, embeddings multilingues locaux, recherche cosine et ancrage lexical.
- Observabilité : métriques HTTP et IA formées dans le backend, Prometheus et deux dashboards Grafana provisionnés via Compose.
- MLOps : DVC (`dvc.yaml`, `dvc.lock`, pointeurs et cache/remote local), SQLite MLflow sous `.mlflow/mlflow.db`, rapports Evidently et Pandera.
- Power BI : vues SQL et kit de fichiers DAX/JSON documentés; aucun PBIX trouvé dans l'arborescence auditée.
- Kubernetes : aucun manifeste de déploiement trouvé; aucun cluster/context actif accessible.

## 3. Statuts par chantier

Les statuts sont : **IMPLÉMENTÉ ET TESTÉ**, **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES**, **PARTIELLEMENT IMPLÉMENTÉ**, **ABSENT**, **BLOQUÉ**.

### 3.1 RAG

| Élément | Statut | Preuve et limites |
|---|---|---|
| Extraction PDF/TXT/Markdown/DOCX et indexation | **PARTIELLEMENT IMPLÉMENTÉ** | `backend/app/rag.py` et route document de `backend/app/main.py` prennent en charge ces formats. Découpage 1 200 caractères/180 de recouvrement, hash SHA-256, métadonnées de localisation et embeddings normalisés. Import déclenché explicitement; aucun parcours d'auto-ingestion de dossier. Les cas unitaires RAG font partie des 51 tests ciblés passés antérieurement, mais la suite n'a pas été relancée maintenant. |
| Guide acier demandé | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `data/documents/rag/Guide_RAG_detection_defauts_acier.pdf` est présent. Preuve historique d'import API : id 7, 10 chunks, version `guide_rag_non_normatif_non_procedure_2026-12-22`. Le PDF avertit qu'il ne s'agit ni d'une procédure, ni d'un standard d'acceptation, ni d'une consigne de sécurité. DB inaccessible pendant cette passe; conservation/état indexé courant non re-sondé. |
| Recherche et citations | **PARTIELLEMENT IMPLÉMENTÉ** | `backend/app/rag.py` calcule similarité cosinus et reranking lexical; références document/chunk/localisation sont prévues. La garde de citation est lexicale, exige une citation connue par phrase mais n'établit pas l'implication sémantique. |
| Évaluation retrieval | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `docs/rag-demo/evaluation-2026-12-22-observability-rag.json` contient l'exécution antérieure 20 questions : recall@3 1,00, source attendue top1 0,95, MRR 0,975, précision documentaire@3 0,70, proxy lexical de fait top1 0,65, champs citation document+chunk 1,00. Cette sortie précède l'intégration du guide dans le benchmark et n'est pas un test de réponses générées. |
| Refus / questions ambiguës | **PARTIELLEMENT IMPLÉMENTÉ** | 3/3 requêtes hors périmètre ont été refusées dans le benchmark historique. Sur 6 ambiguïtés, 4 ont renvoyé zéro source et 2 ont retrouvé le guide; les deux questions de seuil exigent une revue de réponse, car le document n'édicte pas de seuil. Score de fidélité automatisé `null`; revue humaine non effectuée. |
| Documents à compléter | **PARTIELLEMENT IMPLÉMENTÉ** | Le corpus actuel est étroit : deux résumés OSHA américains et un guide acier interne non normatif. Pour répondre à des questions normatives marocaines ou propres à une machine, il faut les procédures/consignes autorisées de l'organisation et les textes officiels applicables, versionnés avec provenance et dates. Aucun document externe supplémentaire n'a été ajouté dans cet audit. |

### 3.2 Reconnaissance vocale

| Élément | Statut | Preuve et limites |
|---|---|---|
| Intégration faster-whisper | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `backend/app/voice.py` sélectionne `small` par défaut, CPU/int8, résolution de bundle local et erreur explicite si absent. Appel API instrumenté dans `backend/app/main.py`; les tests unitaires mockent le modèle. Répertoire `data/models/whisper` non détecté dans l'état local audité. Pas de test d'inférence audio de cette passe. |
| Corpus audio et WER | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `reports/evaluations/commonvoice-wer-2026-12-22.json` consigne 30 extraits Common Voice réels et références, WER global 0,1801 sans lexique et 0,1830 avec lexique. Corpus de français conversationnel hors domaine, pas de consignes industrielles. L'artefact existe mais le calcul n'a pas été rejoué ici. |
| Intentions / commandes | **PARTIELLEMENT IMPLÉMENTÉ** | Même rapport : exactitude de règles 0,9333 sur un jeu uniquement négatif (phrases non industrielles attendues `inconnue`). Ce chiffre ne mesure pas le rappel/précision des commandes valides. Le test local du classifieur Ollama porte une erreur `URLError`; il n'est pas une évaluation réussie. Tests API/commande simulés existent. |
| Audio annoté Vistara | **ABSENT** | `data/voix/references.csv` référence `note01.m4a` à `note12.m4a`, mais aucun de ces 12 fichiers audio n'est dans `data/voix`; seul `question_fissures_synthetique.wav` (46 octets) est présent à la racine. Aucun WER Vistara ne doit être déduit de ces références. |
| Parcours navigateur voix | **BLOQUÉ** | Les rapports précédents indiquent 2 scénarios Playwright réussis et 1 voix ignoré faute d'audio utilisable. Playwright réel n'a pas pu tourner faute d'accès à l'application/Compose. |

### 3.3 Observabilité IA

| Élément | Statut | Preuve et limites |
|---|---|---|
| Définitions métriques | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `backend/app/main.py` définit compteurs et histogrammes pour requêtes, modèles, détections, pipeline, Whisper et RAG; quantiles estimés par buckets. La valeur PatchCore reste un score brut. Plusieurs valeurs nécessitent un trafic correspondant. |
| Scrape protégé | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `ops/prometheus/prometheus.yml`, fichier de credential et Compose configurent `/metrics` avec clé. Historique : target `vistara-backend` up et métriques HTTP observées avant les dernières extensions; pas de série IA live recontrôlée maintenant. |
| Dashboards/alertes | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `ops/grafana/provisioning/dashboards/vistara-ai.json` parse comme JSON et contient 12 panneaux. `ops/prometheus/alerts.yml` vise backend down, dépendances, HTTP 5xx, inference et RAG. Aucune validation `promtool`, aucune requête PromQL contre Prometheus ni état d'alerte live n'a été disponible. Pas de canal Alertmanager documenté. |
| Ressources et dépendances | **PARTIELLEMENT IMPLÉMENTÉ** | Checks DB/Redis et métriques cgroup v2 du backend configurés. Pas de mesure fiable de l'hôte Windows; Node Exporter/cAdvisor absents. |

### 3.4 Power BI et données analytiques

| Élément | Statut | Preuve et limites |
|---|---|---|
| Vues et granularités | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | Migrations SQL `backend/migrations/versions/20261215_0001...0005...` définissent `bi_fact_*`, `bi_dim_equipment` et `bi_dim_date`. Les faits portent timestamps (`created_at`, `occurred_at`); dimension date dérivée de dates et relations doivent être reliées sur la date tronquée, pas directement comme datetime si l'heure diffère. SQL/vue non interrogées en live pendant cette session. |
| DAX | **PARTIELLEMENT IMPLÉMENTÉ** | `docs/powerbi/mesures.dax` définit nombre d'inspections, provenance réelle, validations, contradictions, boîtes YOLO, score brut et durée. Les mesures ne sont pas exécutées dans un PBIX; score brut et comptage détection ne sont pas métriques d'accuracy. |
| Fichier PBIX et rendu | **ABSENT** | Recherche récursive : aucun `.pbix`; documentation `docs/POWER_BI.md` précise que le kit doit être assemblé dans Power BI Desktop. Aucun écrasement n'a eu lieu. Connexion PostgreSQL et relations n'ont pas pu être validées via Desktop. |

### 3.5 MLOps

| Élément | Statut | Preuve et limites |
|---|---|---|
| DVC | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `.dvc/config`, `.dvc/config.local`, `.dvc` cache/storage, pointeurs, `dvc.yaml` et `dvc.lock` présents. Stages YAML : évaluation YOLO, rapport Evidently, résumé RAG. `dvc` n'est pas disponible dans le PATH de cette session; `dvc status` et vérification cache/remote impossibles. Pas de `dvc repro` effectué. |
| YOLO évaluation | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | Rapport présent pour 360 images/839 boîtes, protocole custom AP IoU 0,50:0,95 : mAP50 0,7395, mAP50-95 0,3993, précision 0,110 et rappel 0,9559 au seuil bas 0,001. Le rapport indique clairement split validation réutilisé, NMS OpenCV et absence de garantie terrain. Ces valeurs ne sont pas comparables sans protocole identique. |
| Evidently | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | Rapport JSON/HTML/manifest générés; analyse temporelle rétrospective de dossiers `non_verifiee`, 4 références contre 18 actuelles. DriftedColumnsCount 0/5 selon le seuil configuré; p-values sont calculées. Pas de vérité terrain, cohorte petite/déséquilibrée; ne mesure ni accuracy ni dérive conceptuelle et n'est pas une alerte de production. Artefact présent, pipeline non rejoué. |
| MLflow / Registry | **IMPLÉMENTÉ ET TESTÉ** | Lecture SQLite `.mlflow/mlflow.db` : expérience `vision-industria-model-evaluation`, 2 runs `FINISHED`, 2 versions READY du modèle `vision-industria-yolo11-onnx`, métriques mAP50/mAP50-95 sur le run candidat. Alias actuel `champion` → v1 et `candidate` → v2 : rollback vers v1 reflété dans l'état final local. Les deux versions référencent la même empreinte et source `file:///data/best.onnx`; MLflow suit l'enregistrement/mesures, pas une copie autonome des poids. L'audit a lu la base SQLite directement, sans mutation. |
| Prefect | **ABSENT** | Non présent dans le flux d'orchestration actif observé. DVC couvre les trois pipelines versionnés actuels. Intégration non justifiée tant qu'un besoin de planification, retries distribués, UI ou orchestration multi-étapes n'est pas établi. |
| Pandera | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `backend/app/data_quality.py`, tests et script de validation présents. Rapport antérieur : validation lecture seule de 74 lignes exportées, 0 conflit. Les schémas ne remplacent pas les contraintes DB ni une validation métier exhaustive. |
| MAPIE | **ABSENT** | Pas de MAPIE repéré. L'objet principal est la détection d'objets et l'anomalie PatchCore; une calibration conforme exige une cible et un jeu de calibration échangeable, et n'établit pas de décision de sécurité. Pas d'intégration recommandée sans objectif de couverture défini et protocole de calibration approprié. |

### 3.6 Kubernetes et DevOps

| Élément | Statut | Preuve et limites |
|---|---|---|
| Cluster, nœuds, namespaces et pods | **BLOQUÉ** | `kubectl v1.36.1` installé. `kubectl config current-context` indique qu'aucun contexte n'est défini; `get nodes/namespaces` échouent sur `localhost:8080`. L'installation Kubernetes mentionnée par l'utilisateur n'est pas confirmée comme cluster actif utilisable. |
| Manifests, probes, volumes, secrets, ingress | **ABSENT** | Aucun YAML Kubernetes/Helm détecté. Les probes, storage, secrets et services actuellement décrits sont ceux de Compose, pas Kubernetes. Aucun deuxième environnement créé. |
| Compose | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `docker-compose.yml` définit Postgres, Redis, backend et profils Prometheus/Grafana/MLflow; ports hôte backend/Postgres/monitoring liés à loopback, volumes `pgdata`, `prometheus_data`, `grafana_data`, healthchecks DB/backend/Redis. Pas de `docker compose config` ni d'état service courant possible dans cette session. Pas de `down -v` lancé. |
| Choix d'architecture | **IMPLÉMENTÉ ET TESTÉ** | Pour le poste/prototype actuel, Compose garde une empreinte simple et partage les volumes locaux. Kubernetes ajouterait manifests, stockage, secrets, ingress et exploitation sans preuve de besoin multi-nœuds. Kind/Minikube seraient environnements locaux isolés à créer seulement après inventaire des ressources et décision explicite; migration non recommandée maintenant. |

### 3.7 Audit du dépôt, de sécurité et de l'application

| Élément | Statut | Preuve et limites |
|---|---|---|
| CI GitHub Actions | **IMPLÉMENTÉ MAIS NON TESTÉ EN CONDITIONS RÉELLES** | `.github/workflows/tests.yml`, déclencheurs push/PR sur `main`, Python 3.11, dépendances, Compose config, tests API et MLOps, compileall et JSON dashboard. Pas d'accès/contrôle à une dernière exécution distante pendant cette session. Aucun CD/déploiement repéré. |
| Tests | **PARTIELLEMENT IMPLÉMENTÉ** | Tests backend unitaires/API et tests scripts existent; précédent constat ciblé : 51 tests passés. Suite complète pas relancée, pytest absent de `.venv`, Docker inaccessible. Frontend Playwright historique : 2 passés/1 voix ignoré; pas d'exécution actuelle. |
| Clé/secrets | **PARTIELLEMENT IMPLÉMENTÉ** | Routes de données et `/metrics` utilisent `X-API-Key`; `.env` ignoré, `.env.example` existe, Compose monte une clé Prometheus en lecture seule et bind les ports sensibles en localhost. Modèle est une clé partagée, sans identité/roles. Aucun contrôle complet de secrets des fichiers tracked ni scan vulnérabilités de dépendances n'a été exécuté. Aucun secret n'est reporté ici. |
| Santé des dépendances | **BLOQUÉ** | Aucun audit vulnérabilité (OSV/pip-audit/npm audit) exécuté; pas de réseau/outil attesté et pas d'installation faite. `package-lock.json` existe; workflows pin les actions majeures par tag. |
| Application live/ergonomie | **BLOQUÉ** | Les sources statiques/API et anciens résultats Playwright existent, mais l'application ne pouvait pas être ouverte puisque Docker/endpoint indisponibles. Aucun écran ni flux courant n'est déclaré testé dans cette passe. Les données démo et composants décoratifs ne sont pas qualifiés davantage sans UI/API live. |
| Fichiers lourds/artefacts | **PARTIELLEMENT IMPLÉMENTÉ** | Poids ONNX, modèles PatchCore, corpus Common Voice, rapport HTML Evidently (≈3,75 MB) et notebooks présents; DVC pointeurs et règles `.gitignore` visibles. État d'index/objets Git recueilli via `git status` : changements staged, non staged et non suivis. Aucun nettoyage ni modification des index. |

## 4. Problèmes corrigés dans cette passe

Aucun bug applicatif reproductible n'a pu être reproduit en conditions live, l'API et Compose étant inaccessibles. Aucun code, modèle, données, pipeline, configuration Kubernetes ou PBIX n'a été changé. Le travail de cette passe est l'audit statique et la rédaction du présent rapport. Les corrections précédentes au RAG, à l'instrumentation et aux dashboards sont décrites dans `docs/RAPPORT_FINAL_OBSERVABILITE_RAG.md`; cette session ne les a pas rejouées.

## 5. État Git observé

Le résultat de `git status --short --branch` indiquait `main...origin/main` ainsi qu'un volume important de changements déjà présents dans les trois états : staged (préfixe `A`/`M` en première colonne), non staged (seconde colonne) et non suivis (`??`). Cela couvre notamment `.dvc`, `dvc.yaml`/`dvc.lock`, backend, `docker-compose.yml`, dashboards, rapports et documentation. Cette photographie n'est pas une attribution de ces changements à la passe d'audit. Aucun fichier n'a été stage/unstage et aucun état Git n'a été modifié intentionnellement.

## 6. Problèmes restant à résoudre

1. Rétablir l'accès contrôlé à Docker Desktop et vérifier services, migrations/health, API, scrape, alertes, dashboards et tests sans recréer/supprimer les volumes.
2. Rendre disponible un bundle local faster-whisper ou monter le chemin correct, puis tester un clip industriel consenti et fournir des audios correspondant aux 12 références `data/voix/references.csv`.
3. Créer un test de commandes positives et négatives avec classes d'intentions, mesure précision/rappel/F1 et matrice de confusion; ne pas utiliser le score Common Voice négatif seul comme précision de commandes.
4. Rejouer le benchmark RAG sur le corpus courant incluant le guide; ajouter jugement humain de pertinence passage/fidélité et scénarios d'abstention; ne pas confondre classement de source avec qualité de réponse.
5. Exécuter avec DVC installé les contrôles `status`/cache/remote et la reproduction des stages dans un environnement contrôlé.
6. Vérifier le modèle Power BI dans Desktop sur les vues réelles, relations date au grain `date`, filtres, mesures et provenance; ne pas fabriquer un PBIX sans le besoin et les données.
7. Installer/activer le cluster Kubernetes uniquement sur décision séparée; concevoir stockage persistant, secrets, probes et migration réversible avant déploiement.
8. Vérifier workflow GitHub distant et vulnérabilités de dépendances dans les environnements autorisés.

## 7. Recommandations priorisées

| Priorité | Action |
|---|---|
| P0 | Rendre l'environnement local accessible et obtenir des preuves live de l'état actuel avant toute mutation de données. Confirmer sauvegarde/volumes par lecture seule. |
| P1 | Compléter les audios annotés industriels et mesurer WER/intentions sur ce corpus; obtenir un scénario Playwright de voix déterministe. |
| P1 | Rejouer RAG avec guide, relire les abstentions sur seuil/tolérance et faire une évaluation humaine de fidélité avec source. |
| P1 | Contrôler Prometheus config/rules avec `promtool`, puis panneaux/alertes et métriques réellement observées après requêtes représentatives. |
| P2 | Valider le modèle Power BI dans Desktop et corriger/consigner les relations à partir du schéma réel; ne pas présenter le kit comme PBIX opérationnel. |
| P2 | Exécuter `dvc status -c` et reproductions, puis audit dépendances hors ligne/en CI selon environnement autorisé. |
| P3 | Considérer Kubernetes seulement si l'objectif de déploiement multi-réplique ou d'orchestration dépasse le poste local; garder Compose comme référence jusqu'à un plan de migration accepté. |

## 8. Tests et commandes de cette passe

| Contrôle | Résultat |
|---|---|
| Lecture SQLite MLflow | Réussie en lecture seule : 2 runs, 2 versions READY, alias champion/candidate et métriques inspectés. |
| JSON dashboard IA | Réussi : document valide, 12 panneaux. |
| Compilation Python `compileall` | Réussie pour `backend/app` et `scripts/evaluate_rag.py`; ce contrôle de syntaxe ne remplace pas pytest. |
| Tests Python actuels | Bloqués : `.venv` ne contient pas pytest; Docker daemon inaccessible. 51 tests ciblés sont un résultat antérieur, non relancé ici. |
| DVC | Bloqué : commande `dvc` absente du PATH. Pas de repro/status effectué. |
| Kubernetes | Bloqué : aucun context actif, API non accessible. |
| API, PostgreSQL, Redis, Prometheus, Grafana | Bloqués : accès Docker pipe refusé. |
| PBIX/Power BI Desktop | PBIX absent dans recherche récursive; connexion et rendu non testables. |
| Git | Lecture de status/diff uniquement; aucune mutation Git. |

## 9. Fichiers modifiés par cette passe

- `docs/RAPPORT_FINAL_AUDIT_VISTARA_INDUSTRIA.md` — nouveau rapport d'audit.

Les fichiers cités comme éléments audités ne sont pas tous modifiés par cette passe. Aucun artefact, dataset, modèle, rapport source, volume ou PBIX n'a été supprimé ou remplacé.
