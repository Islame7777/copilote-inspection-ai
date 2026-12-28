# Rapport technique final — Vistara Industria

**Date de cette vérification locale : 26 décembre 2026.** Ce rapport sépare les contrôles effectués pendant cette passe des résultats antérieurs conservés dans les rapports du 22 décembre. Aucun résultat d’un téléphone réel ni aucune disponibilité de service inaccessible n’est revendiqué.

## Synthèse

Vistara est un prototype d’inspection industrielle local. Le dépôt réunit une interface web statique, une API FastAPI, des pipelines YOLO11/ONNX et PatchCore, la persistance SQL, un assistant avec pièces jointes et recherche documentaire, ainsi que des configurations de BI, de supervision et de MLOps. Les pages Power BI, Performance/Observabilité, IA et MLOps et Copilote IA sont déjà accessibles dans la navigation.

La passe a confirmé que les sources Python compilent et que la configuration Compose se résout. Les tests pytest n’ont pas pu démarrer car pytest manque de l’interpréteur système et du `.venv`. Docker est installé mais son daemon a refusé l’accès; kubectl n’a pas de contexte actif. Les fonctions mobiles et le tapis d’inspection avec file d’analyse ne sont pas présents dans le code observé. L’apprentissage PatchCore par objet n’existe pas : le modèle local est dédié à `metal_nut`.

## 1. Présentation et problématique

Le prototype vise à aider un opérateur à documenter une inspection visuelle et vocale, à conserver les résultats et à retrouver des passages documentaires. Il combine détection supervisée, détection d’anomalies, persistance, revue humaine et supervision logicielle. Il ne constitue ni une certification industrielle, ni un dispositif autonome de décision de sécurité.

## 2. État de l’art et choix de conception

YOLO11/ONNX fournit une détection de boîtes pour la tâche configurée; PatchCore fournit un score d’anomalie fondé sur une mémoire de patches. Ces sorties répondent à des tâches et protocoles distincts. Le RAG est local et extractif : la recherche de passages ne prouve pas la justesse sémantique d’une réponse ni la conformité d’une procédure. Les scores bruts ne sont pas des probabilités calibrées.

Le projet privilégie Docker Compose pour un poste local. Aucun manifeste Kubernetes ni contexte de cluster n’a été constaté; ajouter un cluster ne serait pas justifié par les preuves présentes.

## 3. Architecture globale

![Architecture observée de Vistara Industria](assets/architecture-vistara.svg)

Le navigateur communique avec FastAPI par HTTP et WebSocket. FastAPI appelle les détecteurs, les modules vocaux et RAG, puis utilise SQLAlchemy pour la persistance. PostgreSQL et Redis sont déclarés dans Compose. Prometheus/Grafana sont sous profil `observability`; MLflow/DVC et outils d’évaluation sont locaux ou dans le profil `mlops`.

Flux d’une inspection déjà implémentée :

```mermaid
sequenceDiagram
  participant O as Opérateur
  participant UI as Interface web
  participant API as FastAPI
  participant M as YOLO11 ou PatchCore
  participant DB as Base SQL
  O->>UI: image, équipement et observation facultative
  UI->>API: POST /inspections
  API->>M: inférence selon le type de pièce
  M-->>API: détections ou score d’anomalie
  API->>DB: inspection et provenance
  API-->>UI: résultat, limites et dossier
  O->>API: revue, validation ou rejet
```

## 4. Technologies et environnement

« Présent » signifie repéré dans les dépendances, le code ou la configuration. « Testé » désigne une preuve d’exécution, pas seulement un fichier. Les preuves historiques sont datées du 22 décembre 2026; elles ne remplacent pas un état live.

