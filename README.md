# Vistara Industria · Copilote d’inspection industrielle

<p align="center"><img src="docs/vistara-banner.svg" alt="Vistara Industria — inspection industrielle assistée" width="900"></p>

[![Tests locaux](https://img.shields.io/badge/tests-127%20passed-7C9A8A)](#tests)
[![Exécution](https://img.shields.io/badge/ex%C3%A9cution-locale-3A1F3D)](#lancement)
[![État](https://img.shields.io/badge/statut-prototype-E9D8B4)](docs/JOURNAL_FINAL.md)

**Auteur : Islame OUHEMMOU** · EMSI, Big Data et IA · Groupe G3<br>
Cours « Développement et déploiement d’applications intelligentes » · M. El Bakkali

> Prototype local d’assistance à l’inspection. Il ne remplace pas une validation humaine ni les procédures de sécurité.

**Sommaire :** [Présentation](#présentation) · [Architecture](#architecture) · [Lancement](#lancement) · [Tests](#tests) · [Limites](#limites-connues-et-suite) · [Rapport](docs/RAPPORT_PROJET.md) · [Soutenance](docs/GUIDE_SOUTENANCE.md)

## Présentation

Application locale d’assistance à l’inspection. Elle relie détection visuelle YOLO11/ONNX ou PatchCore, transcription française faster-whisper, fusion explicable, décision prudente, recherche documentaire locale et revue humaine.

### Aperçu de l’interface

| Tableau de bord | Connexion de démonstration | Analytics |
|---|---|---|
| ![Tableau de bord](docs/screenshots/dashboard-final.png) | ![Écran d’accueil](docs/screenshots/login-local.png) | ![Analytics](docs/screenshots/analytics-final.png) |

La route `/` ouvre la landing Sunset Scroll; son bouton mène au copilote conversationnel sur `/app`. Quand `API_KEY` est configurée, les routes de données sont protégées par clé. En mode Compose local, `LOCAL_DEMO_SESSION=true` permet au backend d’émettre une session HttpOnly signée; la clé n’est jamais stockée dans le navigateur.

> Le projet est un prototype de recherche. Il n'est pas certifié pour prendre des décisions de sécurité ou remplacer les procédures et l'expertise du technicien.

## Architecture

```mermaid
flowchart LR
  UI[Interface web] --> API[FastAPI]
  API --> V[YOLO11 ONNX / PatchCore]
  API --> W[faster-whisper local]
  V --> F[Fusion image voix]
  W --> F
  F --> D[Moteur de décision explicable]
  D --> R[Recherche sémantique RAG]
  R --> PG[(PostgreSQL: documents, passages, embeddings)]
  D --> REP[Rapport brouillon]
  REP --> HUMAN[Revue technicien: valider / rejeter]
  HUMAN --> WO[Brouillon d'ordre de travail]
```

```mermaid
sequenceDiagram
  participant T as Technicien
  participant UI as Interface
  participant API as FastAPI
  participant IA as Vision / Whisper / fusion
  participant RAG as RAG local
  participant DB as PostgreSQL
  T->>UI: image, audio éventuel, équipement
  UI->>API: POST /inspections
  API->>IA: détection, transcription, comparaison
  API->>RAG: requête construite depuis les résultats
  RAG->>DB: passages et embeddings
  RAG-->>API: extraits exacts ou absence de source
  API->>DB: décision et rapport brouillon
  API-->>UI: résultats, incertitudes, citations
  T->>API: validation ou rejet explicite
```

## Composants

- **Vision :** YOLO11 exporté en ONNX pour les défauts de surface; PatchCore pour les écrous métalliques. Les scores bruts et seuils sont conservés, sans les convertir en gravité ou en probabilité calibrée.
- **Voix :** faster-whisper Small en CPU/int8, langue française, segments et mesures Whisper. Le modèle est attendu dans `data/models/whisper/small`; l'inférence ne déclenche pas de téléchargement.
- **Fusion et décision :** règles explicables sur les sources conservées. Les contradictions, absences et incertitudes restent visibles; toute inspection nécessite une revue humaine.
- **RAG :** extraction TXT/Markdown/PDF, découpage avec chevauchement, embeddings multilingues et recherche cosinus locale. Les citations incluent document, page/section et passage exact. Les propositions sont extractives; aucun LLM génératif ne fabrique de procédure.
- **Stockage :** PostgreSQL pour inspections, rapports, revues, ordres de travail et passages. Les vecteurs sont conservés en JSON et comparés en mémoire; adapté à une base documentaire de petite taille, pas à un corpus massif.
- **Interface :** page web servie par FastAPI, sans données de démonstration fictives.

### Recherche documentaire

Le corpus local de démonstration contient deux synthèses de règlements OSHA américains, avec URL et licence documentées dans [`docs/rag-demo/`](docs/rag-demo/). Il ne contient aucune procédure interne ou marocaine et ne vaut pas avis de conformité. Le mini-benchmark et ses limites sont décrits dans le même dossier. Une base neuve commence vide et répond explicitement `aucune_source`. Les fichiers MVTec ne sont pas traités comme des procédures.

Le modèle d'embeddings est `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, exécuté localement; l'encodeur ne se connecte pas à un service de génération. Il était déjà présent sur le poste vérifié. Sur une nouvelle installation, l'API renvoie une erreur explicite sans téléchargement si le modèle manque.

Installation volontaire (une seule fois; les variantes ONNX, TensorFlow et PyTorch `.bin` sont ignorées) :

```powershell
docker compose run --rm --no-deps backend python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', local_dir='/data/models/embeddings/paraphrase-multilingual-MiniLM-L12-v2', ignore_patterns=['*.onnx','*.h5','*.bin','onnx/*','openvino/*'])"
```

Comparaison des options : pgvector imposerait une extension PostgreSQL supplémentaire; Chroma/FAISS ajouteraient un service ou un stockage spécialisé. Pour le petit corpus prévu, des vecteurs JSON dans PostgreSQL évitent ces composants. Si le corpus grandit, migrer vers pgvector et un index ANN sera préférable.

## Lancement

```powershell
Copy-Item .env.example .env
# Remplacer les valeurs d’exemple par des secrets locaux uniques, puis :
docker compose up --build
```

Dans PowerShell, configurer `.env` avec des valeurs locales uniques puis lancer `docker compose up --build`. Ouvrir `http://127.0.0.1:8000/` pour la landing, `http://127.0.0.1:8000/app` pour l’application, ou `http://127.0.0.1:8000/docs` pour OpenAPI. Les profils optionnels s’activent avec `docker compose --profile observability up --build` ou `docker compose --profile mlops run --rm mlops ...`. `Ctrl+C` arrête le premier plan; `docker compose down` arrête les services sans supprimer les volumes.

Le backend attend les poids déjà présents dans le dépôt monté : `data/best.onnx` (YOLO11) et les artefacts PatchCore configurés dans `docker-compose.yml`. Whisper et le modèle d'embeddings résident sous `data/models/`. La construction Docker installe les dépendances, elle ne télécharge aucun poids IA.

### Configuration

| Variable | Valeur par défaut | Usage |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./dev.db` hors Compose | Connexion SQLAlchemy; Compose charge `.env` |
| `MODEL_PATH` | `/data/best.onnx` | Modèle YOLO ONNX |
| `WHISPER_MODEL` | `small` | Nom logique du bundle vocal local |
| `WHISPER_DIR` | `/data/models/whisper` | Répertoire Whisper persistant |
| `WHISPER_DEVICE` | `cpu` | Exécution locale CPU |
| `WHISPER_COMPUTE_TYPE` | `int8` | Quantification CPU |
| `EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Encodeur sémantique |
| `EMBEDDING_DIR` | `/data/models/embeddings` | Répertoire du modèle d'embeddings |
| `EMBEDDING_DEVICE` | `cpu` | Exécution locale CPU |

Les fichiers audio acceptés sont WAV, MP3, M4A/MP4, FLAC, OGG, OPUS, WebM et AAC. Taille maximale : 25 Mio. Images : 20 Mio. Documents : 20 Mio, PDF/TXT/Markdown.

## API principale

| Méthode | Route | Fonction |
|---|---|---|
| GET | `/health` | Santé |
| POST | `/inspections` | Image + audio facultatif, analyse, décision et rapport brouillon |
| GET | `/inspections/{id}` | Résultats stockés |
| GET | `/inspections/{id}/decision` | Décision structurée |
| GET | `/inspections/{id}/report` | Rapport et revue |
| POST | `/inspections/{id}/validate` | Validation technicien existante |
| POST | `/inspections/{id}/reject` | Rejet et commentaire |
| POST | `/inspections/{id}/work-orders` | Création contrôlée d'un brouillon lié au rapport |
| GET | `/inspections/{id}/work-orders` | Ordres associés |
| GET | `/reports`, `/reports/{id}` | Consultation des rapports |
| POST | `/reports/{id}/review` | Validation/rejet explicite |
| POST | `/transcriptions` | Transcription audio seule |
| POST | `/documents` | Import, extraction, vectorisation locale |
| GET | `/documents` | Documents importés |
| POST | `/documents/search` | Recherche sémantique et citations |

Un ordre de travail ne peut être créé qu'en brouillon lorsqu'une anomalie est observée. Aucun endpoint ne le finalise automatiquement. Les revues du rapport gardent le statut, le technicien, l'horodatage et le commentaire.

## Tests

```powershell
docker compose exec backend python -m pytest -q
```

Les tests unitaires et API utilisent des mocks pour les modèles IA et le modèle d'embeddings. Ils vérifient extraction simulée, stockage, citations, erreurs, décisions et statuts. La transcription Whisper réelle et l'import/recherche avec embeddings réels ont également été exercés séparément; pour cette dernière, l'unique fixture était étiquetée fictive, gardée en SQLite mémoire et n'a pas été conservée. Aucun manuel industriel réel n'est disponible pour valider la pertinence métier.

Vérification locale du 22/12/2026 : **130 tests pytest réussis** dans le backend; Playwright a validé deux scénarios et ignoré le scénario voix faute de WAV cible valide. Les rapports finaux de modèles, MLOps, DVC et Evidently sont consignés dans [le rapport final de conformité](docs/RAPPORT_FINAL_CONFORMITE.md); l’exécution distante GitHub n’est pas vérifiée.

Les scénarios Playwright utilisent une instance séparée sur le port 8001 et une base SQLite temporaire afin de ne pas écrire dans PostgreSQL. Commandes :

```powershell
docker compose -p vistarae2e -f docker-compose.e2e.yml up -d backend
npm run test:e2e
docker compose -p vistarae2e -f docker-compose.e2e.yml down
```

## Démonstration reproductible

1. Démarrer avec `docker compose up --build`.
2. Ouvrir l'interface et fournir une image réelle disponible dans `data/yolo/images/val/` ou une nouvelle image de test autorisée.
3. Ajouter un audio réel du technicien si disponible. Un échantillon du corpus spontané peut vérifier le chemin audio, mais ne représente pas une observation industrielle.
4. Vérifier détection, segments vocaux, fusion, incertitudes, décision et rapport brouillon.
5. Rechercher une question de protection machine dans le corpus public de démonstration; ouvrir le passage cité et le lien OSHA. Sur une base neuve, importer les deux documents depuis [`docs/rag-demo/README.md`](docs/rag-demo/README.md).
6. Valider ou rejeter le rapport en renseignant le technicien; créer éventuellement un ordre de travail brouillon.

## Limites connues et suite

- Aucun manuel/procédure industrielle ne se trouve actuellement dans le projet.
- Le modèle d'embeddings local doit être installé séparément avant l'indexation; l'application démarre correctement sans lui.
- PDF scannés sans couche texte ne sont pas OCRisés.
- La recherche cosinus parcourt les passages; un corpus volumineux appelle pgvector/ANN.
- La proposition RAG est extractive et ne constitue pas un diagnostic.
- Les contrôles de gravité, certification industrielle, comptes individuels et autorisations multi-utilisateur ne sont pas implémentés. Une clé API locale protège les routes de données.
- Le WER mesuré sur 30 extraits Common Voice généralistes ne remplace pas une évaluation des commandes industrielles; les audios cibles attendus ne sont pas disponibles.
- `/metrics` publie des compteurs HTTP et IA ainsi que des histogrammes d'inférence et d'étapes; le profil Compose `observability` fournit Prometheus et Grafana. Les métriques IA redémarrent à zéro avec le backend et ne deviennent visibles qu'après trafic. Voir [l'observabilité](docs/OBSERVABILITE.md) et le [rapport final observabilité/RAG](docs/RAPPORT_FINAL_OBSERVABILITE_RAG.md) pour les limites et preuves live.
- MLflow, DVC, Evidently et Pandera sont disponibles via les dépendances qualité et l’image isolée du profil `mlops`; ils ne sont pas ajoutés à l’image runtime.

## Résultats mesurés et documentation

| Mesure réelle disponible | Résultat | Limite |
|---|---:|---|
| Tests API/unitaires | 127/127 | Suite backend complète relancée le 22/12/2026 |
| Voix, WER Common Voice FR | 18,01 % sans lexique; 18,30 % avec | 30 extraits, 672 mots; le lexique n’améliore pas le WER |
| Règles / Ollama sur phrases générales | 30/30 inconnues; 27/30 inconnues (90 %) | Rejet négatif uniquement, pas de rappel positif |
| NEU-DET validation, YOLO11 | 42 images, 7 par classe; 274,09 ms moyenne, 226,59 ms médiane | Inspections réellement persistées avec provenance `demo`; PatchCore non lancé car ses artefacts locaux ciblent `metal_nut` |
| Camera virtuelle Playwright | 121 s; 130 frames; moyenne 446,05 ms; P95 718,15 ms | Mesure variable; deux relances ont depasse le seuil, un lancement isole a passe |
| YOLO sur un exemple MVTec | 3 boîtes | Exemple, aucune précision inférée |
| PatchCore sur un exemple MVTec | Score brut 4,1387 sous le seuil configuré | Exemple, pas une mesure de performance |
| Micro physique, mAP, FPS webcam, ONNX INT8 | Non mesurés | Données/protocole/exécution absents; test WAV virtuel ignoré |

- Rapport complet : [`docs/RAPPORT_PROJET.md`](docs/RAPPORT_PROJET.md)
- Rapport de finalisation et vérifications récentes : [`docs/RAPPORT_FINAL_FINALISATION.md`](docs/RAPPORT_FINAL_FINALISATION.md)
- Guide de soutenance : [`docs/GUIDE_SOUTENANCE.md`](docs/GUIDE_SOUTENANCE.md)
- Kit Power BI : [`docs/powerbi/`](docs/powerbi/) et [`docs/POWER_BI.md`](docs/POWER_BI.md)
- Journal de finalisation : [`docs/JOURNAL_FINAL.md`](docs/JOURNAL_FINAL.md)
- Captures de l’interface et métriques Playwright : [`docs/screenshots/`](docs/screenshots/), dont les vues de page, les logos et le flux caméra virtuel.
- Résultats mesurés du lot vocal Common Voice et état honnête des outils MLOps : [`docs/JOURNAL_FINAL.md`](docs/JOURNAL_FINAL.md).
- Résultats YOLO11 sur 42 images NEU-DET et provenance des inspections : [métriques](docs/screenshots/neu-det-metrics.json) et détails dans le journal final.
- Licences des bibliothèques frontend vendored et état de l’audit npm : [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md).

## Auteur

**Islame OUHEMMOU** · EMSI · Big Data et IA · Groupe G3<br>
Cours : « Développement et déploiement d’applications intelligentes » · M. El Bakkali
