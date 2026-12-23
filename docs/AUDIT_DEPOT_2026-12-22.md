# Audit du dépôt — 22 décembre 2026

Cet état décrit les fichiers et commandes observés localement le 22 décembre 2026. Les résultats consignés dans les journaux antérieurs restent historiques tant qu’ils n’ont pas été reproduits dans cet environnement.

## État Git et périmètre

- Branche : `main`, alignée localement avec `origin/main` au commit `9b09994` (`feat: polish dashboard and add NEU-DET demo`).
- Arbre de travail propre au début de l’audit; aucun commit, push ou tag réalisé.
- 118 chemins suivis par Git. Les poids et jeux de données locaux sont ignorés par Git; les fichiers présents sous `data/` totalisent environ 1,45 Go. Ils n’ont pas été modifiés.
- Un fichier `.env` existe localement et est ignoré. Son contenu n’a pas été affiché ni copié.
- Aucun fichier PBIX n’est suivi dans le dépôt.

## Tableau de vérification

| Fonctionnalité | État réel observé | Preuve vérifiée | Action nécessaire | Priorité |
|---|---|---|---|---|
| API FastAPI | Implémentée; exécution actuelle non vérifiée | Routes dans `backend/app/main.py`, dont health, inspections, rapports, documents, analytics et WebSocket | Démarrer les services et exécuter les tests d’intégration | P0 |
| YOLO11 / ONNX | Implémenté; poids locaux présents, inférence actuelle non vérifiée | `backend/app/vision.py`, chemins locaux `data/best.onnx` et `data/best.pt` | Exécuter une inférence réelle et valider classes/boîtes sur les annotations disponibles | P0 |
| PatchCore / MVTec | Implémenté pour `metal_nut`; artefacts présents sous `patchcore/models` selon Compose, inférence actuelle non vérifiée | `backend/app/patchcore.py`, configuration Compose | Vérifier les artefacts et une inférence MVTec; ne pas le comparer directement à NEU-DET | P0 |
| Audio / Faster-Whisper | Intégration implémentée; disponibilité actuelle inconnue | `backend/app/voice.py`; modèle configuré sur volume local | Vérifier présence du bundle, audio valide et WER seulement avec références disponibles | P0 |
| Fusion multimodale | Implémentée par règles lexicales, avec signalement de conflits | `backend/app/fusion.py` et `backend/tests/test_fusion.py` | Exécuter les tests et compléter les cas métier annotés | P0 |
| Brouillon et revue humaine | Implémentés en base et par routes | Modèles `Report`, `ReportReview`, routes `validate`, `reject`, `review` | Vérifier persistance sur PostgreSQL et transitions de statut | P0 |
| PostgreSQL / Alembic | Compose et cinq migrations présentes; service non démarré ici | `docker-compose.yml`, `backend/migrations/versions` | Démarrer PostgreSQL et vérifier `alembic current` | P0 |
| Redis | Conteneur déclaré, usage applicatif limité/non confirmé | Service `redis` dans Compose; `system/status` tente un ping | Déterminer le besoin réel et vérifier le service | P0 |
| Sécurité API | Partielle : taille/extensions contrôlées; aucune authentification API constatée | `_save` impose des plafonds; aucune dépendance API key trouvée; `/login` est explicitement décoratif | Définir et intégrer une authentification cohérente avec l’interface avant exposition réseau | P0 |
| Tests pytest | Présents, résultat actuel bloqué | 10 fichiers de tests; `python -m pytest -q` échoue car `pytest` n’est pas installé dans Python local | Installer l’environnement approuvé ou lancer dans le conteneur | P0 |
| Docker Compose | Syntaxe/configuration valide; runtime indisponible | `docker compose config --quiet` retourne 0; daemon Docker absent/injoignable | Démarrer Docker Desktop puis vérifier services et healthchecks | P0 |
| CI GitHub Actions | Workflow présent; exécution distante inconnue | `.github/workflows/tests.yml` | Vérifier le run GitHub; le dépôt local ne prouve pas le résultat distant | P1 |
| Pandas / qualité des données | Aucun pipeline Pandas/Pandera actif identifié | Dépendances runtime sans pandas ni pandera; module de contrat absent | Construire des contrôles non destructifs et les tester sur copies/manifestes | P1 |
| MLflow tracking/registry | Absent | Mention uniquement dans `backend/mlops-requirements.txt` et documentation | Choisir backend/stockage puis implémenter et tester l’enregistrement/promotion | P1 |
| DVC | Absent; aucune configuration ou remote | Pas de `.dvc` suivi; données et poids ignorés | Choisir un remote local puis versionner sélectivement après inventaire des poids | P1 |
| Prometheus / Grafana | Partiel | `/metrics` dans l’API et configuration Prometheus; aucun service Compose ni dashboard provisionné | Déployer/configurer et vérifier collecte/dashboard | P2 |
| RAG | Recherche vectorielle locale implémentée; disponibilité dépend du modèle d’embeddings local | `backend/app/rag.py`, corpus de démonstration sous `docs/rag-demo/` | Vérifier import/recherche réels et élargir l’évaluation documentée | P2 |
| Reranking / Qdrant / agent LangGraph-MCP | Absents | Pas de code/intégration correspondante repéré dans l’inventaire | Ne les ajouter que si le corpus et le besoin le justifient | P2 |
| Postman | Absent | Aucun fichier collection/environnement dans l’inventaire | Créer collection et environnement sans secrets si nécessaire à la soutenance | P2 |
| Prefect / Kubernetes / Terraform / Feast | Non réalisés | Aucun déploiement/intégration repéré | Facultatifs selon le brief; préserver la priorité des fonctions centrales | P3 |
| Power BI | Kit de vues, DAX et thème présent; PBIX non présent/non vérifié | `docs/POWER_BI.md`, `docs/powerbi/` | Connexion et assemblage restent manuels dans Power BI Desktop | P2 |
| Documentation de projet | Rapport, guide et README présents; certains résultats reflètent des exécutions antérieures | `README.md`, `docs/RAPPORT_PROJET.md`, `docs/GUIDE_SOUTENANCE.md`, `docs/JOURNAL_FINAL.md` | Remplacer les chiffres historiques par le bilan de validation daté lorsqu’il sera obtenu | P1 |

## Commandes exécutées et résultats

| Commande | Résultat |
|---|---|
| `git status --short --branch` | `main...origin/main`, aucun changement local initial |
| `git remote -v` | Remote `origin` configuré sur le dépôt GitHub du projet |
| `docker compose config --quiet` | Réussi (code retour 0) |
| `python -m pytest -q` depuis `backend/` | Impossible : `No module named pytest` dans le Python local |
| `docker compose ps` / `docker info` | Impossible : daemon Docker injoignable (`docker_engine` absent) |

Les chiffres de tests 111, 114 et 116 figurant dans les journaux/README sont donc des résultats antérieurs consignés, pas le résultat d’une exécution pendant cet audit. Aucun service applicatif n’a pu être démarré dans cette session.

## Limites et suite vérifiable

1. Installer/activer Docker Desktop ou un environnement Python du projet pour lancer pytest et les services réels.
2. Refaire les contrôles d’intégration sur PostgreSQL; isoler les inspections de démonstration des données opérationnelles.
3. Traiter l’authentification comme un prérequis avant exposition de routes de mutation sur un réseau partagé.
4. Compléter les exigences de cours Pandera, MLflow et DVC avec des stockages choisis, sans déplacer les données d’origine.
5. Conserver les limites de preuve pour WER, métriques de détection, webcam physique, RAG et Power BI tant que les protocoles/outils correspondants ne sont pas exécutés.
