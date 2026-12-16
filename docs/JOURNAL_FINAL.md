# Journal de finalisation — Vistara Industria

## État vérifié le 16 décembre 2026

Les modifications locales preexistantes ont ete conservees. Aucune reconstruction d image, aucun telechargement de poids, reset de base ou operation sur les volumes de donnees n a ete effectue. Les commits du lot de finalisation sont dans l historique Git. Les scenarios Playwright qui ecrivent des inspections ont tourne sur une instance separee et une base SQLite temporaire. La base PostgreSQL normale est restee a 32 inspections et a la revision Alembic `20261215_0005`.

| Fonctionnalité | État initial constaté | Travail effectué | Preuve de fonctionnement | Résultat des tests | Limites restantes |
|---|---|---|---|---|---|
| Caméra intelligente | Code live présent; cadence et arrêt non vérifiés | Accusé WebSocket ajouté aux frames rejetées par cadence; fermeture asynchrone ne remplace plus l’état « Arrêtée »; mesure de boucle UI ajoutée au scénario | Test caméra virtuelle de 120 s, capture et arrêt réussis; métriques dans `docs/screenshots/camera-virtual-metrics.json` | Playwright réussi | Caméra virtuelle Chromium, pas webcam physique; pertes de frames attendues sous charge |
| Correction des détections | API et éditeur présents, parcours navigateur non vérifié | Aucun changement fonctionnel de correction requis | Playwright a changé une classe, supprimé une boîte, dessiné une annotation, enregistré puis retrouvé l’événement dans la file | Playwright réussi | File de réétiquetage manuelle; aucun réentraînement automatique |
| Voix et question sur image | Whisper et commandes présentes; interaction multimodale manuelle non validée | Pas de modification pendant cette passe | Tests unitaires existants; disponibilité locale Faster-Whisper confirmée par `/system/status` | Pytest inclus dans 111 tests | Pas de test microphone navigateur ni benchmark réel de transcription; WER non mesuré; corpus de référence absent |
| YOLO11 / PatchCore | Modèles locaux et API présents, disponibilité à reconfirmer | Aucune modification de modèles/poids | `/system/status` indique YOLO ONNX CPU et PatchCore CPU disponibles; la capture virtuelle a produit des frames analysées | Pytest et Playwright réussis | Pas de mAP/précision sur validation; heatmap et contrôle flou/exposition/reflets non évalués ici; scores bruts non calibrés |
| Assistant documentaire RAG | Recherche implémentée, corpus public absent; encodeur local déjà installé | Deux synthèses OSHA de démonstration ajoutées, URL et licence consignées; embeddings construits localement; versions antérieures désactivées et conservées | API testée sur quatre questions; parcours navigateur ouvre une référence et son lien primaire OSHA | Source attendue top 1 : 4/4; scores 0,7632; 0,7529; 0,5174; 0,6205 | Petit benchmark; génération Ollama et fidélité sémantique générative pas évaluées |
| Migrations / PostgreSQL | Migrations additives existantes, état à confirmer | État lu en lecture seule | `alembic current` = `20261215_0005`, identique à `heads`; PostgreSQL accepte les connexions; 32 inspections conservées | Vérification directe réussie | Aucun test de restauration de sauvegarde effectué |
| Redis / FastAPI | Services prévus dans Compose | Vérification de santé | Redis `PONG`; `/health`, `/metrics` et `/openapi.json` retournent HTTP 200 | Vérification directe réussie | `/metrics` non protégé; métriques locales en mémoire |
| MLOps / supervision | Prometheus partiel; Grafana, MLflow, DVC, Pandera, Evidently absents | État documenté, aucun service secondaire ajouté au démarrage normal | Configuration Prometheus et dossiers `ops/`; statut des composants consulté | Pas d’intégration de ces outils exécutée | Ajouter et tester séparément les services/outils utiles; Prefect non justifié par le flux actuel |
| Interface et provenance | Interface déjà développée, validation navigateur partielle | Parcours correction/caméra vérifiés; données de test isolées | Captures Playwright sous `docs/screenshots/`; provenance des inspections E2E `test` | 2 scénarios Playwright réussis | Contraste, clavier et toutes les actions de tous les modules non audités exhaustivement |
| Power BI | Vues et kit documentaire présents | État confirmé depuis les documents disponibles | Guide et kit `docs/powerbi/` | Non vérifié dans Power BI Desktop | PBIX et connexion interactive restent manuels |

