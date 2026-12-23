# Rapport de finalisation de la refonte Vistara Industria

Date de contrôle : 22 décembre 2026

## Portée et limites de preuve

La refonte met l’interface en cohérence avec les API et services présents, puis ajoute des vues de lecture pour MLflow, Evidently, Prometheus et Grafana. Les actions destructrices Git, les commits, les pushes, la suppression de données et les modifications Power BI n’ont pas été effectués. Le dépôt présentait déjà de nombreuses modifications indexées, non indexées et non suivies avant cette refonte; elles ont été conservées.

Les résultats de navigation décrivent une instance locale accessible pendant le contrôle. Son conteneur backend répond encore avec l’ancienne configuration de session : `/local/session` renvoie 404 et les routes de données renvoient 401. Le moteur Docker ne permettait pas de recréer les conteneurs depuis cette session. Le code et le manifeste Compose ont été contrôlés, mais l’activation effective du nouveau cookie dans un conteneur redémarré reste à confirmer.

## Parcours et écrans

- `/` sert une landing en trois phases Sunset, Twilight et Industrial Night, avec transitions au scroll, liens vers l’application et prise en charge de `prefers-reduced-motion`.
- `/app` sert l’application existante, ouverte par défaut sur le copilote IA. Le copilote relie les parcours d’inspection et les API existantes; il ne prétend pas à un historique conversationnel persistant. La validation humaine reste explicite.
- Les vues Supervision, temps réel, historique, équipements, alertes et rapports réutilisent les API existantes. Analytics s’appuie sur PostgreSQL et expose séparément un rapport Evidently historique. Documents et RAG affichent le corpus et les sources réels.
- L’écran IA/MLOps lit les métadonnées MLflow disponibles, sans déclencher d’entraînement, promotion ou rollback. DVC indique les fichiers versionnés et le besoin de la CLI. Prefect et MAPIE sont signalés comme absents/non configurés.
- Observabilité interroge les probes Prometheus/Grafana et un ensemble borné de requêtes Prometheus. Les valeurs nulles indiquent l’absence de série ou l’indisponibilité. Grafana s’ouvre dans son interface authentifiée, sans identifiants envoyés au navigateur.
- Power BI reste une ressource externe. Aucun PBIX, modèle, mesure DAX, vue SQL BI ou route analytics Power BI n’a été édité. L’écran n’affiche pas de faux rapport embarqué.

## Session navigateur et sécurité

La session locale est produite côté FastAPI à partir de `API_KEY`, d’une expiration Unix et d’une signature HMAC-SHA256. La comparaison de signature est constante; le TTL est de huit heures et une expiration trop lointaine est rejetée. Le cookie est HttpOnly, SameSite Strict, limité au chemin `/` et porte `Max-Age`; `Secure` est activé sur HTTPS. La session disparaît après expiration ou rotation de la clé.

L’émission est désactivée par défaut dans le code et peut être activée explicitement avec `LOCAL_DEMO_SESSION=true`. En mode activé, le bootstrap exige une origine correspondant à l’hôte et un client/hôte loopback. Les mutations API authentifiées par cookie exigent également une origine identique; les requêtes avec une clé explicite restent compatibles pour les clients non navigateur. Le WebSocket `/ws/live` accepte le cookie de session de même origine ou le sous-protocole API historique. Le JavaScript ne stocke ni ne transmet `API_KEY` et n’envoie pas de clé comme sous-protocole WebSocket.

Cette session locale n’identifie pas un technicien, ne fournit pas de rôles et n’est pas une authentification multi-utilisateur. Le middleware API ne contrôle les routes de données que lorsqu’une `API_KEY` est configurée; sans elle, le mode de protection par clé est désactivé et le bootstrap n’émet aucun cookie. Les valeurs d’exemple de `.env.example` doivent être remplacées localement avant lancement. Aucun fichier `.env` ou secret réel n’a été lu ou imprimé.

## Services et fonctions raccordés

