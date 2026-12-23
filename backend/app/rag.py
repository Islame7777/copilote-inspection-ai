"""Import documentaire et recherche sémantique locale avec sources traçables."""
import hashlib
import re
import unicodedata
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import embeddings
from .models import Document, DocumentChunk


MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
EXTENSIONS_AUTORISEES = {".pdf", ".txt", ".md", ".docx"}
TAILLE_CHUNK = 1200
CHEVAUCHEMENT_CHUNK = 180
SCORE_MINIMUM = 0.25
TERMS_NON_DISTINCTIFS = set("""aussi avec dans des du elle elles est et il ils la le les leur mais
ou par pour quand que qui sa sans ses son sont sur une un vous votre machine machines regle
procedure procedures texte document synthese etre ete etait peut peuvent doit doivent qui quel
quelle quels quelles comment cite cites citee citees mentionne mentionnee mentionnes mentionnees
appliquer applique cette faut controle""".split())


def _termes_contenu(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFD", (text or "").lower())
    normalized = "".join(char for char in normalized if unicodedata.category(char) != "Mn")
    return {term for term in re.findall(r"[a-z0-9]{3,}", normalized)
            if term not in TERMS_NON_DISTINCTIFS}


class DocumentInvalide(ValueError):
    pass


class ExtractionIndisponible(RuntimeError):
    pass


def _paragraphes(text: str, max_chars: int = TAILLE_CHUNK) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text).strip()
    if not text:
        return []
    parts, current = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) > max_chars:
            if current:
                parts.append(current)
                current = ""
            start = 0
            while start < len(paragraph):
                end = min(start + max_chars, len(paragraph))
                parts.append(paragraph[start:end].strip())
                if end == len(paragraph):
                    break
                start = max(end - CHEVAUCHEMENT_CHUNK, start + 1)
            continue
        if current and len(current) + len(paragraph) + 2 > max_chars:
            parts.append(current)
            current = (current[-CHEVAUCHEMENT_CHUNK:] + "\n" + paragraph).strip()
        else:
            current = (current + "\n\n" + paragraph).strip()
    if current:
        parts.append(current)
    return parts