## Mesures de caméra virtuelle

Dernière mesure Playwright avec Chromium `fake_device_0`, durant 121 secondes. La capture vidéo simulée a tourné à environ 20 FPS. Le modèle a traité 153 frames (1,25 frame/s), avec latence moyenne 170,98 ms, P95 313,99 ms et 71 frames abandonnées. Le retard maximal de la boucle JavaScript du navigateur était de 26,60 ms; l’action Playwright la plus lente mesurée était de 35,20 ms. Ces chiffres décrivent ce poste, ce conteneur, ce modèle et cette caméra virtuelle; ils ne caractérisent pas une webcam physique ni une cadence industrielle garantie.

Le test a mis en évidence un blocage réel : une frame rejetée silencieusement pour cadence laissait le navigateur en état « frame en vol ». Le serveur renvoie désormais un événement `frame_dropped` pour libérer cet état. La fermeture déclenchée par l’utilisateur ne modifie plus l’état d’arrêt après le callback asynchrone `onclose`.

## Résultats finaux

- `docker compose exec -T backend python -m pytest -q` : **111 passed**, aucun échec.
- `node node_modules/@playwright/test/cli.js test --config=playwright.isolated.config.cjs` : **2 passed**, dont la caméra pendant 120 secondes.
- PostgreSQL : prêt; Alembic `20261215_0005` = head; nombre d’inspections avant/après : 32.
- Redis : `PONG`.
- `/health`, `/metrics`, `/openapi.json` : HTTP 200.
- YOLO11 ONNX, PatchCore, Faster-Whisper, RAG, Ollama : disponibles selon `/system/status` à `2026-12-16T10:05:25Z`.
- Corpus public de démonstration : deux documents actifs (`OSHA 1910.212` et `1910.147`), 10 chunks; quatre versions antérieures sont désactivées et conservées. Recherche : source attendue top 1 pour 4/4 questions; parcours navigateur a ouvert le passage et le lien externe. La proposition reste extractive; fidélité d’une génération Ollama non mesurée.
- `git diff --check` : aucune erreur d’espacement; seulement avertissements de conversion CRLF de Git.

## Commandes PowerShell

```powershell
# Démarrage normal, données et poids locaux conservés
docker compose up -d db redis backend

# Santé et migrations
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health
docker compose exec backend alembic current
docker compose exec db pg_isready -U copilote -d copilote
docker compose exec redis redis-cli ping

# Tests API/unitaires
docker compose exec backend python -m pytest -q

# Tests navigateur (base dédiée SQLite sur le port 8001)
docker compose -p vistarae2e -f docker-compose.e2e.yml up -d backend
npm run test:e2e
docker compose -p vistarae2e -f docker-compose.e2e.yml down
```

Le fichier `docker-compose.e2e.yml` n’a pas de volume de base persistant et ne remplace pas le projet Compose normal. Le scénario utilise une image du dataset MVTec étiquetée `test`; les résultats E2E ne sont pas des inspections réelles.

## Opérations restantes

1. Tester caméra et microphone physiques sur le poste de soutenance.
2. Évaluer WER avec les audios de référence autorisés; comparer règles lexicales et Ollama selon un protocole reproductible.
3. Créer une validation visuelle annotée et mesurer précision/rappel/mAP, contrôle qualité d’image et ONNX FP32/INT8. Ne pas assimiler score brut et probabilité calibrée.
4. Étendre l’évaluation RAG à davantage de questions; tester le refus sans source et la fidélité si une génération Ollama est activée.
5. Décider quels outils MLOps doivent être réellement exploités; provisionner et tester Prometheus/Grafana si requis. MLflow, DVC, Pandera et Evidently sont absents du runtime actuel.
6. Assembler et vérifier le PBIX dans Power BI Desktop; exécuter la CI sur GitHub; auditer les secrets et tailles de fichiers avant toute publication.
7. Finir l’audit accessibilité/clavier/contrastes et les contrôles qualité visuelle qui ne sont pas couverts par les deux scénarios E2E.

