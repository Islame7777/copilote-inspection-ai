# Contrôle du Copilote IA et des parcours multimodaux

Contrôle du dépôt et de l’instance accessible le 23 décembre 2026.

## Diagnostic de disponibilité

| Vérification | Réponse observée | Interprétation |
|---|---|---|
| `GET /health` | HTTP 200 | Le serveur HTTP FastAPI répond. Cela ne vérifie pas PostgreSQL, Redis ou les modèles. |
| `GET /system/status` | HTTP 401 | Route joignable mais protégée; la session navigateur n’a pas authentifié cet appel. |
| `POST /local/session` | HTTP 404 | L’instance active ne sert pas le bootstrap de session présent dans le code du workspace. Elle semble utiliser un backend ancien ou une configuration sans cette route. |
| `GET /inspections?limit=1` | HTTP 401 | Données refusées par le middleware d’authentification, pas un backend hors ligne. |
| Docker Engine | accès refusé au pipe `docker_engine` | Impossible de recréer ou redémarrer le backend depuis cette session. |

L’interface précédente ramenait les échecs de chargement des six endpoints de données au même libellé « API indisponible ». Le code frontend distingue maintenant backend inaccessible (échec de `/health`), authentification requise (401 sur une route protégée), état système indisponible et API joignable avec services dégradés. La session est renouvelée par une requête partagée pour éviter six tentatives de bootstrap simultanées.

Le refus reste visible dans le navigateur : aucune clé API n’est demandée à l’utilisateur ni incluse dans le JavaScript. Le blocage d’authentification sur le runtime actuel n’est pas corrigible à distance sans relancer le conteneur avec le code/configuration du workspace. Le code de session HMAC et les contrôles SameSite, Secure conditionnel, HttpOnly, expiration et origine restent actifs dans les fichiers source.

## Expérience copilote mise en place dans le code

Le copilote a maintenant un fil de conversation distinct des dashboards secondaires. Il permet de sélectionner une photographie, prévisualiser l’image, ajouter un enregistrement audio ou demander l’accès microphone, saisir une description et choisir YOLO11 ou PatchCore. Le formulaire envoie réellement ces champs à `POST /inspections`; il ne crée pas d’inspection uniquement côté navigateur.

Le backend enregistre l’image et, si fournie, l’audio, exécute le moteur choisi, calcule la fusion disponible, recherche des documents, puis persiste l’inspection et un rapport brouillon. La description opérateur est ajoutée au contexte persisté, incluse dans la requête RAG et ajoutée à la synthèse des modalités. Le résultat de l’API est rendu dans le fil : état de décision, classes/boîtes/scores bruts YOLO ou score brut PatchCore, transcription et statut voix, citations, recommandation et accès au détail avec image/heatmap/rapport.

Un suivi de conversation existe uniquement en mémoire dans l’onglet courant. Les inspections et rapports sont persistés par le backend; les questions et réponses de chat ne forment pas encore un historique de conversation persistant. L’API exige une image pour créer une inspection; l’audio et la description peuvent l’accompagner. Le parcours audio seul n’est donc pas annoncé comme pris en charge.

Les erreurs d’analyse sont différenciées dans le formulaire : 401/session, 413/taille, 422/format ou champs, 503/service, autre réponse HTTP, ou absence de connexion. Les états de modèle et des dépendances sont affichés comme tels lorsqu’un accès authentifié à `/system/status` est possible.

## Vérification des composants multimodaux

| Fonctionnalité | Résultat du test/contrôle | État |
|---|---|---|
| API | `/health` répond 200; route protégée renvoie 401 | HTTP joignable; accès fonctionnel aux données bloqué par session |
| Bootstrap de session | POST renvoie 404 dans le conteneur courant; code workspace expose `POST /local/session` | Bloqué par runtime non actualisé |
| Création d’inspection | Code poste `/inspections` et utilise la réponse backend; requête réelle non envoyée afin d’éviter une création non authentifiée/non contrôlée | Implémenté, exécution live bloquée |
| Upload d’image | Champ fichier et aperçu présents; backend accepte JPEG, PNG, WebP, BMP jusqu’à 20 Mio | Parcours UI implémenté; réception live non testée à cause du 401 |
| YOLO11 | `data/best.onnx` présent (10 628 689 octets); le Python hôte ne trouve pas `onnxruntime`; service runtime non consultable sans authentification | Artefact présent, inférence réelle non vérifiée |
| PatchCore | Le chemin de pipeline et le sélecteur `metal_nut` existent; résultat brut et carte thermique sont exposés par le code | Inférence live non vérifiée; aucune conclusion de disponibilité runtime |
| Audio / microphone | Formats acceptés par backend : wav, mp3, m4a, mp4, flac, ogg, opus, webm, aac; maximum 25 Mio. Le navigateur peut enregistrer WebM si permission disponible | Envoi intégré au même POST; transcription live non vérifiée |
| faster-whisper | Répertoire `data/models/whisper/small` contient `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.txt`; configuration source CPU/int8. Le Python hôte ne trouve pas `faster_whisper` | Bundle complet présent; dépendance hôte absente et runtime inaccessible |
| Fusion | Backend fusionne les détections et la transcription quand Whisper fonctionne; description opérateur est désormais reconnue comme modalité de la synthèse et de la recherche | Code présent; test live bloqué |
| RAG | Création d’inspection lance une recherche; sources sont incluses dans le résultat. Question d’inspection appelle Ollama et rejette les réponses sans citations valides | Endpoints présents; exécution live non vérifiée |
| Rapport | Le POST inspection crée le rapport brouillon en base; route de détail renvoie le rapport et son statut de validation | Code présent; création live non vérifiée |
| Historique | Inspections et rapports chargés depuis les routes backend; le fil rappelle les dernières inspections disponibles | Lecture live bloquée par 401 |
| Validation humaine | Route `/reports/{id}/review` et formulaire de revue existants | Implémenté précédemment; exécution live non vérifiée |
| Power BI | L’écran continue d’indiquer que le PBIX n’est pas détecté et que la connexion n’est pas vérifiée | Non connecté; aucun artefact BI touché |

