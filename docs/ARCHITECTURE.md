# Architecture réellement déployée et extension

```mermaid
flowchart LR
  Browser[Interface navigateur<br/>inspection / caméra] -->|HTTP image/audio| API[FastAPI]
  Browser -->|WebSocket JPEG borné| API
  API --> YOLO[YOLO11 ONNX CPU]
  API --> PC[PatchCore<br/>sur inspection capturée]
  API --> WH[ faster-whisper local ]
  API --> FU[Fusion et décision]
  API --> RAG[Embeddings locaux + recherche]
  API -->|optionnel, local uniquement| Ollama[Ollama hôte]
  API --> PG[(PostgreSQL<br/>inspections, rapports, événements)]
  API --> Redis[(Redis<br/>service disponible, pas de flux Celery actif)]
  PG --> BI[Vues bi_fact_*]
  BI --> PBI[Power BI Desktop<br/>préparé, connexion à valider]
```

## Pipeline analytique

```mermaid
flowchart LR
  U[Image/audio reçus] --> V[Validation type/taille]
  V --> I[YOLO ou PatchCore]
  V --> W[Whisper si audio]
  I --> F[Fusion]
  W --> F
  F --> D[Décision prudente]
  D --> R[RAG local, passages cités]
  R --> P[Rapport brouillon]
  P --> H[Validation humaine]
  I --> E[(Événements horodatés)]
  W --> E
  F --> E
  R --> E
  H --> E
  P --> DB[(PostgreSQL)]
  E --> DB
  DB --> A[Vues BI et API analytics]
```

## Analyse multimodale

```mermaid
flowchart TB
  IMG[Image] --> ROUTE{Type de pièce}
  ROUTE -->|Surface acier| YOLO[YOLO11 ONNX: classe, boîte, score brut]
  ROUTE -->|Écrou| PATCH[PatchCore: score et carte d'anomalie]
  AUD[Audio français facultatif] --> WH[Faster-Whisper: texte, segments, incertitudes]
  YOLO --> FUS[Fusion: rapprochement sans arbitrage automatique]
  PATCH --> FUS
  WH --> FUS
  FUS --> DEC[Décision: faits, contradiction, inconnues]
  DEC --> HUMAN[Revue obligatoire du technicien]
```

## Recherche documentaire

```mermaid
flowchart LR
  DOC[PDF/TXT/Markdown authentique] --> EX[Extraction et découpage]
  EX --> EMB[Embedding local]
  EMB --> STORE[(Document + chunks + version + vecteur)]
  Q[Question + contexte inspection] --> EMBQ[Embedding requête]
  EMBQ --> SEARCH[Similarité sur documents actifs]
  STORE --> SEARCH
  SEARCH -->|aucune source| NOS[Retour explicite, pas de génération]
  SEARCH -->|passages retrouvés| OLL[Ollama local optionnel]
  OLL --> CHECK[Contrôle des références D1..Dn]
  CHECK --> ANSWER[Réponse avec sources à vérifier]
```

Le contrôle syntaxique rejette les références inconnues et les réponses non citées. Il ne constitue pas une preuve mathématique de fidélité sémantique du LLM ; la revue technicien reste nécessaire.

## Séquence d’une inspection

```mermaid
sequenceDiagram
  actor T as Technicien
  participant UI as Navigateur
  participant API as FastAPI
  participant IA as YOLO/PatchCore/Whisper
  participant RAG as Recherche locale
  participant DB as PostgreSQL
  T->>UI: Envoie image et audio facultatif
  UI->>API: POST /inspections
  API->>IA: Inférences locales
  IA-->>API: Détections et transcription
  API->>RAG: Requête construite depuis les observations
  RAG-->>API: Passages cités ou aucun résultat
  API->>DB: Inspection, événements et rapport brouillon
  API-->>UI: Décision, incertitudes, sources, report_id
  T->>UI: Valide ou rejette le brouillon
  UI->>API: POST /reports/{id}/review
  API->>DB: Statut et événement de revue
```

## Validation humaine

```mermaid
stateDiagram-v2
  [*] --> Pending: Inspection créée
  Pending --> Draft: Rapport préparé
  Draft --> Validated: Technicien valide
  Draft --> Rejected: Technicien rejette
  Validated --> [*]
  Rejected --> [*]
```

La validation ne déclenche aucune maintenance automatique. L’identité actuellement saisie par l’interface n’est pas authentifiée par un système de comptes.

## Déploiement local

```mermaid
flowchart TB
  subgraph DockerCompose[Docker Compose]
    API[Backend FastAPI · port hôte 127.0.0.1:8000]
    DB[(PostgreSQL · port hôte 127.0.0.1:5432 · volume pgdata)]
    REDIS[(Redis · réseau Compose uniquement)]
    API --> DB
    API --> REDIS
    WEIGHTS[Bind mounts poids et data] --> API
  end
  BROWSER[Navigateur localhost] --> API
  OLLAMA[Ollama installé sur l’hôte, optionnel] <--> API
  PBI[Power BI Desktop sur l’hôte, à valider] --> DB
```

## Modèle relationnel

```mermaid
erDiagram
  INSPECTIONS ||--o{ REPORTS : produit
  INSPECTIONS ||--o| INSPECTION_CONTEXTS : equipement
  INSPECTIONS ||--o{ PROCESSING_EVENTS : trace
  INSPECTIONS ||--o{ ALERTS : declenche
  REPORTS ||--o{ WORK_ORDERS : prepare
  REPORTS ||--o| REPORT_REVIEWS : revue
  WORK_ORDERS ||--o| WORK_ORDER_REVIEWS : revue
  RAG_DOCUMENTS ||--o{ RAG_DOCUMENT_CHUNKS : decoupe
```

Le canal live n'accumule pas de file côté application : le navigateur n'envoie une frame suivante qu'après le résultat de la précédente. Le serveur refuse les frames au-dessus de 2 Mio, limite la fréquence demandée à 5 FPS, et protège l'inférence ONNX par un verrou global. Les frames live ne deviennent pas automatiquement des inspections persistées ; la capture explicite les soumet au même endpoint `/inspections` que le parcours image classique.

Les analyses YOLO des frames live sont comptées et les statistiques de session sont inscrites dans `processing_events` à la fermeture du WebSocket. Les étapes d'une inspection enregistrée sont associées à un `correlation_id` et consultables par `/inspections/{id}/events`.

Le RAG actuel est extractif. Ollama est interrogé seulement si des passages pertinents ont été retrouvés ; l'API ne télécharge pas de modèle et refuse les hôtes externes. Lors de la vérification du 16 décembre 2026, `/system/status` a déclaré Ollama opérationnel et listé les modèles locaux `qwen2.5:7b`, `qwen2.5vl:3b`, `gemma3:1b` et `qwen2.5:3b`. La génération n'a pas été évaluée sur un corpus public dans cette finalisation.
