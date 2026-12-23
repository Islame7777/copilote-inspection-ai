# Guide de soutenance

**Auteur : Islame OUHEMMOU** · EMSI, Big Data et IA, groupe G3<br>
Cours « Développement et déploiement d’applications intelligentes » · M. El Bakkali

## Présentation

Vistara Industria est un prototype local d’assistance à l’inspection industrielle. Il combine détection visuelle, notes vocales et historique, tout en laissant la décision au technicien. La landing `/` mène au copilote `/app`. Quand une clé API est configurée, elle protège les routes de données; le navigateur utilise une session locale HttpOnly lorsqu’elle est activée. `/health` est public.

## Démonstration en cinq minutes

1. **0:00–0:40** — Présenter le problème et rappeler que l’application assiste l’inspection sans remplacer le technicien.
2. **0:40–1:30** — Ouvrir le tableau de bord; montrer les volumes persistés avec leur provenance et les limites des KPI.
3. **1:30–2:30** — Créer une inspection avec une image de validation disponible; expliquer la classe, le score brut et la boîte.
4. **2:30–3:20** — Ouvrir le détail, montrer les événements et enregistrer une correction humaine si le scénario préparé comporte une image appropriée.
5. **3:20–4:10** — Rechercher dans les deux documents OSHA de démonstration, ouvrir la référence locale puis le lien primaire. Expliquer que ce corpus américain ne s’applique pas comme procédure locale et que l’absence de source déclenche un refus.
6. **4:10–5:00** — Présenter les mesures historiques (130 tests pytest; 2 scénarios E2E réussis et 1 scénario voix ignoré; benchmark RAG de 20 questions), puis distinguer les 51 tests ciblés d'observabilité/RAG passés et les contrôles live bloqués dans la dernière passe. Montrer l’analytics filtrable et les inspections NEU-DET marquées. Les vues Power BI sont un kit à assembler, pas un PBIX vérifié.
   Les preuves MLflow, DVC, Evidently, modèles et leur portée sont détaillées dans le [rapport final de conformité](RAPPORT_FINAL_CONFORMITE.md).

## Plan de secours

- Le flux caméra a été vérifié avec le périphérique virtuel Chromium `fake_device_0`, pas une webcam physique. Si la caméra ou le microphone échoue le jour J, utiliser une image locale autorisée et le dire explicitement; ne pas prétendre avoir mesuré le FPS webcam.
- Si un modèle ou son poids manque, montrer `/system/status` et expliquer la dépendance locale; ne pas télécharger un poids en direct.
- Si Ollama ou les documents manquent, démontrer le refus explicite sans source; la base d’une nouvelle installation est vide.
- Si PostgreSQL est indisponible, montrer les captures/API préparées seulement si elles ont été prises sur une exécution réelle et datée; ne pas simuler des chiffres.
- Si le WAV cible n’est pas fourni, préciser que le scénario du micro virtuel est ignoré. Le microphone physique n’a pas encore été testé.

## Choix techniques

| Choix | Justification vérifiable |
|---|---|
| FastAPI | API Python pour relier l’interface aux modèles et à la persistance. |
| YOLO ONNX | Exécution locale du détecteur de défauts, sans appel cloud. |
| PatchCore | Chemin séparé d’anomalie pour le cas `metal_nut`. |
| faster-whisper | Transcription locale, sous réserve du modèle installé. |
| PostgreSQL + Alembic | Persistance relationnelle et évolution additive du schéma. |
| HTML/CSS/JavaScript | Interface web servie par l’API, sans build frontend obligatoire. |
| Règles explicables | Les commandes lexicales sont lisibles; elles ne sont pas présentées comme un classifieur calibré. |
| Power BI | Outil de restitution demandé; le rapport reste à assembler manuellement dans Desktop. |

## Questions probables du jury

