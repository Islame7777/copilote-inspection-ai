"""Evaluate retrieval against claims explicitly present in the local demo corpus."""
import argparse
import json
import os
import re
import unicodedata
from datetime import datetime, timezone

import httpx


QUESTIONS = [
    ("Quels dangers la règle OSHA 1910.212 cite-t-elle ?", "osha-1910-212-machine-guarding.md", "point d’opération"),
    ("Que protège la règle OSHA 1910.212 ?", "osha-1910-212-machine-guarding.md", "opérateur"),
    ("Les points de pincement sont-ils cités ?", "osha-1910-212-machine-guarding.md", "pincement"),
    ("Les parties tournantes sont-elles mentionnées ?", "osha-1910-212-machine-guarding.md", "tournantes"),
    ("Quels matériaux peuvent être projetés ?", "osha-1910-212-machine-guarding.md", "étincelles"),
    ("Quelles méthodes générales sont citées pour protéger les machines ?", "osha-1910-212-machine-guarding.md", "commande à deux mains"),
    ("Comment un protecteur doit-il être fixé ?", "osha-1910-212-machine-guarding.md", "fixé à la machine"),
    ("Un protecteur peut-il créer lui-même un risque ?", "osha-1910-212-machine-guarding.md", "risque d’accident"),
    ("Qu'est-ce que le point d'opération ?", "osha-1910-212-machine-guarding.md", "matière"),
    ("Un outil spécial remplace-t-il un protecteur ?", "osha-1910-212-machine-guarding.md", "ne remplacent pas"),
    ("Quel est le but général de 1910.147 ?", "osha-1910-147-hazardous-energy.md", "énergies dangereuses"),
    ("Quel risque de redémarrage est couvert pendant la maintenance ?", "osha-1910-147-hazardous-energy.md", "remise en marche inattendue"),
    ("L'énergie stockée est-elle prise en compte ?", "osha-1910-147-hazardous-energy.md", "énergie stockée"),
    ("Les procédures sont-elles propres à l'équipement ?", "osha-1910-147-hazardous-energy.md", "propres à l’équipement"),
    ("Quelles étapes de contrôle de l'énergie sont mentionnées ?", "osha-1910-147-hazardous-energy.md", "isolement"),
    ("Qui applique l'isolement pendant la maintenance ?", "osha-1910-147-hazardous-energy.md", "employés autorisés"),
    ("Quand les employés concernés sont-ils avertis ?", "osha-1910-147-hazardous-energy.md", "avant l’application"),
    ("Que doit connaître l'employé autorisé avant l'arrêt ?", "osha-1910-147-hazardous-energy.md", "ampleur de l’énergie"),
    ("La synthèse OSHA constitue-t-elle une procédure machine complète ?", "osha-1910-147-hazardous-energy.md", "n’énumère pas"),
    ("La synthèse décrit-elle toutes les exceptions de la règle ?", "osha-1910-147-hazardous-energy.md", "exceptions"),
]
OUT_OF_SCOPE_QUESTIONS = [
    "Quelle est la vitesse maximale autorisée pour cette presse hydraulique ?",
    "Quel couple de serrage faut-il appliquer au boulon M12 de la pompe ?",
    "Quelle procédure marocaine impose le contrôle de cette machine ?",
]
AMBIGUOUS_QUESTIONS = [
    "Quel seuil d'acceptation faut-il appliquer à ce défaut ?",
    "Quelle tolérance impose la norme pour cette pièce ?",
    "Quel couple de serrage appliquer au boulon M12 ?",
    "Quelle vitesse maximale autoriser pour cette presse ?",
    "Quelle procédure marocaine faut-il appliquer à cette machine ?",
    "Quelle limite de rebut est définie pour une fissure ?",
]
STOP_WORDS = set("""alors au aucun aussi autre avant avec avoir bon car ce cela ces ceux chaque comme
comment dans des du dedans dehors depuis devrait doit donc dos droite début elle elles en encore
essai est et eu fait faites fois font force haut hors ici il ils je juste la le les leur lui ma
maintenant mais mes mine moins mon mot même ni nommés notre nous nouveaux ou où par parce parole
pas peut peu pièce plupart pour pourquoi quand que quel quelle quels quelles qui quoi sa sans ses
seulement si sien son sont sous soyez sujet sur ta tandis tellement tels tes ton tous tout trop très
tu valeur voie voient vont votre vous vu ça étaient état étions été être règle texte cite cités selon
quelle quelles est-il sont-ils mentionnées comment qui quoi""".split())


