# Journal cumulatif - Copilote d'inspection

## Point de controle initial

- Suite initiale de reference: 87 tests passes dans le conteneur Docker Compose backend.
- Runtime Compose: Python 3.11.18. La machine hote expose Python 3.11.0 mais pas pytest (`No module named pytest`); pytest est installe dans le conteneur, d'ou le choix de `docker compose exec backend python -m pytest`.
- PostgreSQL conservait 22 inspections historiques, sans provenance auparavant. Les trois vues `bi_fact_*` etaient presentes.
- Le dataset documentaire RAG est vide. Les modeles vision existants occupent environ 986 MB; ils n'ont pas ete modifies.
- Un checkpoint des sources (sans donnees ni poids) a ete cree dans le repertoire temporaire Windows `copilote-checkpoint-20261215-193715.zip`; aucun commit ni branche n'a ete cree.

## Phase de fiabilite et interface

### Fait

- Ajout d'une colonne `inspections.provenance`, via migration Alembic additive `20261215_0002`. Les 22 lignes historiques sont conservees et marquees `non_verifiee`.
- Les analytics et recurrents ne comptent par defaut que `reelle`; la route accepte aussi `demo`, `test`, `non_verifiee` ou `toutes`. L'export CSV preserve son prefixe existant et ajoute `provenance` en derniere colonne.
- Interface eclaircie avec tokens CSS Aubergine/Champagne/Eucalyptus, logo SVG Orbe Industrie, provenance visible, selection camera et capture d'erreurs navigateur.
- Ajout d'un enregistrement micro navigateur MediaRecorder et d'une preecoute; le fichier WebM existant est transmis au pipeline Faster-Whisper.
- Ajout d'une commande vocale lexicale conservatrice; les concepts inconnus, les recherches regionales et la comparaison historique sont explicitement marques comme non executes/non pris en charge.
- Ajout d'un endpoint heatmap qui limite le service aux fichiers sous le repertoire PatchCore autorise, avec affichage et reglage d'opacite dans l'interface.
- Ajout d'annotations de boites validees par rapport aux dimensions de l'image, journalisees comme evenements et visibles dans `/learning/queue`. Aucun apprentissage ou reeentrainement automatique n'est lance.
- Provenance ajoutee aux vues Power BI inspections et detections via migration `20261215_0003`. Ajout de tests de provenance, limites des commandes vocales, corrections humaines, et acces a la heatmap.

### Tests et mesures executes

- `docker compose exec backend python -m pytest -q`: **94 passes, 0 echec**, deux avertissements de deprecation FastAPI sur `on_event`.
- `node --check` du JavaScript extrait de la page: passe apres l'ajout final du selecteur camera, sur l'etat final.
- Routes HTTP locales: `/health` HTTP 200; page d'accueil HTTP 200; les marqueurs du logo et de MediaRecorder sont presents.
- Migration `20261215_0002` appliquee sur PostgreSQL. Verification SQL: 22 inspections `non_verifiee`, revision Alembic `20261215_0003`, les trois vues BI presentes.
- Mesure live precedente sur 6 images existantes avec YOLO reel: latence moyenne chaude 110.27 ms; P95 sur ces 6 frames 243.76 ms. Ce n'est pas un test de webcam physique, ni une mesure FPS representative.

## Limites et travaux restants

