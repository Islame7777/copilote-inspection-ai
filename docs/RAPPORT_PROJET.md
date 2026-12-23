# Vistara Industria — rapport de projet

## Résumé

Vistara Industria est un prototype local d’aide à l’inspection de surfaces. Une interface navigateur transmet image et éventuellement audio à une API FastAPI. YOLO11/ONNX traite les surfaces acier; PatchCore traite l’exemple de pièce `metal_nut`. Faster-Whisper peut transcrire une observation. Les sorties sont conservées avec une décision explicable et une étape de revue humaine. Le prototype ne remplace ni un contrôle réglementaire ni le jugement d’un technicien.

## Problématique et objectifs

Une inspection visuelle manuelle est répétitive et ses observations peuvent être difficiles à relier à un historique. Le projet assemble vision, voix, persistance, recherche documentaire et analytics dans une application locale. Les objectifs réalisés se limitent aux fonctions présentes et aux preuves consignées dans `JOURNAL_COPILOTE.md` et `JOURNAL_FINAL.md`.

## Architecture

```mermaid
flowchart LR
  U[Technicien] -->|Navigateur: image / audio| UI[Interface HTML CSS JS]
  UI --> API[FastAPI]
  API --> Y[YOLO11 ONNX]
  API --> P[PatchCore]
  API --> W[Faster Whisper local]
  Y --> F[Fusion et règles explicables]
  W --> F
  F --> D[Décision à vérifier]
  API --> DB[(PostgreSQL + migrations Alembic)]
  API --> R[Recherche RAG locale]
  R --> DB
  D --> H[Revue humaine]
```

Le flux live capture des images dans le navigateur et les transmet au WebSocket `/ws/live`. Le serveur limite l’inférence globale; l’image de capture et le flux vidéo de prévisualisation sont affichés séparément. Le stockage SQL est évolué par migrations Alembic additives.

## Données et persistance

Le dépôt inclut des images annotées YOLO et des exemples MVTec `metal_nut` selon l’inventaire local; leur licence et leur provenance doivent être vérifiées avant redistribution. Les lignes d’inspection portent une provenance (`reelle`, `demo`, `test`, `non_verifiee`), mais cette valeur est une déclaration et non une preuve authentifiée. Les vues `bi_*` exposent inspections, détections, validations, signaux et événements. Les corrections humaines sont enregistrées comme événements en attente de revue; elles ne modifient pas automatiquement les poids.

La validation applicative/Pydantic reste en place; Pandera a également été exécuté en lecture seule sur l’export d’inspections (74 lignes valides, 0 conflit). Une évaluation vocale Common Voice réelle sur 30 clips a mesuré WER 18,01 % sans lexique et 18,30 % avec lexique; ce corpus généraliste ne valide pas des consignes industrielles et aucun jeu synthétique n’a été créé.

## Vision, voix et multimodalité

YOLO retourne les classes apprises (crazing, inclusion, patches, pitted_surface, rolled-in_scale, scratches) avec boîtes et score brut. PatchCore retourne un score d’anomalie et une carte quand ses artefacts locaux sont disponibles. Un exemple réel consigné précédemment a produit trois boîtes YOLO et un score PatchCore brut 4.1387 sous le seuil configuré. Cet exemple ne mesure ni précision ni rappel. Une mesure historique YOLO sur six images est consignée dans `JOURNAL_COPILOTE.md` (moyenne 110,27 ms, P95 243,76 ms); échantillon trop petit pour caractériser le temps réel.

Faster-Whisper local est appelé par le parcours API `/inspections` et `/transcriptions`; le bundle local évite un téléchargement implicite. Le parseur lexical distingue les commandes prises en charge et refusées. Les synonymes restent approximatifs : `craquelure` vers `crazing`, `rayure` vers `scratches`, `calamine` vers `rolled-in_scale`; fissure/crack et corrosion ne sont pas des classes YOLO courantes. La chaîne navigateur microphone → transcription réelle → question contextualisée n’est pas validée de bout en bout : le scénario Playwright voix est ignoré faute de WAV valide.

La fusion conserve les sources, signale les incertitudes et ne transforme pas les scores bruts en probabilité calibrée ou gravité. Aucune calibration indépendante n’est disponible. Le RAG peut rechercher les documents explicitement importés et refuse une réponse documentaire sans source exploitable. Un corpus de démonstration contient deux synthèses françaises des textes OSHA 29 CFR 1910.212 et 1910.147, avec URL et licence public domain consignées. Sur quatre requêtes préparées, la source attendue est classée première dans 4/4 cas, avec des similarités de 0,5174 à 0,7632. Ce benchmark est trop petit pour représenter la pertinence générale. La proposition est extractive et générique; la référence locale et le lien OSHA ont été ouverts dans le navigateur. Aucune génération Ollama ni fidélité sémantique générative n’a été évaluée. Les documents sont du droit américain de démonstration, pas des procédures locales.