| Domaine | Liaison réelle | État vérifié |
|---|---|---|
| Inspection multimodale | Routes FastAPI d’inspection, transcription, assistant, rapports et WebSocket déjà présents | UI navigable; inférence bout en bout non rejouée ici |
| MLflow | SQLite locale montée en lecture seule; expériences, runs, paramètres filtrés, métriques et versions exposés sans artefacts | Endpoint ajouté; conteneur actualisé non vérifiable |
| Prometheus | Probe readiness et six requêtes PromQL fixées, sans requête arbitraire du navigateur | Services HTTP joignables pendant le smoke test; valeurs API non authentifiées dans le runtime actuel |
| Grafana | Probe `/api/health`, volume de données et provisioning Compose | Health HTTP observé; login et dashboards non vérifiés par API authentifiée |
| Evidently | JSON et manifest agrégés montés en lecture seule | Rapport historique présent; il ne prouve ni dérive continue ni précision du modèle |
| DVC | `dvc.yaml`, `dvc.lock` et pointeurs suivis | Configuration visible; reproduction/cache non rejoués |
| Prefect | Aucun serveur ou endpoint détecté | Non configuré, affiché ainsi |
| Données/modèles | Aucun chemin de données ou poids modifié par les écrans | Volumes existants conservés; aucun réentraînement lancé |

## Fichiers modifiés par cette passe

- Backend/session et lecture des intégrations : `backend/app/main.py`.
- Application et vues : `backend/app/static/app.js`, `backend/app/static/styles.css`, `backend/app/static/login.html`.
- Landing : `backend/app/static/welcome.html`, `backend/app/static/landing.css`, `backend/app/static/landing.js`.
- Déploiement/configuration : `docker-compose.yml`, `.env.example`.
- Contrôles automatisés : `backend/tests/test_health.py`, `backend/tests/test_security.py`, `e2e/landing.spec.js`, `e2e/camera.spec.js`, `e2e/corrections.spec.js`, `e2e/voice/question-image.spec.js`, `scripts/capture_demo_screenshots.cjs`, `scripts/verify_rag_browser.cjs`.
- Documentation : `README.md`, `docs/RAPPORT_PROJET.md`, `docs/GUIDE_SOUTENANCE.md` et ce rapport.
- `backend/app/static/gsap.min.js` : correction des séparateurs de ligne littéraux qui provoquaient une erreur JavaScript; version de la bibliothèque inchangée.

Les fichiers listés peuvent contenir d’autres modifications antérieures dans le dépôt. Aucun `git restore`, `reset`, nettoyage, commit ou push n’a été lancé. Les fichiers sous `data/`, `patchcore/models/`, les rapports de données, les migrations et les assets Power BI n’ont pas été modifiés par cette passe.

## Vérifications réalisées

- `node --check` passe pour `app.js`, `landing.js` et le GSAP réparé.
- `python -m compileall -q backend/app backend/tests/test_health.py backend/tests/test_security.py` passe.
- `docker compose config --quiet` passe avec code retour 0. Docker affiche un avertissement d’accès à `C:\Users\islam\.docker\config.json`; le manifeste Compose est malgré cela validé.
- Smoke test navigateur Playwright : trois phases de landing, CTA vers `/app`, page copilote, GSAP disponible et aucune erreur JavaScript. Navigation des 14 écrans testée sans exception d’exécution.
- Pendant le smoke test local, `/`, `/app`, `/welcome` et `/health` ont répondu 200; Prometheus `/-/ready` et Grafana `/api/health` ont répondu 200. Les appels aux routes de données étaient refusés en 401 et le bootstrap de session en 404, conformément au runtime non reconfiguré.
- `python -m pytest -q backend/tests/test_health.py backend/tests/test_security.py` n’a pas démarré : `pytest` n’est pas installé dans l’interpréteur disponible. Il n’a pas été installé.
- Les tests unitaires ajoutés pour les sessions, les probes et le résumé Prometheus sont syntaxiquement compilables mais non exécutés. Aucun test matériel webcam/microphone, inférence de modèle, création de rapport ou démarrage des profils Compose n’a été réalisé.

## Cohérence documentaire

README, rapport projet et guide de soutenance indiquent maintenant la landing `/`, l’application `/app`, l’absence de clé dans le navigateur et la limite de la session locale sans comptes ni rôles. Ils décrivent MLflow/Evidently comme lectures conditionnelles, DVC comme reproductible via CLI, et Prefect comme non configuré. Les tests et résultats historiques déjà présents dans les documents ne sont pas réinterprétés comme des tests exécutés pendant cette passe.

## Suite de validation

Après remplacement des secrets d’exemple, démarrer Compose et vérifier `/local/session`, les routes API, le WebSocket, Prometheus targets et les dashboards Grafana sur le conteneur reconstruit. Puis exécuter les tests pytest dans l’environnement projet. Refaire les scénarios caméra/voix avec appareils ou fixtures disponibles. Ces étapes sont des contrôles restants, pas des fonctions prétendument validées par le présent rapport.