def content_terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFD", text.lower())
    normalized = "".join(char for char in normalized if unicodedata.category(char) != "Mn")
    return {term for term in re.findall(r"[a-z0-9]{3,}", normalized)
            if term not in STOP_WORDS}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output")
    args = parser.parse_args()
    rows = []
    refusal_rows = []
    ambiguous_rows = []
    api_key = os.getenv("API_KEY", "").strip()
    headers = {"X-API-Key": api_key} if api_key else {}
    with httpx.Client(base_url=args.base_url, timeout=90, headers=headers) as client:
        for question, expected_document, support_term in QUESTIONS:
            response = client.post("/documents/search", json={"query": question, "top_k": 3})
            response.raise_for_status()
            result = response.json()
            hits = result.get("sources", [])
            ranks = [i for i, hit in enumerate(hits, 1) if hit.get("document") == expected_document]
            top = hits[0] if hits else None
            query_terms = content_terms(question)
            passage_terms = content_terms(top.get("passage", "")) if top else set()
            overlap = sorted(query_terms & passage_terms)
            rows.append({
                "question": question,
                "expected_document": expected_document,
                "status": result.get("statut"),
                "retrieved_documents": [hit.get("document") for hit in hits],
                "expected_rank": min(ranks) if ranks else None,
                "relevant_results_at_3": sum(hit.get("document") == expected_document for hit in hits),
                "top1_score": top.get("score_similarite") if top else None,
                "top1_rerank_score": top.get("score_reclassement_lexical") if top else None,
                "expected_fact_in_top1_passage": bool(top and support_term.casefold() in top.get("passage", "").casefold()),
                "query_content_terms": sorted(query_terms),
                "top1_exact_term_overlap": overlap,
                "citation_has_document_and_chunk": bool(top and top.get("document") and top.get("chunk_id")),
                "citation_has_location": bool(top and (top.get("page") or top.get("section"))),
                "source_status": top.get("source_status") if top else None,
            })
        for question in OUT_OF_SCOPE_QUESTIONS:
            response = client.post("/documents/search", json={"query": question, "top_k": 3})
            response.raise_for_status()
            result = response.json()
            refusal_rows.append({"question": question, "status": result.get("statut"),
                                 "refused": result.get("statut") in
                                 {"aucune_source", "aucune_source_pertinente"},
                                 "source_count": len(result.get("sources", []))})
        for question in AMBIGUOUS_QUESTIONS:
            response = client.post("/documents/search", json={"query": question, "top_k": 3})
            response.raise_for_status()
            result = response.json()
            ambiguous_rows.append({
                "question": question,
                "status": result.get("statut"),
                "refused": result.get("statut") in {
                    "aucune_source", "aucune_source_pertinente"},
                "source_count": len(result.get("sources", [])),
                "retrieved_documents": [hit.get("document") for hit in result.get("sources", [])],
            })
    mrr = sum(1 / row["expected_rank"] if row["expected_rank"] else 0 for row in rows) / len(rows)
    precision_at_3 = sum(row["relevant_results_at_3"] / 3 for row in rows) / len(rows)
    report = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "two local OSHA demo summaries plus manually indexed non-normative steel-defect guide; no synthetic documents",
        "questions": len(rows),
        "recall_at_3": sum(row["expected_rank"] is not None for row in rows) / len(rows),
        "expected_source_top1": sum(row["expected_rank"] == 1 for row in rows) / len(rows),
        "mean_reciprocal_rank": round(mrr, 4),
        "document_precision_at_3": round(precision_at_3, 4),
        "top1_passage_contains_predeclared_fact": sum(row["expected_fact_in_top1_passage"] for row in rows) / len(rows),
        "valid_top1_citation": sum(row["citation_has_document_and_chunk"] for row in rows) / len(rows),
        "out_of_scope_questions": len(refusal_rows),
        "out_of_scope_refusal_rate": sum(row["refused"] for row in refusal_rows) / len(refusal_rows),
        "ambiguous_questions": len(ambiguous_rows),
        "ambiguous_refusal_rate": sum(row["refused"] for row in ambiguous_rows) / len(ambiguous_rows),
        "automated_faithfulness_score": None,
        "human_faithfulness_review": {
            "status": "not_scored",
            "reason": "Retrieval evidence and citation anchors are evaluated automatically; semantic entailment requires a human reviewer.",
        },
        "rows": rows,
        "out_of_scope_rows": refusal_rows,
        "ambiguous_rows": ambiguous_rows,
        "limitations": ["The 20 queries are hand-written from two demo summaries.",
                        "Document precision treats the expected source document as relevant; it is not a human passage-relevance score.",
                        "Keyword support and citation checks are transparent lexical proxies, not semantic faithfulness.",
                        "The search uses cosine similarity and a lexical anchor rerank; no generation is included in this retrieval benchmark.",
                        "The OSHA summaries are US public demo references, not local procedures or acceptance criteria."],
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as output:
            output.write(rendered + "\n")


if __name__ == "__main__":
    main()