## Base de données, analytics et opérations

PostgreSQL et Alembic sont configurés dans Compose. Une clé API protège les routes de données; le mode local peut l’échanger contre une session HttpOnly signée, sans comptes ni rôles. `/metrics` reste protégé et Prometheus le scrape avec un secret monté localement. Les dashboards Grafana sont provisionnés et les valeurs ne sont collectées qu’après trafic correspondant. L’interface lit les métadonnées MLflow et les rapports Evidently en lecture seule lorsque les artefacts montés sont présents. DVC décrit les stages et leurs dépendances; la reproduction demande la CLI et les données/poids accessibles. Prefect n’est pas configuré.

## Sécurité et déploiement

L’application vise un lancement local via Docker Compose. `.env`, `data/` et les modèles PatchCore locaux sont exclus par `.gitignore`; l’audit exhaustif de secrets et de fichiers supérieurs à 50 Mo est une étape bloquante avant tout push. Les champs technicien et provenance restent déclaratifs. Le traitement des médias doit être utilisé avec des données autorisées. Aucun service payant n’est requis par le parcours documenté.

## Tests et résultats connus

Le résultat de référence final du 22 décembre 2026 est **130 tests pytest réussis**; les chiffres 111/116/127 ci-dessous proviennent d’exécutions antérieures et sont historiques. Playwright reste à deux scénarios réussis et un scénario voix ignoré. Le workflow distant GitHub n’a pas été vérifié.

| Mesure | Résultat documenté | Interprétation |
|---|---:|---|
| Suite pytest | 111/111 | Tests automatisés du dépôt dans le conteneur existant |
| Caméra virtuelle Playwright | 121 s; 153 frames; moyenne 170,98 ms; P95 313,99 ms | Capture ~20 FPS, inférence 1,25 FPS, 71 frames abandonnées; retard maximal de boucle UI 26,60 ms; caméra synthétique Chromium uniquement |
| YOLO sur un exemple MVTec | 3 boîtes | Exemple seulement, pas une mesure de précision |
| PatchCore sur un exemple MVTec | score brut 4,1387 sous seuil | Exemple seulement |
| YOLO sur six images (historique) | moyenne 110,27 ms; P95 243,76 ms | Petit échantillon consigné précédemment |
| mAP et WER | YOLO mAP50 0,7395 / mAP50–95 0,3993; Common Voice WER 18,01 % sans lexique / 18,30 % avec lexique | Protocoles et limites dans `reports/evaluations/`; jeu vocal généraliste |
| FPS webcam physique, ONNX int8 | Non mesurés | Aucun test physique ni quantification n’est revendiqué |

## État des technologies

| Technologie | Rôle | État | Déjà utilisée dans les projets antérieurs déclarés ? |
|---|---|---|---|
| FastAPI | API | Utilisée | Oui |
| PostgreSQL / SQLAlchemy | Persistance | Opérationnelle dans Compose et vérifiée | Non |
| Alembic | Migrations | Head `20261215_0005` vérifié sur la base active | Non |
| YOLO11 / ONNX Runtime | Détection | mAP50 0,7395 et mAP50–95 0,3993 sur split validation local de 360 images; protocole custom documenté | Non |
| PatchCore | Détection d’anomalies | AUROC image 0,9457 sur MVTec metal_nut test (115 images); métriques pixel-level absentes | Non |
| faster-whisper | Transcription | Appelé dans les routes API; WER Common Voice sur 30 clips 18,01 % sans lexique, 18,30 % avec lexique | Non |
| Ollama | Génération locale optionnelle | Chemin présent, disponibilité externe locale | Oui |
| RAG | Recherche de passages | Benchmark local 20 questions: recall@3 1,00; source attendue top-1 0,95; proxy lexical 0,65; fidélité sémantique non mesurée | Oui |
| Prometheus / Grafana | Supervision | Cible Prometheus up, compteurs HTTP collectés et deux dashboards; séries IA non observées | Non |
| MLflow / DVC / Pandera / Evidently | MLOps / qualité / dérive | Tracking et Registry MLflow, datasets/modèles DVC, Pandera sur export, rapport Evidently rétrospectif | Non |
| Prefect | Orchestration | Absent, non requis démontré | Non |
| Power BI / Deneb | Analytics | Kit préparatoire; assemblage utilisateur | Non |
| GitHub Actions | CI | Workflow préparé, exécution distante inconnue | Non |
| React, Django, Streamlit, LangGraph, Qdrant, Neo4j, Kafka, Airflow, MinIO | Technologies déclarées connues | Non utilisées dans ce prototype | Oui |

