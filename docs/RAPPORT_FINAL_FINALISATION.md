# Rapport final de finalisation — Vision Industria

Date des vérifications : 22 décembre 2026. Les commandes ont été exécutées sur la branche `main`. Aucun commit ni push n’a été effectué.

**Complément du 22 décembre 2026 :** les métriques IA, règles Prometheus et garde de citations RAG décrites dans ce rapport ont été complétées ensuite. Le résultat le plus récent et ses limites d'exécution sont dans [RAPPORT_FINAL_OBSERVABILITE_RAG.md](RAPPORT_FINAL_OBSERVABILITE_RAG.md). Les affirmations de ce document selon lesquelles les séries IA n'étaient pas présentes décrivent l'état au moment de sa vérification initiale.

## Résultats confirmés

| Domaine | Résultat | Portée de la preuve |
|---|---|---|
| Tests backend | **130 réussis**, 0 échec | Suite locale finale du backend, après les ajouts d’observabilité |
| Parcours navigateur | **2 réussis, 1 ignoré** | Playwright sur l’instance E2E isolée; le scénario voix est ignoré faute de WAV adapté |
| Authentification API | Contrôlée | `/health` reste public; route de données sans clé renvoie 401 et avec la clé locale renvoie 200; OpenAPI décrit `X-API-Key` |
| PostgreSQL existant | Migration `20261215_0005`, **74 inspections** | Vérifié avant et après reconstruction; réparties en 70 `pending`, 4 `validated`; provenances `demo` 42, `non_verifiee` 22, `test` 10 |
| Qualité des données | **74 lignes valides, 0 conflit** | Contrat Pandera exécuté en lecture seule sur l’export de l’API |
| YOLO ONNX | Détection d’une classe `crazing` sur un exemple | Inférence CPU réelle sur `crazing_108.jpg`, environ 2,386 s à froid; ce n’est pas une mesure mAP |
| PatchCore | Exemple classé normal, score 4,1387 sous le seuil 4,3461 | Inférence CPU réelle sur un exemple `metal_nut`; sortie temporaire sous `/tmp`, pas de modification des données |
| RAG | 20 questions sur les deux documents OSHA déjà présents : recall@3 **1,00**, source attendue top 1 **0,95**, MRR **0,975**, citation top 1 valide **1,00** | Mesure locale; le proxy lexical de présence du fait attendu vaut 0,65 et n’est pas une évaluation de fidélité sémantique |
| MLOps | Deux versions MLflow du ONNX existant; v2 porte les métriques YOLO, promotion puis rollback vers champion v1 | Source `/data/best.onnx`, empreinte SHA-256, manifeste et compatibilité ONNX Runtime consignés dans le suivi local; aucun poids copié dans MLflow |
| DVC | Stages YOLO et Evidently reproduits; datasets, poids et rapports versionnés | Remote local sous `.dvc/storage/`; `dvc status -c` confirme la synchronisation |
| Observabilité | Prometheus cible backend **up**; Grafana santé **ok**, deux dashboards visibles | Services locaux du profil `observability`, ports liés à `127.0.0.1` |

## Mesures et limites

Le parcours caméra Playwright précédemment mesuré a duré environ 121 secondes et produit 130 frames. La dispersion des latences reste dépendante du poste. La webcam et le microphone physiques n’ont pas été testés dans cette passe. Le WER Common Voice de 18,01 % sans lexique et 18,30 % avec lexique est une mesure antérieure sur 30 extraits généralistes; elle ne mesure pas la transcription de consignes industrielles.

Le benchmark RAG est écrit à la main à partir de deux synthèses réglementaires OSHA américaines. Les questions hors périmètre contrôlées (vitesse de presse, couple d’un boulon M12, conformité marocaine) ont toutes les trois été refusées. Le reranking lexical et le filtre d’ancrage n’établissent pas la fidélité d’une réponse générée; aucune telle fidélité n’est revendiquée.

Evidently a produit une comparaison rétrospective de 4 inspections de référence et 18 courantes, toutes `non_verifiee`; aucun label fiable ne permet d’en tirer une mesure de qualité. L’API utilise une clé partagée locale; elle ne fournit ni comptes, ni rôles, ni identité d’auteur vérifiée. Le PBIX Power BI n’a pas été modifié ou généré; son assemblage reste manuel.

## Démarrage local

- `docker compose up --build` démarre le backend, PostgreSQL et Redis. En local, ouvrir `/login` et saisir la clé API déjà présente dans `.env`.
- `docker compose --profile observability up -d prometheus grafana` démarre Prometheus (`127.0.0.1:9090`) et Grafana (`127.0.0.1:3000`). Le mot de passe admin est dans `.env`.
- Les tâches MLflow/DVC s’exécutent via le profil `mlops`; le tracking MLflow est sous `.mlflow/` et le remote DVC local est `.dvc/storage/`, tous deux ignorés par Git.
- Le CLI MLflow prend en charge `register`, `promote` et `rollback --version N`; le retour arrière vérifie le fichier ONNX puis assigne l’alias choisi à la version explicitement demandée.
- L’environnement Postman est un modèle local sans secret. Renseigner la variable `api_key` dans l’application Postman.

## État de travail

Les volumes PostgreSQL préexistants ont été conservés; aucune commande de suppression de volume ou de réinitialisation de base n’a été lancée. Les fichiers de données, modèles et PBIX n’ont pas été modifiés. Les fichiers de secret `.env` et `ops/prometheus/api_key` sont ignorés par Git. Les modifications restent locales et non validées.

## Addendum de conformité — 22 décembre 2026

Cet addendum remplace les résultats antérieurs ci-dessus. La suite backend finale compte **130 tests réussis**; Playwright reste à deux scénarios réussis et un scénario voix ignoré. Les évaluations locales sont dans `reports/evaluations/` : YOLO mAP50 0,7395 sur 360 images; PatchCore AUROC image 0,9457 sur 115 images; WER Common Voice sur 30 clips 18,01 % sans lexique et 18,30 % avec lexique. Ces résultats ne prouvent pas une performance terrain.

MLflow contient deux versions du même ONNX : v2 associée aux métriques YOLO et au digest DVC, promotion vérifiée puis rollback vers champion v1. DVC suit les données YOLO, Common Voice, poids ONNX/PatchCore et rapports; le remote local est synchronisé. Les stages YOLO et Evidently ont été reproduits via `dvc repro`. Evidently a produit une comparaison rétrospective 4/18 sans vérité terrain. Grafana expose deux dashboards; Prometheus collecte les compteurs HTTP, tandis que les séries IA n’étaient pas encore présentes en service.

Voir [RAPPORT_FINAL_CONFORMITE.md](RAPPORT_FINAL_CONFORMITE.md) pour les preuves, statuts et limites. Le workflow GitHub distant demeure non vérifié.