Le fichier local `data/voix/question_fissures_synthetique.wav` fait 46 octets et contient zéro frame audio; il n’est pas exploitable. Le corpus Common Voice contient des MP3 français, mais le moteur de transcription n’a pas pu être invoqué dans cette passe. Aucun WER ou résultat de transcription n’est déclaré.

## Contrôles exécutés

- `GET /health`, `GET /system/status`, `GET /inspections?limit=1`, `POST /local/session` et lecture de l’OpenAPI sur l’instance accessible; statuts consignés ci-dessus.
- Vérification locale des artefacts ONNX/Whisper et de la présence de modules Python. Le bundle Whisper est présent, mais les packages `faster_whisper` et `onnxruntime` sont absents de l’interpréteur hôte.
- `node --check backend/app/static/app.js` et `python -m compileall` passent après les changements.
- Smoke test Playwright servi depuis les fichiers du workspace : `Copilote IA`, inputs image/audio/description, saisie de question et bouton d’analyse présents; zéro carte KPI et aucune erreur JavaScript.
- Smoke test contre le backend actif : il sert encore l’ancien état « Vue générale » sans les nouveaux contrôles. Cela confirme que l’instance web ne sert pas les assets du workspace actualisés. Aucun POST d’inspection n’a été effectué.
- Pytest n’est pas installé dans l’interpréteur disponible. Les tests ajoutés pour la description, les sessions et les intégrations n’ont donc pas été exécutés.

## Changements concernés

- `backend/app/static/app.js`, `backend/app/static/styles.css` : interface de conversation et inspection multimodale, erreurs de disponibilité et actions reliées aux endpoints.
- `backend/app/main.py`, `backend/app/decision.py` : description d’inspection persistée, passée à la recherche RAG et ajoutée aux modalités du rapport.
- `backend/tests/test_inspections.py`, `backend/tests/test_decision.py` : tests de persistance de la description et de sa contribution à la décision/RAG.
- Ce rapport documente les preuves et limites du runtime.

Aucun commit, push, reset, suppression, redémarrage de conteneur, modification Power BI ni suppression de données/modèles/configurations n’a été effectué.

## Mise à jour ciblée — interface premium et session (23 décembre 2026)

L’écran a été recentré sur une conversation pleine largeur : accueil de Vistara AI, bulles utilisateur/assistant, actions rapides image/audio/inspection multimodale/documents, pièces jointes dans un composeur arrondi fixe, options d’équipement repliées et animation discrète avec réduction de mouvement. Les panneaux latéraux et le bloc de services ont été retirés de cette page; les routes secondaires restent intactes. Le fil reste en mémoire d’onglet, tandis que les inspections et rapports utilisent les endpoints persistants. L’audio seul appelle `/transcriptions`; image plus audio appelle le pipeline `/inspections`.

Le bootstrap de session renvoie maintenant `session: true` quand il émet le cookie, et le wrapper API demande explicitement `credentials: same-origin`. Le renouvellement partagé, la signature, l’expiration, le contrôle d’origine et le middleware restent actifs. Le cookie et les API restent protégés.

Smoke test Playwright sur les fichiers du workspace : titre `Copilote IA`, écran d’accueil présent, quatre actions rapides, champs image/audio et saisie visibles, aperçu d’une pièce jointe fonctionnel, zéro carte KPI et aucune exception JavaScript. Le backend actif a encore renvoyé 404 à `POST /local/session`; `docker compose ps` a de nouveau été bloqué par l’accès refusé au pipe Docker. La session source a été corrigée, mais le runtime actif n’a pas été redémarré ni déclaré réparé. Les tests pytest restent inexécutables car pytest est absent.

## P1 — Retrait API_KEY et protection locale (23 décembre 2026)

