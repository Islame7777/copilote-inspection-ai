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

Pandera n’est pas actif. La validation actuelle utilise des contrôles applicatifs/Pydantic et la quarantaine Pandera demandée reste à implémenter. Aucun fichier du corpus vocal de référence n’a été évalué dans cette finalisation; les références mentionnées dans le journal précédent étaient absentes. Aucun jeu vocal synthétique n’a été produit.

## Vision, voix et multimodalité

YOLO retourne les classes apprises (crazing, inclusion, patches, pitted_surface, rolled-in_scale, scratches) avec boîtes et score brut. PatchCore retourne un score d’anomalie et une carte quand ses artefacts locaux sont disponibles. Un exemple réel consigné précédemment a produit trois boîtes YOLO et un score PatchCore brut 4.1387 sous le seuil configuré. Cet exemple ne mesure ni précision ni rappel. Une mesure historique YOLO sur six images est consignée dans `JOURNAL_COPILOTE.md` (moyenne 110,27 ms, P95 243,76 ms); échantillon trop petit pour caractériser le temps réel.

Faster-Whisper accepte notamment WebM; le traitement dépend du bundle local. Le parseur lexical distingue des commandes prises en charge et refusées. Les synonymes sont des correspondances approximatives : `craquelure` vers `crazing`, `rayure` vers `scratches`, `calamine` vers `rolled-in_scale`; fissure/crack et corrosion ne sont pas des classes du YOLO courant. Une intention « question sur l’image » et une réponse fondée sur les détections de l’inspection sont présentes et couvertes par des tests unitaires. La chaîne microphone navigateur → transcription réelle → question contextualisée n’a pas été validée de bout en bout pendant cette finalisation.

La fusion conserve les sources, signale les incertitudes et ne transforme pas les scores bruts en probabilité calibrée ou gravité. Aucune calibration indépendante n’est disponible. Le RAG peut rechercher les documents explicitement importés et refuse une réponse documentaire sans source exploitable. Un corpus de démonstration contient deux synthèses françaises des textes OSHA 29 CFR 1910.212 et 1910.147, avec URL et licence public domain consignées. Sur quatre requêtes préparées, la source attendue est classée première dans 4/4 cas, avec des similarités de 0,5174 à 0,7632. Ce benchmark est trop petit pour représenter la pertinence générale. La proposition est extractive et générique; la référence locale et le lien OSHA ont été ouverts dans le navigateur. Aucune génération Ollama ni fidélité sémantique générative n’a été évaluée. Les documents sont du droit américain de démonstration, pas des procédures locales.

## Base de données, analytics et opérations

PostgreSQL est prévu en Compose; Alembic porte les changements de schéma. `/metrics` expose des métriques HTTP en mémoire et une configuration Prometheus existe. Il n’y a pas d’authentification, de rôles, de protection dédiée de `/metrics`, ni de tableau Grafana opérationnel vérifié. MLflow, DVC, Pandera et Evidently ne sont pas actifs. Prefect n’est pas utilisé : l’API appelle directement les traitements et aucun besoin de planification/orchestration n’est établi à ce stade.

## Sécurité et déploiement

L’application vise un lancement local via Docker Compose. `.env`, `data/` et les modèles PatchCore locaux sont exclus par `.gitignore`; l’audit exhaustif de secrets et de fichiers supérieurs à 50 Mo est une étape bloquante avant tout push. Les champs technicien et provenance restent déclaratifs. Le traitement des médias doit être utilisé avec des données autorisées. Aucun service payant n’est requis par le parcours documenté.

## Tests et résultats connus

À la date de finalisation, `docker compose exec -T backend python -m pytest -q` a réussi : **111 tests, 0 échec**. Les deux scénarios Playwright ont aussi réussi avec un backend de test isolé et une base SQLite temporaire. La caméra simulée a tourné pendant 120 secondes. Le workflow GitHub Actions n’a pas été exécuté sur GitHub. Aucun test webcam physique, mAP, WER, benchmark int8 ou évaluation RAG n’est disponible.

| Mesure | Résultat documenté | Interprétation |
|---|---:|---|
| Suite pytest | 111/111 | Tests automatisés du dépôt dans le conteneur existant |
| Caméra virtuelle Playwright | 121 s; 153 frames; moyenne 170,98 ms; P95 313,99 ms | Capture ~20 FPS, inférence 1,25 FPS, 71 frames abandonnées; retard maximal de boucle UI 26,60 ms; caméra synthétique Chromium uniquement |
| YOLO sur un exemple MVTec | 3 boîtes | Exemple seulement, pas une mesure de précision |
| PatchCore sur un exemple MVTec | score brut 4,1387 sous seuil | Exemple seulement |
| YOLO sur six images (historique) | moyenne 110,27 ms; P95 243,76 ms | Petit échantillon consigné précédemment |
| WER, mAP, FPS webcam, ONNX int8 | Non mesurés | Données/protocole/exécution absents |

## État des technologies