Les commits logiques du lot A ont ete crees; leur etat de publication se verifie dans l historique Git. Aucun service payant n est necessaire au parcours teste.

## Lot A — mesures et état des outils (16 décembre 2026)

Le corpus Common Voice Spontaneous Speech FR local a fourni 30 extraits validés (licence CC0 indiquée dans le README livré avec le corpus). Seuls les nombres agrégés ci-dessous sont consignés dans Git; aucun audio ni transcription du corpus n'y est copié.

| Mesure | Sans lexique métier | Avec lexique métier |
|---|---:|---:|
| WER global | 18,01 % (121 erreurs / 672 mots) | 18,30 % (123 erreurs / 672 mots) |
| WER moyen par extrait | 21,51 % | 22,04 % |
| Erreurs sur les mots métier présents dans ces phrases | 0,0 % | 0,0 % |

Sur ces 30 conversations générales hors domaine, les règles ont classé les 30 extraits `inconnue` (exactitude négative 100 %). Ollama local `qwen2.5:3b` en a classé 27/30 correctement (90 %), avec trois faux positifs (`detecter` deux fois, `arreter` une fois). Ce protocole mesure le rejet négatif; il ne mesure ni le rappel ni la précision des commandes d'inspection positives. Le lexique a légèrement détérioré le WER global; il ne doit donc pas être présenté comme un gain. Les deux passes sont séquentielles et leurs latences médianes ne sont pas comparables (échauffement du modèle inclus).

Le mapping question-image accepte « fissure/fêlure » vers YOLO `crazing` comme approximation, signale cette approximation, et répond depuis les détections persistées. Les synonymes « éraflure », « porosité » et « décoloration » sont associés respectivement à `scratches`, `pitted_surface` et `patches`. Les tests unitaires ciblés passent (12/12); la suite backend passe (114/114).

Le scénario Playwright de question par micro virtuel est préparé dans `e2e/voice/question-image.spec.js` et `playwright.voice.config.cjs`. Il requiert un WAV parlé fourni par `VISTARA_QUESTION_WAV`. Aucun WAV valide de la phrase cible n'était disponible : la synthèse vocale Windows locale a échoué, et le fichier local de 46 octets n'est pas un enregistrement exploitable. Le scénario a donc été ignoré; la transcription, l'intention, la réponse de bout en bout et le dessin des boîtes ne sont pas déclarés testés. L'interface affiche désormais la raison d'échec de l'inspection dans le panneau de résultat, mais ce parcours d'échec n'a pas encore de preuve navigateur.

| Outil demandé | État vérifié à la fin de ce lot |
|---|---|
| MLflow suivi / registre | Absent du runtime. Les références YOLO11 (mAP50 0,761 PyTorch, 0,732 ONNX) et PatchCore metal_nut (AUROC image 94,57 %) fournies dans le brief ne sont ni importées ni vérifiées dans MLflow. |
| DVC datasets / poids | Absent; non initialisé. Aucun gros fichier n'a été déplacé ou ajouté à Git. Il faut décider d'un stockage DVC avant de suivre les chemins existants. |
| Pandera | Absent du runtime; aucun schéma actif ni quarantaine intégrée. |
| Evidently | Absent; aucune comparaison de dérive sous changement de luminosité n'a été faite. |
| Prometheus / Grafana | Partiel : configurations de collecte et datasource existent; `/metrics` expose seulement compteurs HTTP et temps cumulés en mémoire. Endpoint non protégé, aucune métrique dédiée inference/FPS, aucun service, profil Compose ou dashboard testé. |
| Prefect | Absent et non retenu : le pipeline actuel est une séquence courte d'appels API et d'événements; un ordonnanceur supplémentaire n'apporte pas de besoin démontré. |

