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

La proposition courante est extractive et générique; les passages renvoyés correspondent textuellement aux chunks indexés et peuvent être ouverts via leur référence. Le parcours navigateur a ouvert un passage et vérifié le lien cliquable vers OSHA. Aucune réponse générative Ollama n’a été évaluée en fidélité; toute affirmation future doit être contrôlée contre le passage cité. Aucune réponse ne doit transformer cette synthèse américaine en procédure locale.