| Technologie | Rôle | État | Déjà utilisée dans les projets antérieurs déclarés ? |
|---|---|---|---|
| FastAPI | API | Utilisée | Oui |
| PostgreSQL / SQLAlchemy | Persistance | Opérationnelle dans Compose et vérifiée | Non |
| Alembic | Migrations | Head `20261215_0005` vérifié sur la base active | Non |
| YOLO11 / ONNX Runtime | Détection | Présent, évaluation complète absente | Non |
| PatchCore | Détection d’anomalies | Présent, dépend des artefacts locaux | Non |
| faster-whisper | Transcription | Code présent, modèle local requis | Non |
| Ollama | Génération locale optionnelle | Chemin présent, disponibilité externe locale | Oui |
| RAG | Recherche de passages | Partiel, deux documents publics de démonstration, mini-benchmark 4/4 top 1 | Oui |
| Prometheus / Grafana | Supervision | Partiel / absent | Non |
| MLflow / DVC / Pandera / Evidently | MLOps / qualité / dérive | Absents | Non |
| Prefect | Orchestration | Absent, non requis démontré | Non |
| Power BI / Deneb | Analytics | Kit préparatoire; assemblage utilisateur | Non |
| GitHub Actions | CI | Workflow préparé, exécution distante inconnue | Non |
| React, Django, Streamlit, LangGraph, Qdrant, Neo4j, Kafka, Airflow, MinIO | Technologies déclarées connues | Non utilisées dans ce prototype | Oui |

## Limites et suite

Les principales limites sont la validation terrain, l’absence d’authentification, les données documentaires et vocales manquantes, l’absence de mesures robustes des modèles, le traitement vocal limité aux intentions existantes et les outils MLOps non activés. Les actions concrètes restantes sont listées dans `JOURNAL_FINAL.md`; la webcam physique doit être testée pendant dix minutes par l’utilisatrice, le PBIX assemblé dans Desktop et le workflow vérifié sur GitHub.

## Mesures du lot vocal

Une évaluation locale a transcrit 30 extraits Common Voice Spontaneous Speech FR. Le WER global mesuré était de 18,01 % sans lexique (121 erreurs sur 672 mots) et de 18,30 % avec le lexique industriel (123/672); dans ce petit échantillon, le lexique n'améliore pas la transcription. Les règles ont rejeté 30/30 phrases générales comme `inconnue`; Ollama `qwen2.5:3b` en a rejeté 27/30 (90 %) et a produit trois faux positifs. Il s'agit d'une évaluation négative seulement, sans commandes positives d'inspection. Les audios et transcriptions du corpus restent hors Git.

Les synonymes français ajoutés sont testés par les tests unitaires. Le scénario Playwright du micro virtuel est préparé mais non exécuté faute d'un WAV valide prononçant la question cible; aucune transcription ou réponse multimodale de ce parcours n'est revendiquée comme validée. Voir [`JOURNAL_FINAL.md`](JOURNAL_FINAL.md) pour les états outil par outil et les tests.

La suite backend a réussi 116 tests après intégration du lot B. Playwright a validé le parcours de correction sur une base isolée. La caméra virtuelle a réussi un lancement isolé, mais deux relances récentes ont dépassé le seuil d'événement-loop configuré; les latences observées sont variables selon l'exécution et le poste. Le test voix apparaît comme ignoré sans WAV cible valide.

## Glossaire

- **Boîte englobante** : rectangle localisant une détection dans l’image.
- **Score brut** : sortie numérique du modèle, sans calibration probabiliste garantie.
- **PatchCore** : méthode de détection d’anomalies par comparaison de représentations locales.
- **RAG** : récupération de passages documentaires avant formulation d’une réponse.
- **Provenance** : étiquette déclarée de l’origine d’une inspection.
- **P95** : valeur sous laquelle se situent 95 % des latences mesurées dans l’échantillon concerné.

## Mise à jour lot B — interface et données de démonstration

L’interface comprend un tableau de bord/analytics ECharts, filtrage croisé, drill-down et heatmap temporelle. GSAP fournit l’animation des compteurs; `prefers-reduced-motion` est respecté. La page `/login` est une entrée décorative et ne constitue pas une authentification. Les captures Playwright des pages principales et des logos figurent dans `docs/screenshots/`.

Le 16 décembre 2026, 42 images du split validation NEU-DET ont été envoyées à l’API réelle d’inspection (7 par classe). YOLO11 a retourné 92 détections; latence vision moyenne 274,09 ms et médiane 226,59 ms. Les inspections portent la provenance `demo` et le badge de source NEU-DET; elles sont exclues des KPI par défaut. Aucun score de précision n’est déduit de ces sorties. PatchCore n’a pas été exécuté : les artefacts locaux ciblent MVTec `metal_nut` et la compatibilité NEU-DET n’est pas établie. Les métriques reproductibles sont dans `docs/screenshots/neu-det-metrics.json`.

La suite backend complète passe maintenant **116/116 tests**. Le test de question vocale par micro virtuel reste ignoré faute de WAV cible. La caméra virtuelle demeure instable entre relances. Les autres actions manuelles (webcam/micro physiques, assemblage Power BI, exécution GitHub Actions) restent ouvertes.