Cette section remplace les constats historiques sur API_KEY et la session des sections précédentes. Le middleware HTTP n’authentifie plus par clé ou cookie : il refuse les Host autres que `localhost` ou une adresse IP loopback, et limite le port explicite à 8000. Si `Origin` est fourni, il doit correspondre exactement au Host et au schéma. Les routes sans Origin restent utilisables par des clients locaux non navigateur; Origin n’est pas présenté comme une identité. Le port FastAPI reste publié par Compose sur `127.0.0.1:8000`.

La route `POST /local/session`, le cookie, sa signature et le schéma OpenAPI API key ont été retirés. Le frontend n’amorce plus de session et n’envoie aucune clé. Le WebSocket `/ws/live` exige un Host loopback et une Origin same-origin; une tentative externe ferme la connexion avec le code 4403. Prometheus scrape le backend sans clé et le fichier de clé n’est plus monté. Les variables API_KEY et LOCAL_DEMO_SESSION ont été retirées du modèle `.env.example` et de Compose. La vérification de présence, sans afficher sa valeur, confirme qu’un `API_KEY` demeure dans `.env`; le code ne le lit plus.

| Contrôle P1 | Preuve source | Résultat / statut |
|---|---|---|
| Host DNS rebinding / port inattendu | `backend/app/main.py`, `_local_host` et middleware HTTP | Rejet prévu en HTTP 403; non exécuté en runtime |
| Origin externe ou schéma/Host discordant | `backend/app/main.py`, `_origin_matches` et middleware | Rejet prévu en HTTP 403, même en GET; non exécuté en runtime |
| Routes métier sans clé ni cookie | `backend/tests/test_security.py` cible health, inspections, status, analytics | Tests écrits; pytest indisponible (`No module named pytest`) |
| Mutation same-origin | Test du parseur de commande vocale | Écrit, non exécuté |
| WebSocket local / origine externe | Test `/ws/live` avec Origin locale puis externe | Écrit, non exécuté |
| Clé exposée au navigateur | `backend/app/static/app.js`, `login.html` | Aucun envoi de clé ni bootstrap de session dans le frontend |
| Runtime Compose | Bind 127.0.0.1 conservé; Docker Engine inaccessible via `docker_engine` | Code source seulement; conteneur non redémarré et statut réel non vérifiable |

Le test automatisé n’a pas pu démarrer faute de pytest; aucun statut HTTP de la nouvelle implémentation n’est donc revendiqué. `python -m compileall`, `node --check` et `git diff --check` passent. Aucun conteneur, volume, base, Redis, modèle, donnée ou configuration Power BI n’a été touché. L’étape manuelle restante pour le runtime est de démarrer Docker Desktop puis reconstruire/redémarrer seulement le service backend; ne pas lancer une reconstruction tant que l’utilisateur ne valide pas P1.

## Reprise UX — P1, écran Copilote IA (23 décembre 2026)

Audit source : la conversation existait déjà, mais elle était précédée d’un en-tête redondant et d’un accueil volumineux avec des actions image/audio en doublon. Le composeur affichait trop d’outils sur une ligne; le bouton Enregistrer remplaçait son contenu SVG et n’exposait pas l’état d’enregistrement aux lecteurs d’écran. L’écran n’avait pas de raccourci caméra. Les styles antérieurs donnaient une hauteur maximale fixe au fil et un `z-index` au composeur, sans détection d’un élément superposé.

Le Copilote est maintenant un espace conversationnel occupant la hauteur disponible, avec un fil défilant et un composeur ancré en bas. L’accueil est compact. Le composeur présente image, import audio, enregistrement vocal, ouverture de la caméra et contexte équipement/pièce. Les pièces jointes ont une action de retrait visible uniquement quand un fichier est sélectionné. Les boutons ont des cibles plus larges, un contour de focus clavier et un état vocal accessible; aucune grande carte décorative ne recouvre les commandes. Le raccourci caméra ouvre l’espace caméra existant. Aucune API, route, prédiction ou règle métier n’a été changée.

| Vérification | Résultat |
|---|---|
| `node --check backend/app/static/app.js` | Réussi |
| `node --check e2e/landing.spec.js` | Réussi |
| `git diff --check` ciblé | Réussi |
| E2E Playwright image / micro / caméra | Test étendu; non exécuté car aucun serveur n’écoute sur `127.0.0.1:8001` et Docker Engine reste inaccessible |
| Mesure de chargement ou comparaison visuelle navigateur | Non disponible; aucune amélioration de performance n’est revendiquée |

Fichiers de cette reprise : `backend/app/static/app.js`, `backend/app/static/styles.css`, `e2e/landing.spec.js`. Le test Playwright vérifie l’ouverture du sélecteur image, l’ajout/retrait du fichier, le démarrage/arrêt du microphone et la navigation caméra. La confirmation visuelle et l’exécution réelle demandent le runtime local. La navigation et les autres espaces sont laissés pour P2 après validation de ce P1.