| Technologie | Présence / configuration | Intégration et accès UI | Fonctionnement / tests et limite |
|---|---|---|---|
| Python | Installé, code et requirements | Backend, scripts et modèles | `compileall` réussi le 26/12; tests pytest bloqués faute de pytest dans les deux interpréteurs essayés |
| Poetry | Absent du dépôt et du flux observé | Aucun | Non utilisé; `requirements.txt` est la source de dépendances |
| FastAPI | Dépendance et application configurées | API et pages servies; routes d’inspection, assistant, analytics et status | Tests antérieurs consignés; aucun endpoint live joignable pendant cette passe |
| PostgreSQL | Service Compose et migrations configurés | Persistance backend; analytics et vues BI | Service non vérifié maintenant, daemon Docker inaccessible |
| Redis | Service Compose et URL configurés | Dépendance backend déclarée | Service non vérifié maintenant |
| Docker | CLI installé; Compose présent | Environnement d’exécution | `docker compose config --quiet` réussi; accès au daemon refusé |
| Docker Compose | Fichier et profils configurés | Démarrage app, observabilité et MLOps | Validation statique réussie; conteneurs non testés dans cette passe |
| Kubernetes | `kubectl` installé, aucun manifeste repéré | Aucun accès depuis l’application | Aucun contexte actif; cluster non disponible |
| YOLO11 | Ultralytics dépendance, ONNX via pointeur DVC | Inspection surface acier et UI caméra | Évaluations antérieures documentées; poids live non retestés ici |
| ONNX Runtime | Dépendance backend | Exécution du modèle YOLO exporté | Évaluation antérieure locale documentée; runtime actuel inaccessible |
| PatchCore | Implémentation personnalisée et poids DVC `metal_nut` | Sélection `metal_nut` dans l’inspection | Exemple et benchmark antérieurs consignés; aucun entraînement d’objet utilisateur |
| Anomalib | Non repéré comme dépendance ou intégration | Aucun | Absent; le PatchCore du dépôt est personnalisé |
| Faster-Whisper | Dépendance et module intégrés | Audio assistant/inspection | Mesure antérieure Common Voice : WER 18,01 % sans lexique, 18,30 % avec, 30 clips généraux; bundle et service non revalidés |
| Ollama | Intégration optionnelle et URL Compose | Mentionné dans l’état système/assistant | Service non vérifié; aucun résultat live revendiqué |
| RAG | Recherche, embeddings, extraction et sources configurés | Assistant et page documents | Benchmark antérieur 20 questions; recall@3 1,00, MRR 0,975; ce n’est pas une mesure de fidélité des réponses |
| Sentence Transformers | Dépendance, chemin de modèle configuré | Embeddings locaux du RAG | Disponibilité réelle non revalidée; pas de téléchargement déclenché |
| WebSocket | `/ws/live` et caméra navigateur implémentés | Page Surveillance en direct | Connexion locale contrainte par origine; transport mobile/QR absent; E2E historiques limités |
| Power BI | Vues/migrations et kit DAX/JSON présents | Page Power BI avec statut explicite et accès Desktop documenté | Aucun PBIX; relations et rapport non vérifiés dans Desktop |
| DAX | `docs/powerbi/mesures.dax` | Kit destiné au modèle Power BI | Mesures statiques, non exécutées dans un PBIX |
| Prometheus | Service/profile, scrape et alertes configurés | Page Performance, lien vers targets | Compose non démarré pendant cette passe; état live indisponible |
| Grafana | Provisioning et deux JSON de dashboards | Page Performance avec accès direct | Dashboard `vistara-ai.json` comporte 12 panneaux selon audit antérieur; non consulté live maintenant |
| MLflow | Tracking SQLite et outil Registry documentés | Page IA/MLOps et endpoint registre | État/versions documentés par audit antérieur; base non sondée cette passe |
| DVC | Configuration, lockfile, pointeurs et stages | Outils MLOps; pas de panneau service live | `dvc status` et reproduction antérieurs documentés; CLI absent du PATH constaté |
| Evidently AI | Script, rapports et stage DVC | État via MLOps/docs | Analyse rétrospective antérieure sur petites cohortes sans labels fiables |
| Pandera | Contrats et tests de qualité présents | API/script de validation | Audit antérieur de 74 lignes, zéro conflit; suite non rejouée cette passe |
| MAPIE | Non repéré | Aucun | Absent; pas de protocole de calibration identifié |
| Prefect | Non repéré | Aucun | Absent; stages existants gérés par DVC |

## 5. Datasets et préparation des données