def _extraire(filename: str, content: bytes) -> list[dict]:
    extension = Path(filename).suffix.lower()
    if extension not in EXTENSIONS_AUTORISEES:
        raise DocumentInvalide("Formats acceptés : PDF, TXT et Markdown.")
    if not content:
        raise DocumentInvalide("Le document est vide.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentInvalide("Le document dépasse la limite de 20 Mio.")

    pages = []
    if extension == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise DocumentInvalide("Les PDF chiffrés ne sont pas pris en charge.")
            for page_number, page in enumerate(reader.pages, start=1):
                pages.append((page_number, page.extract_text() or ""))
        except DocumentInvalide:
            raise
        except Exception as exc:
            raise DocumentInvalide(f"PDF illisible : {exc}") from exc
    elif extension == ".docx":
        try:
            with zipfile.ZipFile(BytesIO(content)) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > MAX_DOCUMENT_BYTES:
                    raise DocumentInvalide("Le document DOCX est trop volumineux.")
                xml = ElementTree.fromstring(archive.read("word/document.xml"))
            namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paragraphs = []
            for paragraph in xml.findall(".//w:p", namespace):
                text = "".join(node.text or "" for node in paragraph.findall(".//w:t", namespace))
                if text.strip():
                    paragraphs.append(text)
            pages.append((None, "\n\n".join(paragraphs)))
        except DocumentInvalide:
            raise
        except Exception as exc:
            raise DocumentInvalide(f"DOCX illisible : {exc}") from exc
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DocumentInvalide("Le document texte doit être encodé en UTF-8.") from exc
        pages.append((None, text))

    chunks = []
    for page_number, page_text in pages:
        section = None
        current = []
        for line in page_text.splitlines():
            heading = re.match(
                r"^\s{0,3}(?:#{1,6}\s+|\d+(?:\.\d+)*[.)]\s+)(.+?)\s*#*\s*$", line
            )
            if heading:
                if current:
                    text = "\n".join(current).strip()
                    chunks.extend({"text": part, "page": page_number, "section": section}
                                  for part in _paragraphes(text))
                    current = []
                section = heading.group(1).strip()
                continue
            current.append(line)
        if current:
            text = "\n".join(current).strip()
            chunks.extend({"text": part, "page": page_number, "section": section}
                          for part in _paragraphes(text))
    return [chunk for chunk in chunks if chunk["text"]]


def importer(session: Session, filename: str, content: bytes, version: str | None = None) -> dict:
    safe_name = Path((filename or "").replace("\\", "/")).name
    if not safe_name or safe_name in {".", ".."}:
        raise DocumentInvalide("Nom de document invalide.")
    if len(safe_name) > 255 or any(ord(char) < 32 for char in safe_name):
        raise DocumentInvalide("Nom de document trop long ou contenant des caractères de contrôle.")
    pages_chunks = _extraire(safe_name, content)
    if not pages_chunks:
        raise DocumentInvalide("Aucun texte extractible dans le document.")

    digest = hashlib.sha256(content).hexdigest()
    existing = session.scalar(select(Document).where(Document.sha256 == digest))
    if existing:
        existing.active = True
        if version:
            existing.version = version[:100]
        return {"document_id": existing.id, "nom": existing.name,
                "chunks": len(existing.chunks), "duplique": True}

    vectors = embeddings.encoder([chunk["text"] for chunk in pages_chunks])
    document = Document(name=safe_name, sha256=digest,
                        media_type=Path(safe_name).suffix.lower(), version=(version or "")[:100] or None,
                        imported_at=datetime.utcnow())
    session.add(document)
    session.flush()
    for ordinal, (chunk, vector) in enumerate(zip(pages_chunks, vectors), start=1):
        session.add(DocumentChunk(
            document_id=document.id, ordinal=ordinal, page=chunk["page"],
            section=chunk["section"], content=chunk["text"], embedding=vector,
            embedding_model=embeddings.EMBEDDING_MODEL,
        ))
    session.flush()
    return {"document_id": document.id, "nom": safe_name,
            "chunks": len(pages_chunks), "duplique": False}


def lister(session: Session) -> list[dict]:
    documents = session.scalars(select(Document).where(Document.active.is_(True))
                                 .order_by(Document.imported_at.desc())).all()
    return [{"id": doc.id, "nom": doc.name, "format": doc.media_type,
             "importe_le": doc.imported_at.isoformat() if doc.imported_at else None,
             "version": doc.version, "chunks": len(doc.chunks)} for doc in documents]


def rechercher(session: Session, query: str, top_k: int = 5,
               min_score: float = SCORE_MINIMUM) -> dict:
    query = (query or "").strip()
    if not query:
        return {"statut": "requete_vide", "sources": [], "proposition": None}
    chunks = session.scalars(select(DocumentChunk).join(Document)
                             .where(Document.active.is_(True))).all()
    if not chunks:
        return {"statut": "aucune_source", "sources": [], "proposition": None,
                "message": "La base documentaire ne contient aucun passage importé."}

    query_vector = embeddings.encoder([query])[0]
    q = np.asarray(query_vector, dtype=np.float32)
    query_terms = _termes_contenu(query)
    hits = []
    for chunk in chunks:
        if not chunk.embedding:
            continue
        vector = np.asarray(chunk.embedding, dtype=np.float32)
        if vector.shape != q.shape:
            continue
        score = float(np.dot(q, vector))
        overlap = query_terms & _termes_contenu(chunk.content)
        # Cosine similarity alone returns plausible but unsupported hits for
        # out-of-domain queries. Require at least one query-specific anchor.
        if score >= min_score and overlap:
            rerank_score = score + 0.08 * min(len(overlap), 4) / max(min(len(query_terms), 4), 1)
            hits.append((rerank_score, score, chunk, sorted(overlap)))
    hits.sort(key=lambda item: item[0], reverse=True)
    results = []
    for rerank_score, score, chunk, overlap in hits[:max(1, min(int(top_k), 20))]:
        source_status = ("guide_interne_non_normatif"
                         if (chunk.document.version or "").startswith("guide_rag_non_normatif")
                         else "document_importe_non_verifie")
        results.append({
            "document_id": chunk.document_id,
            "document": chunk.document.name,
            "chunk_id": chunk.id,
            "page": chunk.page,
            "section": chunk.section,
            "version": chunk.document.version,
            "source_status": source_status,
            "passage": chunk.content,
            "score_similarite": round(score, 4),
            "score_reclassement_lexical": round(rerank_score, 4),
            "termes_ancrage": overlap,
            "modele_embedding": chunk.embedding_model,
        })
    if not results:
        return {"statut": "aucune_source_pertinente", "sources": [],
                "proposition": None,
                "message": "Aucun passage ne dépasse le seuil de pertinence documentaire."}

    # Extractive only: every proposed action is tied to verbatim retrieved text.
    proposition = {
        "type": "assistance_documentee",
        "texte": "Consulter les passages cités ci-dessous et vérifier leur applicabilité à l'équipement.",
        "sources": [{"document_id": hit["document_id"], "document": hit["document"],
                     "page": hit["page"], "section": hit["section"],
                     "version": hit["version"], "source_status": hit["source_status"],
                     "chunk_id": hit["chunk_id"],
                     "passage": hit["passage"]} for hit in results],
    }
    return {"statut": "sources_trouvees", "sources": results,
            "proposition": proposition}


def valider_citations(reponse: str, sources: list[dict],
                      faits_refs: set[str] | None = None) -> tuple[bool, str]:
    """Fail closed if answer sentences lack valid refs or lexical source anchors.

    This guards citation integrity; it is not a semantic faithfulness score.
    """
    if not (reponse or "").strip():
        return False, "empty_answer"
    source_map = {f"D{index}": source for index, source in enumerate(sources, 1)}
    allowed = set(source_map) | (faits_refs or set())
    def sentence_parts(line: str) -> list[str]:
        # Accept both “claim [D1].” and “claim. [D1]” citation placement.
        normalized = re.sub(r"([.!?])\s*((?:\[(?:D|I)\d+\]\s*)+)",
                            r" \2\1", line.strip())
        return [part.strip(" -*\t") for part in
                re.split(r"(?<=[.!?])\s+", normalized) if part.strip(" -*\t")]

    sentences = [part for line in reponse.splitlines() for part in sentence_parts(line)]
    if not sentences:
        return False, "empty_answer"
    for sentence in sentences:
        refs = set(re.findall(r"\[((?:D|I)\d+)\]", sentence))
        if not refs:
            return False, "sentence_without_citation"
        if not refs.issubset(allowed):
            return False, "unknown_citation"
        document_refs = refs & set(source_map)
        claim_terms = _termes_contenu(re.sub(r"\[(?:D|I)\d+\]", "", sentence))
        if document_refs and claim_terms:
            supported = any(
                bool(claim_terms & _termes_contenu(source_map[ref].get("passage", "")))
                for ref in document_refs
            )
            if not supported:
                return False, "citation_without_lexical_anchor"
    return True, "valid_citations"
