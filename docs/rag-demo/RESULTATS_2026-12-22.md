# Benchmark RAG — 22 décembre 2026

Le script `scripts/evaluate_rag.py` a interrogé les deux documents déjà indexés avec 20 questions vérifiables. Résultats : recall@3 = **1,00**, source attendue en top 1 = **0,95**, MRR = **0,975**, citation top 1 document/chunk valide = **1,00**. Le passage top 1 contient le fait prédéfini dans 0,65 des cas; ce proxy lexical n’est pas une mesure de fidélité sémantique.

Trois demandes hors corpus (vitesse de presse, couple d’un boulon M12, conformité marocaine) ont été refusées. Les données détaillées sont dans `evaluation-2026-12-22.json`. Le RAG reste limité à deux synthèses OSHA américaines; aucune sortie générative n’a été évaluée en fidélité.