Les pointeurs DVC incluent le dataset YOLO, des poids ONNX/PatchCore, un corpus vocal et des rapports. MVTec n’est pas copié dans Git par cette passe. Le corpus RAG et ses sources sont documentés dans `docs/rag-demo/`. Les chiffres d’évaluation doivent rester attachés à leur jeu, split, seuil et protocole; aucun score terrain n’est déduit.

## 6. YOLO11 et PatchCore

YOLO11 est appelé via le pipeline d’inspection surface acier. Le rapport antérieur indique, sur 360 images et 839 boîtes du split de validation, mAP50 0,7395 et mAP50–95 0,3993. Ce split et le protocole custom ne prouvent pas les performances en production.

PatchCore est configuré avec un backbone ResNet18 et un coreset `metal_nut`. Le rapport antérieur indique AUROC image 0,9457 et accuracy 0,9130 sur 115 images MVTec `metal_nut`; aucune généralisation aux autres objets ou matériaux n’est démontrée. L’apprentissage multi-objet demandé n’est pas réalisé. Il faut définir séparation référence/calibration/validation, contrôle qualité des 20 photos, seuil par objet, stockage isolé et revue des échantillons avant d’exposer cette fonction.

## 7. Backend, frontend et base de données

Le backend est dans `backend/app/`; les migrations sont versionnées sous `backend/migrations/versions/`. Le frontend applicatif est servi depuis `backend/app/static/`. La navigation contient assistant, supervision, analytics, IA/MLOps, observabilité, documents, rapports et Power BI. Les routes de données s’appuient sur la clé API ou le mécanisme de session locale configuré; cela ne donne pas d’identité individuelle ni de rôles.

## 8. Inspection mobile et tapis roulant

La page `Surveillance en direct` utilise `getUserMedia` sur le navigateur qui l’ouvre et `/ws/live`; sa fréquence réglable est plafonnée côté WebSocket à 5 FPS. Cela documente une caméra navigateur locale et ne constitue pas un parcours mobile QR. Aucun endpoint de création/révocation de jeton mobile, page téléphone ou QR temporaire n’a été trouvé. Sur un réseau local, l’accès caméra mobile exige une origine sécurisée HTTPS; aucun certificat ni terminaison HTTPS mobile n’est configuré ici.

Le tapis roulant animé, une file d’images et les statuts de pièce en attente/résultat ne sont pas présents. L’inférence live existante porte sur des frames caméra, tandis que la capture officielle crée une inspection persistée. Ce rapport ne présente donc pas ces missions comme terminées.

## 9. Assistant multimodal et RAG

L’interface offre l’envoi d’image, audio et questions rattachées à une inspection; des routes assistant, transcription, documents et recherche existent. Le flux vidéo découpé en plusieurs images n’a pas été confirmé comme fonction dédiée. Les explications dépendent des résultats effectivement stockés et des sources récupérées; l’application doit garder les limites et l’incertitude visibles. Le corpus de démonstration ne remplace pas les procédures autorisées de l’usine.

## 10. Power BI et DAX

Les migrations `20261215_0001` à `0005`, les fichiers `docs/powerbi/mesures.dax`, thèmes et spécifications Deneb constituent un kit d’intégration. La page `bi` dit explicitement que le PBIX n’est pas détecté et que le rapport doit être assemblé dans Power BI Desktop. Aucun PBIX n’a été repéré dans le dépôt. Les relations, mesures et rendu ne sont pas validés dans Power BI.

## 11. Monitoring et observabilité

Prometheus est configuré pour scraper `/metrics`; les métriques API et IA, alertes et dashboards sont définis. Grafana provisionne `vistara-overview` et `vistara-ai`; ce dernier contient 12 panneaux d’après l’audit antérieur. La page Observabilité interroge les endpoints de santé et propose l’ouverture directe des interfaces. Dans la session courante, Docker ne répond pas : aucun état live n’est disponible.

## 12. MLOps et déploiement

MLflow, DVC, Evidently et Pandera ont du code ou des artefacts documentés. L’historique du 22/12 décrit deux versions MLflow du même ONNX, les stages DVC YOLO/Evidently reproduits, et une analyse Evidently de 4/18 lignes non vérifiées. Ces éléments ne prouvent pas un déploiement continu. MAPIE, Prefect et Kubernetes sont absents. Le déploiement documenté repose sur Docker Compose.

