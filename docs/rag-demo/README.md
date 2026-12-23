# Corpus RAG public de démonstration

Ces deux synthèses françaises sont des documents de démonstration préparés par le projet à partir de textes réglementaires OSHA des États-Unis. Elles sont paraphrasées, référencées et indexées localement; elles ne sont ni des procédures internes ni un avis de conformité. Elles ne doivent pas être appliquées comme droit marocain ou comme consignes de sécurité d’une machine particulière.

| Fichier | Source primaire | Licence / réutilisation |
|---|---|---|
| `osha-1910-212-machine-guarding.md` | [OSHA, 29 CFR 1910.212](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.212) | Texte réglementaire fédéral des États-Unis, domaine public. OSHA confirme que ses règles peuvent être reproduites; crédit de source demandé. [Politique DOL](https://beta.dol.gov/about/notices/website-content-and-publication-practices) |
| `osha-1910-147-hazardous-energy.md` | [OSHA, 29 CFR 1910.147](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.147) | Texte réglementaire fédéral des États-Unis, domaine public. OSHA confirme que ses règles peuvent être reproduites; crédit de source demandé. [Politique DOL](https://beta.dol.gov/about/notices/website-content-and-publication-practices) |

Consultation des sources : 16 décembre 2026. Les notes de synthèse de ce dépôt sont diffusées sous CC0-1.0; cette déclaration ne modifie pas le statut juridique des sources citées. Aucun logo ni média tiers n’est inclus. Le corpus n’implique ni affiliation ni approbation par OSHA ou le Department of Labor.

## Import local

L’encodeur `paraphrase-multilingual-MiniLM-L12-v2` est déjà installé sous `/data/models/embeddings` dans l’environnement vérifié. Importer les deux fichiers depuis la racine du dépôt avec PowerShell :

```powershell
curl.exe -sS --fail-with-body -F "file=@docs/rag-demo/osha-1910-212-machine-guarding.md;type=text/markdown" -F "version=demo-public-2026-12-16" http://127.0.0.1:8000/documents
curl.exe -sS --fail-with-body -F "file=@docs/rag-demo/osha-1910-147-hazardous-energy.md;type=text/markdown" -F "version=demo-public-2026-12-16" http://127.0.0.1:8000/documents
```

Les passages conservent leurs URL et leur provenance dans le texte indexé. Les références API incluent des routes `/documents/{id}/chunks/{id}` consultables dans l’interface.

## Mini-benchmark de pertinence

Exécuter `POST /documents/search` sur les questions du tableau et contrôler les références et les passages. La réponse doit rester prudente et renvoyer les passages, non une procédure machine complète. Benchmark effectué le 16 décembre 2026 avec l’encodeur multilingue local et deux documents actifs : source attendue en première position pour **4/4 questions**. Les scores cosinus du premier résultat étaient respectivement 0,7632; 0,7529; 0,5174; 0,6205. L’échantillon de quatre requêtes est petit et ne constitue pas une évaluation générale de pertinence.

| Question | Source attendue | Critère |
|---|---|---|
| Quels dangers la règle OSHA 1910.212 cite-t-elle pour les machines ? | `osha-1910-212-machine-guarding.md` | Top 1 attendu; les points d’opération, points de pincement, pièces tournantes et projections doivent être retrouvés. |
| Les outils manuels remplacent-ils un protecteur au point d’opération ? | `osha-1910-212-machine-guarding.md` | Top 1 attendu; la synthèse doit indiquer que non. |
| Quel est le périmètre général de 1910.147 pendant la maintenance ? | `osha-1910-147-hazardous-energy.md` | Top 1 attendu; démarrage inattendu et énergie stockée doivent être retrouvés. |
| Qui applique le verrouillage et qui doit être averti ? | `osha-1910-147-hazardous-energy.md` | Top 1; passage sur les employés autorisés et la notification des employés concernés. |

La proposition courante est extractive et générique; les passages renvoyés correspondent aux chunks indexés. La recherche évalue le document attendu dans le top 3 et une ancre lexicale du top passage. Ces contrôles ne démontrent pas qu'une réponse générée est sémantiquement fidèle.

## Corpus acier et ingestion

`data/documents/rag/Guide_RAG_detection_defauts_acier.pdf` n'est pas automatiquement indexé au démarrage. L'import est manuel via l'API d'ingestion (PDF accepté). Il a été ajouté à l'instance locale comme document 7, version `guide_rag_non_normatif_non_procedure_2026-12-22`, avec 10 chunks. Le document est une synthèse de littérature; il n'est ni une procédure de maintenance, ni une norme d'acceptation, ni une consigne de sécurité. Cette qualification est renvoyée dans les métadonnées RAG.

L'import utilise SHA-256 pour éviter les doublons, garde la localisation PDF/page quand elle est disponible et découpe le texte en blocs de 1 200 caractères avec chevauchement de 180. L'index est persistant en base; les fichiers à indexer ne sont pas chargés automatiquement depuis ce chemin.

## Évaluation reproductible du 22 décembre 2026

La sortie détaillée est `evaluation-2026-12-22-observability-rag.json`. Elle représente une exécution locale réelle antérieure au dernier ajustement du script d'évaluation. Le corpus déclaré dans ce résultat ne mentionne pas encore le guide acier; le résultat ne doit donc pas être présenté comme mesure complète du corpus actuel. Docker Desktop n'étant pas accessible lors de la dernière vérification, le benchmark n'a pas pu être relancé après les changements.

Valeurs de cette exécution (20 questions principales, 6 ambiguës et 3 hors périmètre) : recall@3 1,00; source attendue en première position 0,95; MRR 0,975; précision documentaire@3 0,70; présence d'un fait pré-déclaré dans le passage top 1 0,65; champs de citation document+chunk 1,00. Les trois questions hors périmètre ont été refusées (1,00). Pour les six questions ambiguës, deux ont retrouvé le guide acier et quatre n'ont renvoyé aucune source (4/6, soit 0,667); ce taux est un taux d'absence de source, pas une mesure de fidélité. La précision documentaire considère tout résultat du document attendu comme pertinent, même si le passage peut être peu pertinent.

La fidélité sémantique automatique est `null` et n'a pas été notée par un évaluateur humain. Le contrôle de citations est une garde lexicale (termes communs, identifiant de source connu et présence d'une citation par phrase), pas un test d'implication sémantique. Ne pas en déduire une fidélité réelle.

Pour rejouer avec l'API locale et une clé non imprimée dans le terminal : définir `API_KEY` dans l'environnement, puis exécuter `python scripts/evaluate_rag.py`. Le rapport écrit dans `docs/rag-demo/`; ne pas publier la clé dans une commande, un journal ou un artefact.