## Limites et suite

Les principales limites sont la validation terrain, l’absence d’authentification, les données documentaires et vocales manquantes, l’absence de mesures robustes des modèles, le traitement vocal limité aux intentions existantes et les outils MLOps non activés. Les actions concrètes restantes sont listées dans `JOURNAL_FINAL.md`; la webcam physique doit être testée pendant dix minutes par l’utilisatrice, le PBIX assemblé dans Desktop et le workflow vérifié sur GitHub.

## Mesures du lot vocal

Une évaluation locale a transcrit 30 extraits Common Voice Spontaneous Speech FR. Le WER global mesuré était de 18,01 % sans lexique (121 erreurs sur 672 mots) et de 18,30 % avec le lexique industriel (123/672); dans ce petit échantillon, le lexique n'améliore pas la transcription. Les règles ont rejeté 30/30 phrases générales comme `inconnue`; Ollama `qwen2.5:3b` en a rejeté 27/30 (90 %) et a produit trois faux positifs. Il s'agit d'une évaluation négative seulement, sans commandes positives d'inspection. Les audios et transcriptions du corpus restent hors Git.

Les synonymes français ajoutés sont testés par les tests unitaires. Le scénario Playwright du micro virtuel est préparé mais non exécuté faute d'un WAV valide prononçant la question cible; aucune transcription ou réponse multimodale de ce parcours n'est revendiquée comme validée. Voir [`JOURNAL_FINAL.md`](JOURNAL_FINAL.md) pour les états outil par outil et les tests.

Note historique de l’intégration lot B : 116 tests et une mesure caméra variable. Le résultat final ultérieur est de 130 tests; le scénario vocal Playwright reste ignoré sans WAV cible valide.

## Glossaire

- **Boîte englobante** : rectangle localisant une détection dans l’image.
- **Score brut** : sortie numérique du modèle, sans calibration probabiliste garantie.
- **PatchCore** : méthode de détection d’anomalies par comparaison de représentations locales.
- **RAG** : récupération de passages documentaires avant formulation d’une réponse.
- **Provenance** : étiquette déclarée de l’origine d’une inspection.
- **P95** : valeur sous laquelle se situent 95 % des latences mesurées dans l’échantillon concerné.

## Mise à jour lot B — interface et données de démonstration

L’interface ouvre une landing Sunset Scroll sur `/`, puis le copilote sur `/app`. Elle comprend aussi la supervision, l’analytics ECharts, le filtrage croisé, le drill-down, la heatmap, les rapports, les documents, les modèles et l’observabilité. GSAP anime les transitions et `prefers-reduced-motion` est respecté. Le navigateur ne reçoit pas la clé API; le mode local utilise une session signée HttpOnly si activée et si l’API_KEY est configurée. Les écrans Grafana/Prometheus renvoient vers leurs interfaces authentifiées; aucun tableau n’est simulé dans l’application.

Le 16 décembre 2026, 42 images du split validation NEU-DET ont été envoyées à l’API réelle d’inspection (7 par classe). YOLO11 a retourné 92 détections; latence vision moyenne 274,09 ms et médiane 226,59 ms. Les inspections portent la provenance `demo` et le badge de source NEU-DET; elles sont exclues des KPI par défaut. Aucun score de précision n’est déduit de ces sorties. PatchCore n’a pas été exécuté : les artefacts locaux ciblent MVTec `metal_nut` et la compatibilité NEU-DET n’est pas établie. Les métriques reproductibles sont dans `docs/screenshots/neu-det-metrics.json`.

## État final vérifié — 22 décembre 2026

Le [rapport final de conformité](RAPPORT_FINAL_CONFORMITE.md) fait autorité pour les résultats antérieurs; le [rapport final observabilité/RAG](RAPPORT_FINAL_OBSERVABILITE_RAG.md), daté du 22 décembre 2026, précise les instruments IA ajoutés et le blocage de vérification live lors de cette passe. La suite backend a précédemment compté **130 tests réussis**; les tests ciblés d'observabilité/RAG ont ensuite passé 51 tests, mais la suite complète n'a pas pu être relancée dans cette passe. Playwright reste à deux scénarios réussis et un scénario voix ignoré. La fidélité sémantique RAG, l’identité des auteurs, la validation terrain et le parcours voix navigateur restent non validés.
