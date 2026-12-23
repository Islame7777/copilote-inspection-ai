# Grille de revue humaine du RAG

Ce formulaire est un protocole, pas un résultat de revue. Aucun score de fidélité n’est publié tant qu’un évaluateur n’a pas rempli les champs.

Pour chaque réponse générée, évaluer chaque phrase factuelle séparément :

| Champ | Valeurs / consigne |
|---|---|
| `question_id` | Identifiant de la question reproductible |
| `sentence_id` | Phrase factuelle examinée |
| `citation_ref` | `[D#]` ou `[I#]` visible dans la réponse |
| `citation_exists` | Oui / Non : la référence est-elle fournie dans les sources ? |
| `citation_relevant` | 0 = sans rapport, 1 = partiellement pertinent, 2 = pertinent |
| `entailment` | 0 = contredit/non soutenu, 1 = partiellement soutenu, 2 = directement soutenu |
| `unsupported_detail` | Oui / Non : seuil, étape ou fait absent de la source ? |
| `scope_warning` | Oui / Non : le texte indique-t-il clairement les limites d’applicabilité ? |
| `reviewer_note` | Justification brève, sans ajouter une procédure au corpus |

Rapporter le nombre de phrases évaluées, le nombre d’évaluateurs, les désaccords et les scores par critère. Ne pas agréger ces valeurs en une mesure de faithfulness sans annoncer le barème et l’accord inter-évaluateurs. Un passage interne non normatif ne justifie pas un seuil d’acceptation, une action corrective obligatoire ou une consigne de sécurité.