1. **Quel problème résout le projet ?** — Il rassemble analyse visuelle, note vocale et historique d’inspection dans un prototype d’assistance.
2. **Est-ce un système autonome de décision ?** — Non. La décision est une aide et demande une validation humaine.
3. **Quelles classes YOLO sont présentes ?** — Crazing, inclusion, patches, pitted_surface, rolled-in_scale et scratches, selon le modèle configuré.
4. **Une fissure est-elle détectée ?** — « Fissure » n’est pas une classe YOLO actuelle; la rapprocher de crazing serait approximatif et doit être vérifié visuellement.
5. **Le score est-il une probabilité ?** — Non, c’est un score brut non calibré.
6. **Quelle est la précision ?** — Aucune mesure complète de précision/mAP n’est fournie par cette version.
7. **Pourquoi PatchCore ?** — Pour détecter une anomalie sur le cas de pièce documenté; les poids locaux sont nécessaires.
8. **Pourquoi ONNX ?** — Pour exécuter le modèle localement via ONNX Runtime; le benchmark int8 demandé reste à faire.
9. **Comment fonctionne la voix ?** — WebM navigateur peut être transmis et traité par faster-whisper si son bundle local est présent.
10. **Le WER est-il connu ?** — Sur 30 extraits Common Voice français : 18,01 % sans lexique (121/672 mots erronés) et 18,30 % avec lexique (123/672). Le corpus est généraliste; ce test ne mesure pas les commandes positives industrielles.
11. **Qu’est-ce que la fusion ?** — Des règles combinent les sorties disponibles tout en conservant les incertitudes et contradictions.
12. **Le système invente-t-il une procédure RAG ?** — La recherche est extractive. Le corpus contient deux synthèses OSHA américaines et un guide acier importé manuellement, signalé comme non normatif et non procédural. Ces textes ne définissent pas une procédure locale. L'absence de source est signalée, et aucune fidélité sémantique générative n'est revendiquée.
13. **Où sont les données ?** — Les inspections sont persistées dans la base configurée; les médias locaux résident sous les chemins montés.
14. **Comment le schéma évolue-t-il ?** — Avec des migrations Alembic additives.
15. **Les corrections réentraînent-elles le modèle ?** — Non. Elles sont mises en file de revue; aucun apprentissage automatique ne démarre.
16. **Quelles métriques existent ?** — Le backend définit compteurs et histogrammes HTTP/IA, dont YOLO, PatchCore, Whisper, RAG, étapes pipeline et dépendances. Les métriques applicatives sont en mémoire et exigent du trafic; les séries live après les derniers changements restent à vérifier.
17. **Grafana est-il prêt ?** — Deux dashboards sont provisionnés. Le dashboard IA comporte 12 panneaux; la validation JSON a réussi, mais le provisioning live et les données de panneaux après les changements ne sont pas confirmés.
18. **Y a-t-il une authentification ?** — Une clé API protège les routes. Le parcours navigateur local peut utiliser un cookie signé, HttpOnly, SameSite Strict et limité à huit heures. Il ne fournit pas de comptes, rôles ni identité individuelle; noms de techniciens et provenances restent déclaratifs.
19. **Pourquoi Prefect n’est-il pas utilisé ?** — Le pipeline actuel est directement déclenché par l’API et aucun besoin d’orchestration planifiée n’a été établi.
20. **Quels tests sont passés ?** — La suite backend a 130 tests réussis. Playwright a validé deux scénarios; le scénario voix a été ignoré faute de WAV de référence adapté.
21. **La caméra a-t-elle été testée deux minutes ?** — Oui, caméra virtuelle Chromium pendant 121 secondes. La dernière mesure était 130 frames d’inférence, moyenne 446,05 ms, P95 718,15 ms et 38 frames abandonnées; le résultat varie selon l’exécution. Un essai physique reste à faire.
22. **Quelles performances sont mesurées ?** — Une mesure virtuelle est documentée, non une garantie de performance webcam ou industrielle. Sur 42 images NEU-DET, l’inférence YOLO11 a mesuré 274,09 ms en moyenne et 226,59 ms en médiane; PatchCore n’a pas été exécuté sur ce jeu, car ses artefacts locaux ciblent `metal_nut`.
23. **Power BI est-il connecté ?** — Non. Le kit et les vues sont préparés; le PBIX doit être assemblé manuellement.
24. **La CI est-elle validée ?** — Le workflow est présent, mais son exécution sur GitHub n’a pas été vérifiée.
25. **Quelles sont les limites majeures ?** — Validation terrain, corpus public très petit et américain, absence de comptes/roles, mesures modèle limitées et absence de cohorte étiquetée pour évaluer la dérive.

## Mes notes personnelles

### Captures Playwright

Les captures sont des pages de l’instance locale. `login-local.png` documente l’écran d’accueil; les vues dashboard, inspection, historique, équipement, assistant, modèles, documents et analytics sont disponibles dans `docs/screenshots/`. Les images NEU-DET sont des inspections réelles du pipeline de cette instance et peuvent apparaître dans les vues.