## 13. Tests et expérimentations

Contrôles exécutés le 26/12 :

| Contrôle | Résultat |
|---|---|
| `python -m compileall -q backend/app scripts patchcore` | Réussi |
| `docker compose config --quiet` | Réussi |
| `python -m pytest -q backend/tests scripts/tests` | Non démarré : pytest absent de Python système |
| `.venv\Scripts\python.exe -m pytest ...` | Non démarré : pytest absent du `.venv` |
| `docker compose ps` / `docker info` | Bloqué : permission refusée sur le daemon Windows |
| `kubectl config current-context` | Bloqué : aucun contexte configuré |
| `npm.cmd run test:e2e -- --list` | Réussi : 4 scénarios détectés; listing uniquement, aucun scénario exécuté |
| Inspection de PBIX | Aucun fichier trouvé dans le dépôt |

Résultats antérieurs au 22/12, rapportés sans les réattribuer à cette passe : backend 130 tests, scripts MLOps 2 tests, Playwright 2 passés et 1 ignoré; YOLO, PatchCore, RAG, WER et DVC ont les mesures détaillées plus haut. Le téléphone réel n’a jamais été testé selon les preuves accessibles.

## 14. Résultats et performances

Les seules métriques chiffrées de modèles sont les résultats locaux historiques décrits aux chapitres 5, 6 et 9, avec leurs limites. Cette session n’a produit aucune nouvelle mesure d’inférence, aucun résultat d’alerte, et aucun test sur site. Les FPS caméra ne doivent pas être confondus avec le débit soutenable de détection.

## 15. Limites et perspectives

Priorités techniques restantes : établir un transport mobile HTTPS limité par jeton temporaire; gérer révocation, expiration et origines; ajouter une file d’inspection séquentielle avec persistance de chaque résultat réel; séparer les jeux PatchCore par objet et calibrer sur un protocole validé; créer le PBIX dans Power BI Desktop; fournir un environnement de tests avec dépendances; valider sur téléphone et services démarrés. Chacune doit être testée avant d’être annoncée comme opérationnelle.

## 16. Conclusion et commandes

Le dépôt contient une base de prototype cohérente et plusieurs modules intégrés, mais la demande de finalisation globale n’est pas entièrement satisfaite : inspection QR/mobile, apprentissage PatchCore multi-objet et tapis roulant d’inférence manquent, et plusieurs services ne sont pas testables dans l’environnement présent.

Commandes documentées pour une installation configurée :

```powershell
Copy-Item .env.example .env
# Renseigner localement des secrets uniques avant de démarrer.
docker compose config --quiet
docker compose up --build
docker compose --profile observability up -d
docker compose exec backend python -m pytest -q
```

Ne pas exécuter `down -v` : les volumes PostgreSQL, Prometheus et Grafana sont persistants.

## Annexes et preuves visuelles existantes

Les captures Playwright déjà présentes dans `docs/screenshots/` sont intégrées ci-dessous. Leur README indique qu’elles sont créées par les scénarios réels de l’application; elles ne prouvent pas que les services sont actifs le 26/12.

| Vue existante | Capture |
|---|---|
| Tableau de bord | ![Capture existante du tableau de bord](screenshots/dashboard-final.png) |
| Inspection et caméra | ![Capture existante de l’inspection](screenshots/inspection-final.png) |
| Assistant | ![Capture existante de l’assistant](screenshots/assistant-final.png) |
| Analytics | ![Capture existante d’analytics](screenshots/analytics-final.png) |

Les cartes PatchCore existantes sont `docs/patchcore_good_000_anomaly_map.png` et `docs/patchcore_bent_000_anomaly_map.png`. Aucune nouvelle capture d’exécution live n’a été créée. Les illustrations sont conservées à leur emplacement source; `docs/assets/architecture-vistara.svg` est le seul nouveau schéma de cette passe.

Sources complémentaires : [audit global existant](RAPPORT_FINAL_AUDIT_VISTARA_INDUSTRIA.md), [conformité et mesures historiques](RAPPORT_FINAL_CONFORMITE.md), [guide Power BI](POWER_BI.md), [observabilité](OBSERVABILITE.md), [MLOps](MLOPS.md).