- `reelle` est une declaration client et non une provenance authentifiee. L'API n'a toujours ni authentification JWT, ni roles, ni identite serveur verifiee; les KPI doivent etre lus comme "reel declare" jusqu'a mise en place de l'authentification.
- Le code UI existant reste une page HTML/JS unique; les onze pages separees de navigation et l'ensemble des fonctions UX specifiques ne sont pas realises.
- La correction actuelle permet d'ajouter des boites et de les auditer; l'edition/suppression complete des detections existantes et la creation d'un jeu d'entrainement exportable restent a faire.
- Aucun jeu de calibration independant n'a ete fourni. Aucune calibration de probabilite, precision de triage, ni nouvelle evaluation WER n'est revendiquee.
- Pas de comparaison benchmarkee entre extraction lexicale et classifieur avance; la commande reste une baseline regles/lexique. YOLO ne traite que ses classes apprises; pas de YOLO-World/YOLOE ou DINOv2 telecharge.
- RAG et Ollama sont dans le code, mais aucun document industriel source n'est actuellement importe; aucune procedure ne peut etre verifiee.
- MLflow, DVC, Pandera, Evidently, Prometheus/Grafana, SAM2, MCP, Prefect, Kubernetes, Terraform et Feast n'ont pas ete installes/configures. Aucun nouveau conteneur ou modele lourd n'a ete telecharge.
- Microphone et selection physique de camera n'ont pas ete valides dans un navigateur avec materiel reel; le test HTTP et la syntaxe JS ne remplacent pas ce controle.
- Power BI Desktop et la connexion interactive Power BI restent non testes.
- Le workflow GitHub Actions n'a pas ete execute sur GitHub.

## Fichiers modifies dans cette phase

- `backend/app/models.py`, `backend/app/main.py`, `backend/app/fusion.py`, `backend/app/schemas.py`
- `backend/app/static/index.html`, ajout de `backend/app/static/orbe-logo.svg`
- Ajout de `backend/migrations/versions/20261215_0002_inspection_provenance.py`, `backend/migrations/versions/20261215_0003_bi_detection_provenance.py`
- `backend/tests/test_analytics_live.py`, `backend/tests/test_inspections.py`, `backend/tests/test_fusion.py`
- Ajout de `docs/JOURNAL_COPILOTE.md`, mise a jour de `docs/POWER_BI.md`

## Actions manuelles requises pour une demonstration fiable

1. Dans un navigateur recent sur `http://127.0.0.1:8000`, accorder les permissions camera et microphone et tester les boutons. `localhost` est un contexte navigateur local autorise; verifier aussi une seconde camera si disponible.
2. Importer de vraies procedures industrielles avant de demander des conseils RAG.
3. Fournir les 12 audios de reference avant d'executer l'evaluation WER.
4. Avant d'utiliser `reelle`, implementer l'authentification/roles et definir qui peut certifier la provenance; a present, la selection est declarative.
5. Pour Power BI, se connecter a PostgreSQL local via les vues documentees dans `docs/POWER_BI.md`.

## Lancement local

```powershell
docker compose up -d
# migrations executees au demarrage; controle manuel facultatif:
docker compose exec backend alembic upgrade head
# tests complets:
docker compose exec backend python -m pytest -q
# ouvrir l'interface:
Start-Process http://127.0.0.1:8000
```

## Validation globale — 15 decembre 2026

- Migrations additives `20261215_0004` et `20261215_0005` appliquees sans remise a zero. Revision courante `20261215_0005`; les 23 inspections persistent (22 `non_verifiee`, 1 `test`). Sept vues BI sont visibles dans PostgreSQL.
- Suite complete dans le conteneur Compose: 108 tests passes, 0 echec; deux avertissements FastAPI sur `on_event`.
- Verification syntaxique: `node --check backend/app/static/app.js` et `python -m compileall -q backend/app backend/tests` reussis.
- Inférence reelle sur `metal_nut/test/good/000.png`: YOLO ONNX a retourne trois boites; PatchCore CPU a produit une heatmap dans `/tmp` et un score image brut de 4.1387 sous son seuil configure. Ces sorties sur un exemple ne mesurent pas la precision.
- Un appel local court a `qwen2.5:3b` a retourne `OK` en 11.79 s. Aucun document technique reel n'etant importe, le parcours RAG n'a pas genere de conseil documentaire.
- Les douze fichiers `note01.m4a` a `note12.m4a` references dans `data/voix/references.csv` sont absents. WER non execute. Le repertoire ne contient pas d'autre audio M4A; aucune note n'a ete creee.
- `GET /metrics` et `/health` repondent 200. Prometheus/Grafana et Prefect, Pandera, Evidently, DVC et MLflow ne sont pas installes/demarres; leur statut reste explicitement partiel.
