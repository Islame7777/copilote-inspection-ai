# Audit final de conformité académique — Vision Industria

**Date : 22 décembre 2026**  
**Périmètre :** cahier des charges de finalisation fourni, état local du dépôt, preuves d’exécution disponibles dans cette session et exécutions consignées dans le rapport de finalisation.  
**Opérations Git :** aucune. Aucun fichier de code/configuration/donnée n’a été modifié pour cet audit; seul ce document est créé à la demande.

> **Mise à jour de finalisation (22 décembre 2026).** La phrase ci-dessus décrit l’audit initial et n’est plus l’état final du workspace. Après l’audit, les corrections locales autorisées et les évaluations ont été réalisées. Les statuts actualisés, preuves de tests, résultats MLflow/DVC/Evidently et limites sont dans [RAPPORT_FINAL_CONFORMITE.md](RAPPORT_FINAL_CONFORMITE.md), qui remplace ce snapshot initial. Aucun commit ni push Git n’a été effectué.

## Synthèse

Le cœur applicatif (API, détection, persistance, revue humaine et tests backend) est opérationnel et a été exercé. L’ajout de dépendances et d’outils locaux ne suffit toutefois pas à satisfaire plusieurs exigences académiques : le run MLflow ne contient pas de métrique d’évaluation mesurée, DVC ne versionne aucun dataset ni poids et son remote ne contient pas d’objet, aucun contrôle Evidently n’a été exécuté, et le parcours E2E voix est ignoré. La CI distante n’est pas vérifiable. Le rapport projet et le guide gardent également des affirmations historiques contradictoires avec l’état final.

## 1. MLflow Tracking et Model Registry

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Tracking d’expériences | `backend/Dockerfile.mlops`, `backend/mlops-requirements.txt`, `docker-compose.yml`, `scripts/mlflow_registry.py` | Une expérience `vision-industria-model-evaluation` et un run `register-…` ont été créés avec le tracking SQLite local `sqlite:////workspace/.mlflow/mlflow.db`; le fichier `.mlflow/mlflow.db` existe. | Paramètres enregistrés : nom, format, SHA-256 et version de dataset déclarée. Artefact `model_manifest.json` journalisé. | **PARTIEL** |
| Métriques d’évaluation | `scripts/mlflow_registry.py` | Le script accepte `--metric NAME=VALUE`, mais la commande de registre exécutée ne comportait aucun argument `--metric`. | Le run réel n’a pas de métrique YOLO, PatchCore, WER ou benchmark. Les métriques publiées dans d’autres rapports n’ont pas été associées à ce run. | **NON RÉALISÉ** |
| Versionnement et provenance des datasets | `scripts/mlflow_registry.py`, `dvc.yaml` | Le manifeste annonce `local-unversioned; no dataset copied into MLflow`. | La valeur est une chaîne de constat, pas un identifiant de version de dataset vérifié. Aucune association à une révision DVC. | **NON RÉALISÉ** |
| Registry et candidat | `scripts/mlflow_registry.py` | Création réelle de la version 1 `vision-industria-yolo11-onnx`; le candidat utilise l’alias `candidate`. ONNX Runtime a ouvert le fichier et confirmé entrée `images`, sortie `output0`, provider CPU. | Enregistrement de la source existante `/data/best.onnx` et vérification de compatibilité réussis. La source est un chemin local partagé, non un artefact autonome portable. | **TERMINÉ ET TESTÉ** |
| Promotion | `scripts/mlflow_registry.py` | La version 1 a été vérifiée puis assignée à l’alias `champion`. | Promotion explicite testée pour ce modèle. Pas de contrôle des métriques de qualité ou de seuil avant promotion, au-delà de l’ouverture ONNX. | **PARTIEL** |
| Retour arrière | `scripts/mlflow_registry.py` | La commande `rollback --version N` existe et réutilise la vérification ONNX avant de réassigner l’alias. L’aide CLI a été affichée. | Aucun retour arrière n’a été exécuté; une seule version a été enregistrée, donc aucune version précédente n’est disponible pour un essai. | **TERMINÉ MAIS NON TESTÉ** |

**Conclusion académique :** le tracking technique et un Registry local existent, mais l’exigence prioritaire de comparer des expériences réelles avec paramètres, métriques, artefacts utiles et provenance des données n’est que partiellement satisfaite.