Les captures des interfaces MLflow, Grafana et Evidently ne sont pas disponibles car ces outils n'ont pas été démarrés. Le détail est repris dans `docs/MLOPS.md` et le rapport de projet.

### Vérification navigateur complémentaire

La suite backend réexécutée après les changements vocaux donne 114 tests réussis. Le scénario Playwright de correction a réussi sur SQLite isolé. Le scénario caméra a réussi lors d'un lancement isolé, mais a aussi dépassé son seuil d'événement-loop dans deux essais récents (817,70 ms et 465,80 ms pour un seuil de 250 ms); le résultat global de cette relance n'est donc pas entièrement vert. Le fichier `docs/screenshots/camera-virtual-metrics.json` conserve la dernière mesure brute : 121 s, capture 19,8 FPS, 130 frames d'inférence, moyenne 446,05 ms, P95 718,15 ms, 38 frames abandonnées et action Playwright maximale 193,97 ms. Ces écarts d'une exécution à l'autre indiquent une mesure instable sur ce poste; ne pas interpréter le test comme une garantie de performance.

Le scénario voix dédié est bien découvert par Playwright, mais ignoré tant qu'aucun WAV PCM non vide contenant la phrase cible n'est fourni via `VISTARA_QUESTION_WAV`. Il n'a pas validé la transcription réelle ni le surlignage.

## Lot B — interface et jeu NEU-DET (16 décembre 2026)

Le tableau de bord et la page Analytics utilisent Apache ECharts pour les graphes, une heatmap temporelle, des infobulles et le détail filtré. Les clics sur période, classe ou équipement appliquent des filtres croisés. GSAP anime les compteurs; les animations sont désactivées ou réduites selon `prefers-reduced-motion`. Le flux caméra a un indicateur animé, lui aussi soumis à la préférence de mouvement. Ces interactions ont été capturées sur l’instance locale; elles ne constituent pas une mesure de performance d’affichage.

L’écran `/login` est une page d’accueil décorative, avec fond abstrait et accès à l’application; l’authentification et les rôles ne sont pas implémentés. Captures Playwright réelles des pages d’accueil, tableau de bord, inspection, historique, équipements, assistant, modèles, documents et analytics ajoutées dans `docs/screenshots/`. Les captures des logos de la barre latérale et de l’écran d’accueil montrent des fichiers SVG sans arrière-plan/cadre dessiné. L’aperçu favicon est une capture d’un SVG transparent affiché dans le navigateur, lequel présente la zone de page blanche.

Le script `scripts/run_neu_det_demo.py` a traité **42 images** du split validation local (7 de chacune des 6 classes) par le vrai endpoint d’inspection et le modèle YOLO11. Les 42 inspections sont persistées avec provenance `demo`, source `dataset_demo`, badge NEU-DET et split `validation`; par défaut, elles sont exclues des KPI, avec une option d’inclusion. Le script Playwright des captures a vérifié dans le navigateur le compteur des exemples exclus/inclus, puis un vrai clic sur une barre de classe qui a appliqué le filtre croisé. La latence vision renvoyée par le pipeline est en moyenne **274,09 ms**, médiane **226,59 ms**. Les sorties comptent 92 boîtes YOLO au total (crazing 8, inclusion 29, patches 20, pitted_surface 9, rolled-in_scale 12, scratches 14); ces nombres sont des détections, pas une mesure de précision.

PatchCore n’a pas été appliqué aux images NEU-DET : les artefacts locaux de son coreset sont entraînés pour la catégorie MVTec `metal_nut`, sans compatibilité établie avec les surfaces d’acier NEU-DET. Les annoncer comme un pipeline multi-modèle valide serait trompeur. La demande d’exécuter YOLO11 et PatchCore sur NEU-DET est donc partiellement satisfaite : seule la branche YOLO11 est mesurée. Le dataset n’a pas été copié dans Git.

La suite API ciblée après ajout des champs de provenance/analytics a passé 16 tests; la suite backend complète a ensuite passé **116/116 tests** après l’intégration finale du lot. Le README et le guide de soutenance sont actualisés avec ces résultats et les captures.
