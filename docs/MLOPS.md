# MLOps et reproductibilite

## État final vérifié — 22 décembre 2026

Les paragraphes historiques ci-dessous décrivent un audit antérieur. Depuis, le profil Compose `mlops` a été construit et testé localement. DVC utilise `.dvc/config` avec le remote local `.dvc/storage/`; les données YOLO, Common Voice, modèles ONNX/PatchCore et rapports d’évaluation ont des pointeurs DVC. `dvc status -c` confirme leur synchronisation. Les stages YOLO et Evidently sont définis dans `dvc.yaml` et ont réussi via `dvc repro`; le rapport PatchCore est suivi mais son stage reste à ajouter.

MLflow local est stocké dans `.mlflow/mlflow.db`. L’expérience de registre conserve les manifestes et métriques YOLO; v2 a été promue après vérification des métriques requises, puis l’alias `champion` a été restauré à v1. Ce changement de version réutilise les poids existants et ne représente pas un entraînement.

Evidently 0.7.23 a produit un rapport exploratoire sur 4 inspections historiques de référence et 18 courantes, sans labels de vérité terrain. Prometheus cible le backend et collecte les compteurs HTTP. Le code expose aussi les compteurs de modèle, de pipeline et de voix; aucune série IA n’était observée en service. Grafana dispose de deux dashboards provisionnés. La synthèse et les commandes détaillées figurent dans [`RAPPORT_FINAL_CONFORMITE.md`](RAPPORT_FINAL_CONFORMITE.md).

## Mesures disponibles

`GET /metrics` publie des compteurs et temps cumules HTTP au format Prometheus. Les labels utilisent le chemin de route FastAPI, et non les identifiants de dossier, pour garder une cardinalite bornee. Ces mesures sont en memoire du processus: elles repartent a zero au redemarrage. Les temps de pipeline d'inspection eux-memes sont aussi persistés dans `inspections.detections.telemetry` et exposes par Analytics/CSV.

Les fichiers de collecte Prometheus et la source Grafana sont dans `ops/`. Prometheus/Grafana ne sont pas demarres par Compose et aucun nouveau conteneur n'a ete telecharge. Le endpoint est donc utilisable directement, et les fichiers constituent le parametrage de collecte a monter lorsqu'un operateur choisit d'ajouter ces services.

## Outils facultatifs

`backend/mlops-requirements.txt` liste Prefect, Pandera, Evidently, DVC et MLflow hors des dependances runtime. Ils ne sont pas installes dans le conteneur actuel. Cela evite d'alourdir le service d'inference et de telecharger des composants sans accord sur leur exploitation. Aucun entrainement ou suivi d'experience n'est pretendu dans cet etat.

Avant de rendre ces outils actifs, choisir le stockage MLflow, le backend Prefect, les politiques de retention, la reference statistique Evidently, et les chemins DVC. Ne pas lancer `dvc add` sur `data/` ou `patchcore/models/`: ces emplacements contiennent des jeux de donnees et poids existants.

## État vérifié du lot de finalisation

| Outil | Statut | Preuve et limite |
|---|---|---|
| MLflow | Absent | Aucun tracking server, run ou registre actif. Les valeurs de référence YOLO11 mAP50 0,761 (PyTorch), 0,732 (ONNX) et PatchCore metal_nut AUROC image 94,57 % viennent du brief; elles n'ont pas été vérifiées ni importées avec provenance. |
| DVC | Absent | Aucun `.dvc` ni remote configuré. Les jeux de données et poids n'ont pas été déplacés afin de préserver les fichiers existants. |
| Pandera | Absent | Aucune validation Pandera ni quarantaine active pour annotations, CSV vocaux ou analytics. |
| Evidently | Absent | Aucun rapport de dérive et aucune expérience contrôlée de luminosité. |
| Prometheus | Partiel | Scrape HTTP et datasource Grafana configurés. `/metrics` compte les requêtes par route et le temps cumulé en mémoire; endpoint non protégé, métriques d'inférence/FPS absentes, collecte non démarrée. |
| Grafana | Absent | Aucun service Compose ni tableau de bord provisionné. |
| Prefect | Non retenu | Le flux actuel est linéaire et synchronisé par l'appel API; aucun besoin de planification, reprise ou orchestration multi-tâches n'a été observé. |

Aucune capture d'interface de ces outils n'est présentée : les services non actifs n'ont pas d'interface locale à capturer. Les étapes mesurées et les limites vocales sont dans [`JOURNAL_FINAL.md`](JOURNAL_FINAL.md).

## Flux d'analytique et Power BI

La base calcule les totaux, proportions descriptives, signaux et temps mesures sur les inspections non archivees. Les vues `bi_dim_equipment`, `bi_dim_date`, `bi_fact_inspections`, `bi_fact_detections`, `bi_fact_validations`, `bi_fact_model_signals` et `bi_fact_processing_events` exposent les faits, la provenance et les validations. Le connecteur Power BI Desktop se configure selon [POWER_BI.md](POWER_BI.md). Power BI Desktop n'est pas lance depuis le conteneur; la connexion interactive doit etre faite sur le poste operateur.

Les taux ne sont calcules que lorsque le denominateur existe. Les scores YOLO/PatchCore ne sont ni probabilites calibrees ni gravite. Les valeurs historiques `non_verifiee`, `demo` et `test` doivent etre filtrees selon le cas d'usage.