## 2. DVC — datasets, artefacts, pipeline et Git

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Initialisation et remote | `.dvc/config`, `.dvc/config.local`, `.dvcignore`, `.gitignore` | DVC a été initialisé; `dvc remote list` a retourné `local /workspace/.dvc/storage`; `.gitignore` exclut ce répertoire. | Remote configuré sur disque local, sans service distant. Le répertoire du remote ne contient actuellement aucun fichier. | **PARTIEL** |
| Pipeline reproductible | `dvc.yaml`, `dvc.lock`, `scripts/summarize_rag.py`, `docs/rag-demo/evaluation-2026-12-22.json` | `dvc repro` a exécuté `summarize_rag_benchmark`; `dvc status` a répondu « Data and pipelines are up to date ». La sortie locale `evaluation-summary.json` existe. | Un seul stage résume un benchmark déjà calculé. Ce n’est ni un pipeline d’entraînement ni une évaluation qui interroge à nouveau l’API. | **PARTIEL** |
| Versionnement de datasets et poids | `dvc.yaml`, `.gitignore`, `data/`, `patchcore/models/` | Aucun dataset, annotation ou poids n’est une dépendance/sortie DVC; les jeux et poids restent ignorés/non suivis par DVC. | Le cahier des charges demande des datasets et artefacts adaptés : cette exigence n’est pas satisfaite. Aucune donnée volumineuse n’a été déplacée. | **NON RÉALISÉ** |
| Stockage et reproductibilité inter-clones | `.dvc/config.local`, `.dvc/storage/`, `dvc.lock` | Le stage local est à jour, mais le remote est vide; aucun `dvc push` n’a été exécuté. | Le résumé existe dans le workspace/cache local. Un autre clone ne peut pas le récupérer depuis le remote configuré. | **PARTIEL** |
| Cohérence Git/DVC | `.dvc/`, `dvc.yaml`, `dvc.lock`, `docs/rag-demo/.gitignore` | Les fichiers de définition et lock sont présents dans le workspace. | Pour respecter la consigne « aucune opération Git », l’index et le statut Git n’ont pas été inspectés. Il est donc impossible de certifier qu’un clone/version Git contient les métadonnées DVC nécessaires. | **BLOQUÉ** |

**Conclusion académique :** DVC est initialisé, mais le versionnement effectif des données/modèles et la réplication du stockage ne sont pas en place. Le stage de résumé est une preuve de pipeline limitée, pas une preuve de traçabilité du cycle ML.

## 3. CI/CD GitHub Actions

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Déclencheurs et tests | `.github/workflows/tests.yml` | Lecture du YAML : déclencheurs `push` et `pull_request` ciblant `main`; runner `ubuntu-latest`; Python 3.11; installation des requirements runtime et Pandera; exécution `python -m pytest -q`. | Workflow CI de test défini. Aucun `workflow_dispatch`, déclencheur planifié ou déploiement/CD. | **PARTIEL** |
| Configuration Compose dans CI | `.github/workflows/tests.yml`, `.env.example`, `docker-compose.yml` | Le workflow copie `.env.example` en `.env` puis appelle `docker compose config --quiet`. La configuration Compose a aussi été validée localement. | Le YAML est présent et la configuration s’analyse. Cette vérification ne démarre pas les conteneurs et ne valide pas les identifiants PostgreSQL à l’exécution. | **TERMINÉ ET TESTÉ** |
| Tests locaux comparables | `backend/tests/`, `backend/tests/conftest.py` | Exécution réelle locale en conteneur : **127 passed, 0 failed**. | C’est une exécution locale de pytest, pas l’exécution exacte du job GitHub Actions (qui installe dans un environnement Python direct). | **TERMINÉ ET TESTÉ** |
| Dernière exécution distante | `.github/workflows/tests.yml`, [page Actions du dépôt](https://github.com/Islame7777/copilote-inspection-ai/actions) | Aucune URL/ID/log de run distant vérifiable n’est disponible. La page et l’API GitHub n’ont pas été accessibles via les outils de lecture web de cet audit. | Il est impossible d’affirmer que le dernier run distant a réussi, échoué ou même été déclenché. | **BLOQUÉ** |

Le workflow est de la CI, pas une chaîne CI/CD : aucune construction/push d’image ni étape de déploiement n’y figure. Aucun push n’a été fait pour déclencher un run.

## 4. RAG : récupération, classement et fidélité

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Ingestion, index et citations | `backend/app/rag.py`, `backend/app/embeddings.py`, `backend/tests/test_rag.py`, `docs/rag-demo/` | Tests unitaires/API; corpus composé de deux synthèses OSHA; réponse de recherche avec identifiants document/chunk. | Extraction, segmentation, embeddings locaux et recherche cosine fonctionnels sur petit corpus. Les citations renvoient à des chunks identifiés. | **TERMINÉ ET TESTÉ** |
| Recall@3 | `scripts/evaluate_rag.py`, `docs/rag-demo/evaluation-2026-12-22.json` | 20 questions écrites à partir des deux synthèses; la source attendue apparaît dans le top 3 pour 20/20. | Recall@3 = **1,00**. Cela mesure la présence du document attendu dans les trois premiers résultats. | **TERMINÉ ET TESTÉ** |
| Classement de source | Mêmes fichiers | 19/20 sources attendues en première position; MRR = 0,975. | Top 1 = **0,95**; MRR = **0,975**. Ce sont des mesures de rang de documents, pas de vérité de réponse. | **TERMINÉ ET TESTÉ** |
| Support du passage et citation | Mêmes fichiers | Le proxy cherche un terme/fait prédéfini dans le passage top 1; le contrôle de citation vérifie présence du nom de document et chunk id. | Présence du fait lexical = **0,65**; métadonnées de citation valides = **1,00**. Ce dernier taux ne confirme ni que la réponse est correcte ni que la citation la soutient sémantiquement. | **PARTIEL** |
| Fidélité des réponses | `backend/app/rag.py`, `scripts/evaluate_rag.py` | Le chemin de recherche produit une proposition extractive générique avec les passages. Aucun score de fidélité de réponse générée n’est calculé. | **Non mesurée.** Pas d’évaluation de réponse générée, d’annotation de support sémantique ou de faithfulness. Trois refus hors périmètre sur trois sont encourageants mais trop peu nombreux pour établir une généralité. | **NON RÉALISÉ** |

La recherche applique bien un **reranking lexical** en plus du score cosine (`score_reclassement_lexical`). La limitation écrite dans le JSON d’évaluation — « No generative answer or reranker… » — est inexacte sur le reranker lexical; il n’y a simplement pas de reranker appris/cross-encoder. Qdrant n’est pas utilisé.

## 5. Voix et Faster-Whisper

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Intégration au parcours inspection | `backend/app/voice.py`, `backend/app/main.py`, `backend/app/fusion.py` | `/inspections` accepte un audio facultatif, appelle `voice.transcrire`, conserve le transcript et transmet texte/détections à la fusion; `/transcriptions` existe pour le mode seul. Le code vérifie bundle local et formats. | Parcours image/audio codé; si Whisper est indisponible, le résultat image continue avec statut vocal indisponible. | **PARTIEL** |
| WER | `backend/app/evaluer_common_voice.py`, `backend/app/evaluer_voix.py`, `docs/JOURNAL_FINAL.md`, README et rapport de finalisation | Résultat antérieurement consigné sur 30 extraits Common Voice FR : **18,01 %** sans lexique, **18,30 %** avec lexique, 672 mots. | Mesure réelle documentée mais corpus généraliste, pas représentatif de commandes industrielles; le lexique ne s’améliore pas sur cet échantillon. Ne pas la présenter comme WER métier. | **TERMINÉ ET TESTÉ** |
| Tests unitaires/API et fusion | `backend/tests/test_voice.py`, `backend/tests/test_fusion.py`, tests API | Ces tests figurent dans la suite ayant passé 127 tests. | Entrées invalides, erreurs et règles de fusion sont testées; la couverture par fixtures/mocks ne prouve pas que le vrai micro et Whisper fonctionnent ensemble de bout en bout. | **TERMINÉ ET TESTÉ** |
| Scénario voix Playwright | `e2e/voice/question-image.spec.js`, `e2e/voice/wav.js`, `playwright.voice.config.cjs` | Le scénario appelle `test.skip` si le WAV PCM est absent/invalide ou si l’image de référence manque. Exécution E2E consignée : 2 réussis, 1 ignoré. | Le parcours navigateur capture le micro virtuel et vérifie transcription/intention/réponse, mais il n’a pas été exécuté faute de fixture WAV adaptée. | **BLOQUÉ** |

## 6. Evidently et dérive

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Dépendance disponible | `backend/mlops-requirements.txt`, `backend/Dockerfile.mlops` | Evidently est listé et l’image MLOps l’a installé lors de sa construction. | Présence de la librairie dans l’environnement outil, pas dans le runtime API. | **TERMINÉ MAIS NON TESTÉ** |
| Contrôle réel de dérive/qualité/modèle | Aucun script d’évaluation Evidently ou rapport repéré; `data/` et base existants | Aucun rapport, aucun run, aucune baseline/courante comparable ni labels d’évaluation disponibles. | Aucun contrôle Evidently réellement exécuté. Ne pas confondre Pandera (validation de schéma) et Evidently (analyse de dérive). | **NON RÉALISÉ** |

## 7. Prometheus et Grafana

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Collecte Prometheus | `backend/app/main.py`, `ops/prometheus/prometheus.yml`, `ops/prometheus/api_key.example`, Compose | Cible `vistara-backend` vue `up`; requête Prometheus `sum(vistara_http_requests_total)` a retourné 185 au moment de la vérification. La collecte utilisait l’authentification `ApiKey`. | Scrape réel et compteurs HTTP collectés. | **TERMINÉ ET TESTÉ** |
| Couverture des métriques | `backend/app/main.py`, `ops/grafana/provisioning/dashboards/vistara-overview.json` | Le code expose compteurs de requêtes par route/méthode/statut et durée cumulée. | Pas de métriques dédiées aux latences/débits modèle IA, FPS, résultats d’inférence ou durée métier au format Prometheus. Les temps pipeline existent aussi en base/analytics mais ne sont pas exportés comme mesures Prometheus. Compteurs applicatifs remis à zéro au redémarrage. | **PARTIEL** |
| Dashboard et datasource | `ops/grafana/provisioning/dashboards/vistara.yml`, `vistara-overview.json`, `ops/grafana/provisioning/datasources/prometheus.yml` | Grafana health `ok`; API de recherche retourne une entrée de type dossier et **un dashboard** `vistara-overview`. | Un dashboard provisionné couvre disponibilité, trafic HTTP, durée moyenne calculée, POST inspections/minute et erreurs 5xx. Aucun dashboard distinct d’inférence IA. | **PARTIEL** |
| Persistance de configuration et séries | `docker-compose.yml`, fichiers de provisionnement | Configuration YAML/JSON montée en lecture seule; volumes nommés `prometheus_data` et `grafana_data`; ports liés à localhost. | Configuration versionnable et stockage des séries/données Grafana persistants en Docker. Un seul fichier de dashboard est provisionné; la configuration source n’est pas embarquée dans le volume. | **TERMINÉ ET TESTÉ** |

Le rapport final précédent annonçait « deux dashboards visibles »; la vérification API montre un dossier Grafana et un seul dashboard, pas deux dashboards. `docs/GUIDE_SOUTENANCE.md`, question 17, dit encore qu’aucun dashboard n’a été vérifié : cette réponse est obsolète.

## 8. Sécurité

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Secret API hors code | `.env`, `.env.example`, `.gitignore`, `ops/prometheus/api_key` | Clé locale générée dans `.env`; fichier Prometheus local alimenté depuis cette clé; ces chemins sont ignorés. Aucun secret n’est reproduit ici. | Pas de clé réelle dans l’exemple; les valeurs locales ne sont pas suivies par Git selon configuration d’exclusion. | **TERMINÉ ET TESTÉ** |
| Routes protégées | `backend/app/main.py`, `backend/app/static/app.js`, `backend/app/static/login.html`, `backend/tests/test_security.py` | Vérification locale : `/inspections` renvoie 401 sans clé, 200 avec `X-API-Key`; tests dédiés et OpenAPI déclarent le schéma. | Routes de données protégées quand `API_KEY` est défini; `/health`, UI, docs/OpenAPI et fichiers statiques publics. UI stocke la clé de session dans `sessionStorage`; WebSocket utilise un sous-protocole dédié. | **TERMINÉ ET TESTÉ** |
| Durcissement et déploiement | Compose / middleware | Binding API, Prometheus et Grafana sur `127.0.0.1`; clé partagée unique. | L’authentification est optionnelle si `API_KEY` absent; pas de comptes/roles, rotation ou révocation centralisée. Aucun TLS (liaison locale). Compose contient aussi le mot de passe PostgreSQL `copilote` en dur. Ne pas exposer ce Compose tel quel sur un réseau partagé. | **PARTIEL** |

## 9. Docker, volumes et lancement

| Exigence | Fichiers concernés | Preuve d’exécution | Résultat | Statut |
|---|---|---|---|---|
| Services principaux | `docker-compose.yml`, `backend/Dockerfile` | DB PostgreSQL, Redis et backend ont été démarrés; les trois étaient healthy. Migration `20261215_0005`; 74 inspections avant/après reconstruction. | API locale fonctionnelle avec PostgreSQL/Redis. Le volume PostgreSQL existant a été conservé. | **TERMINÉ ET TESTÉ** |
| Healthchecks et persistance | `docker-compose.yml` | Healthchecks `pg_isready`, `redis-cli ping` et appel HTTP `/health`; volume nommé `pgdata`, bind mount `./data:/data`. | PostgreSQL persiste dans volume; les données/modèles utilisent le répertoire hôte. Redis n’a pas de volume déclaré, donc sa persistance après recréation n’est pas garantie. Prometheus/Grafana utilisent des volumes nommés. | **PARTIEL** |
| Compose et procédures | `docker-compose.yml`, `.env.example`, README | `docker compose config --quiet` a réussi; les services ont été lancés en local. | Lancement documenté pour services principaux et profils d’observabilité/MLOps. Mais les variables PostgreSQL de `.env.example` ne sont pas reliées à `POSTGRES_*` du service DB, dont le mot de passe est codé `copilote`; copier l’exemple tel quel risque d’échouer à la connexion. Compose `config` valide la syntaxe, pas l’authentification DB effective. | **PARTIEL** |

## 10. Exigences du cahier des charges et priorités

| Priorité / exigence | Fichiers principaux | Preuve | Résultat académique | Statut |
|---|---|---|---|---|
| **Essentiel P0 — API inspection, détection, revue humaine, PostgreSQL** | `backend/app/main.py`, `vision.py`, `patchcore.py`, migrations, tests | API réelle, migrations et base vérifiées; 127 tests passent; revue/validation via routes. | Socle opérationnel, décision humaine conservée. Mesures de performance modèle restent des exemples, pas mAP/AUROC recalculés. | **TERMINÉ ET TESTÉ** |
| **Essentiel P0 — parcours audio et fusion multimodale** | `backend/app/voice.py`, `fusion.py`, routes et tests | Appel réel codé dans `/inspections`; tests unitaires/API; WER généraliste consigné. Playwright voix ignoré. | Intégration présente; parcours navigateur et performance sur commandes métiers non démontrés. | **PARTIEL** |
| **Essentiel — traçabilité modèle par prédiction** | `backend/app/main.py`, `backend/app/vision.py`, modèle DB | Chaque prédiction contient le nom logique du détecteur/modèle (ex. `best.onnx`/YOLO); registre MLflow local pour une version. | La version/empreinte du modèle n’est pas démontrée comme enregistrée dans chaque inspection; l’exigence de traçabilité fine reste incomplète. | **PARTIEL** |
| **P1 essentiel — Pandera** | `backend/app/data_quality.py`, `backend/tests/test_data_quality.py`, `scripts/validate_data.py` | Contrats intégrés aux sorties YOLO/PatchCore et validation de l’export de 74 lignes; 0 conflit. | Couverture réelle utile, mais l’ensemble des vues analytics et données d’entraînement n’est pas certifié. | **PARTIEL** |
| **P1 essentiel — MLflow Tracking/Registry** | `scripts/mlflow_registry.py`, image MLOps | Un run, manifeste et version candidate/champion réels; CLI rollback présent. | Métriques absentes du run, dataset non versionné et rollback non exécuté. | **PARTIEL** |
| **P1 essentiel — DVC** | `.dvc/`, `dvc.yaml`, `dvc.lock` | Stage de synthèse exécuté et status à jour. | Aucun vrai dataset/modèle versionné; remote vide; cohérence Git non inspectée. | **PARTIEL** |
| **P1 essentiel — GitHub Actions** | `.github/workflows/tests.yml` | Workflow et syntaxe Compose vérifiés; pytest local 127 passe. | Exécution distante non vérifiable; pas de build/publish/deploy. | **PARTIEL** |
| **P2 — RAG et évaluation** | `backend/app/rag.py`, `scripts/evaluate_rag.py`, résultats JSON | 20 requêtes et refus hors périmètre exécutés. | Récupération/classement mesurés; fidélité réelle non mesurée et corpus trop petit. | **PARTIEL** |
| **P2 — voix/évaluation** | `backend/app/evaluer_common_voice.py`, `e2e/voice/` | WER antérieur; E2E voix ignoré. | WER généraliste disponible; test métier intégré manquant. | **PARTIEL** |
| **P2 — Evidently** | `backend/mlops-requirements.txt`, image MLOps | Dépendance installée, aucun rapport/script de drift. | Monitoring de dérive non réalisé. | **NON RÉALISÉ** |
| **P2 — Prometheus/Grafana** | `ops/`, Compose | Scrape et un dashboard provisionné confirmés. | API observée; métriques IA et dashboards dédiés manquent. | **PARTIEL** |
| **P2 — Postman** | `postman/Vision-Industria.postman_collection.json`, environnement local | Collection/environnement présents et JSON analysés. Aucun parcours Postman complet n’est documenté comme exécuté. | Livrable importable; exécution réelle de la collection non prouvée. | **TERMINÉ MAIS NON TESTÉ** |
| **P2 — Power BI** | `docs/POWER_BI.md`, `docs/powerbi/`, migrations SQL | Le brief dit le PBIX existe; aucun `.pbix` n’est présent dans les fichiers du dépôt consultés dans l’audit précédent. Les vues SQL et le kit sont documentés. | Le fichier PBIX et le raccordement Desktop ne sont pas vérifiables ici; aucune modification n’a été faite. | **BLOQUÉ** |
| **P3 — Prefect, Kubernetes, Terraform, kind, Feast** | Dépendances/Compose/scripts du projet | Pas d’intégration active repérée. | Fonctionnalités avancées facultatives; les ajouter avant de résoudre DVC/MLflow/Evidently n’améliorerait pas les preuves essentielles. | **NON RÉALISÉ** |

## Cohérence des quatre documents demandés

| Document | État constaté | Cohérence |
|---|---|---|
| `README.md` | Mentionne 127 tests, la clé API, les profils d’observabilité/MLOps et les limites locales. Le WER antérieur est présenté comme généraliste. | Globalement aligné avec le rapport final. Il devrait préciser que MLflow n’a pas journalisé de métrique d’évaluation et que DVC ne versionne pas les datasets. |
| `docs/RAPPORT_PROJET.md` | Une section de clôture datée indique 127 tests et renvoie au rapport final. Des sections historiques plus haut affirment encore absence d’authentification/Pandera/MLOps/Grafana et citent 111/116 tests. | **Contradictoire à la lecture**, même si la dernière section dit qu’elle remplace les chiffres antérieurs. Les anciennes conclusions n’ont pas été harmonisées. |
| `docs/GUIDE_SOUTENANCE.md` | Résumé 127 tests et clé API corrects; question 17 répond encore « aucun dashboard Grafana opérationnel n’a été vérifié ». | **Contradiction** : un dashboard Grafana a été provisionné et vérifié. La question 24 (« run GitHub non vérifié ») reste exacte. |
| `docs/RAPPORT_FINAL_FINALISATION.md` | Bilan des tests, données, RAG, MLflow/DVC et limites. | Globalement utile, mais « deux dashboards visibles » compte en fait une entrée de dossier et un dashboard; une seule définition dashboard JSON est provisionnée. La formulation « DVC suit le résumé » décrit le stage local, pas une sauvegarde dans le remote. |

`docs/MLOPS.md` et `docs/AUDIT_DEPOT_2026-12-22.md` contiennent également l’état initial antérieur (outils/daemon absents). Ils doivent être lus comme des instantanés historiques, pas comme l’état courant.

## Conclusion et priorités de conformité

1. **À fermer en priorité :** run MLflow instrumenté avec métriques d’évaluation réelles, version/digest DVC de données adaptées, remote local réellement alimenté et métadonnées DVC présentes dans une révision Git, rollback exécuté avec deux versions contrôlées.
2. **À établir ensuite :** exécution du workflow sur GitHub et preuve du dernier run; fixture WAV de parole autorisée pour le scénario E2E voix; évaluation de commandes métier annotées.
3. **À compléter pour monitoring :** données de référence/courantes comparables avant Evidently; métriques inference et dashboards Grafana dédiés sans données fictives.
4. **À harmoniser :** remplacer les réponses historiques sur Grafana dans le guide, clarifier les anciennes sections du rapport et corriger les affirmations DVC/MLflow/RAG dans les documents de finalisation.
5. **À clarifier avant une installation neuve :** relier les identifiants PostgreSQL Compose aux variables du `.env.example` et vérifier le démarrage DB/backend depuis cet exemple.

**Verdict global : PARTIEL.** Le prototype et les contrôles locaux sont substantiels, mais les preuves manquantes pour les exigences prioritaires MLflow/DVC, les contradictions documentaires, l’E2E voix ignoré et l’absence de vérification distante empêchent de qualifier la finalisation académique de complète.
