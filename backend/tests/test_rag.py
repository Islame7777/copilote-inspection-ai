from types import SimpleNamespace
from io import BytesIO
import zipfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import main, rag
from app.db import Base
from app.embeddings import EmbeddingIndisponible


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'rag.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_base_documentaire_vide_ne_fabrique_pas_de_source(db):
    resultat = rag.rechercher(db, "procédure de soudure")
    assert resultat["statut"] == "aucune_source"
    assert resultat["sources"] == []
    assert resultat["proposition"] is None


def test_import_txt_conserve_document_section_et_passage(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    texte = b"# Controle\n\nVerifier la soudure et consigner le resultat."

    resultat = rag.importer(db, "procedure.txt", texte)
    db.commit()

    document = db.get(main.models.Document, resultat["document_id"])
    assert resultat["chunks"] == 1
    assert document.name == "procedure.txt"
    assert document.chunks[0].section == "Controle"
    assert "Verifier la soudure" in document.chunks[0].content
    assert len(document.chunks[0].embedding) == 2


def test_recherche_semantique_retourne_citation_exacte(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    imported = rag.importer(db, "maintenance.md", b"# Assemblage\n\nInspecter la bride.")
    db.commit()
    resultat = rag.rechercher(db, "contrôle de bride")

    assert resultat["statut"] == "sources_trouvees"
    assert resultat["sources"][0]["document"] == "maintenance.md"
    assert resultat["sources"][0]["document_id"] == imported["document_id"]
    assert resultat["sources"][0]["page"] is None
    assert resultat["sources"][0]["section"] == "Assemblage"
    assert resultat["sources"][0]["passage"] == "Inspecter la bride."
    assert resultat["sources"][0]["source_status"] == "document_importe_non_verifie"
    assert resultat["proposition"]["sources"][0]["chunk_id"] == resultat["sources"][0]["chunk_id"]
    assert resultat["proposition"]["sources"][0]["passage"] == resultat["sources"][0]["passage"]


def test_recherche_marque_guide_interne_comme_non_normatif(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    rag.importer(db, "Guide_RAG_detection_defauts_acier.md",
                 b"# Defauts acier\n\nInspection des defauts de surface.",
                 version="guide_rag_non_normatif_non_procedure_2026-12-22")
    db.commit()

    result = rag.rechercher(db, "défauts de surface acier")

    assert result["sources"][0]["source_status"] == "guide_interne_non_normatif"
    assert result["proposition"]["sources"][0]["source_status"] == "guide_interne_non_normatif"


@pytest.mark.parametrize("answer,expected,reason", [
    ("Le guide couvre l’acier. [D1]", True, "valid_citations"),
    ("Le guide couvre l’acier. [D2]", False, "unknown_citation"),
    ("Le guide couvre l’acier. [D1]\nLe couple vaut 80 Nm.", False,
     "sentence_without_citation"),
    ("La vitesse vaut 80 m/min. [D1]", False, "citation_without_lexical_anchor"),
    ("La détection a relevé une rayure. [I1]", True, "valid_citations"),
])
def test_citations_exigent_source_connue_par_phrase_et_ancrage(answer, expected, reason):
    valid, actual_reason = rag.valider_citations(
        answer, [{"passage": "Le guide couvre l’acier et les défauts de surface."}], {"I1"}
    )
    assert valid is expected
    assert actual_reason == reason


def test_recherche_sans_resultat_est_signalee(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    rag.importer(db, "procedure.txt", "Contrôle documenté.".encode("utf-8"))
    db.commit()
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[0.0, 1.0] for _ in texts])

    resultat = rag.rechercher(db, "sujet sans rapport")
    assert resultat["statut"] == "aucune_source_pertinente"
    assert resultat["sources"] == []
    assert resultat["proposition"] is None


def test_recherche_refuse_score_semantique_sans_ancre_textuelle(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    rag.importer(db, "procedure.txt", b"La machine doit etre surveillee.")
    db.commit()

    resultat = rag.rechercher(db, "Quelle vitesse pour cette presse hydraulique ?")

    assert resultat["statut"] == "aucune_source_pertinente"
    assert resultat["sources"] == []
    assert resultat["proposition"] is None


def test_import_duplique_est_idempotent(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    contenu = b"Texte procedure."
    premier = rag.importer(db, "procedure.txt", contenu)
    db.commit()
    second = rag.importer(db, "renomme.txt", contenu)

    assert second["duplique"] is True
    assert second["document_id"] == premier["document_id"]


@pytest.mark.parametrize(
    "filename,payload", [
        ("script.exe", b"payload"),
        ("empty.txt", b""),
        ("bad.txt", b"\xff"),
    ],
)
def test_document_invalide_est_refuse(db, monkeypatch, filename, payload):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    with pytest.raises(rag.DocumentInvalide):
        rag.importer(db, filename, payload)


def test_pdf_illlisible_est_signale(db):
    with pytest.raises(rag.DocumentInvalide, match="PDF illisible"):
        rag.importer(db, "procedure.pdf", b"not-a-pdf")


def test_pdf_page_et_section_sont_conservees(monkeypatch):
    class FakeReader:
        is_encrypted = False
        pages = [SimpleNamespace(extract_text=lambda: "# Inspection\nContrôler la bride.")]

    monkeypatch.setitem(__import__("sys").modules, "pypdf", SimpleNamespace(PdfReader=lambda *a, **k: FakeReader()))
    chunks = rag._extraire("procedure.pdf", b"%PDF mock")
    assert chunks[0]["page"] == 1
    assert chunks[0]["section"] == "Inspection"


def test_pdf_sections_numerotees_sont_conservees(monkeypatch):
    class FakeReader:
        is_encrypted = False
        pages = [SimpleNamespace(extract_text=lambda: "1. Référence scientifique\nSource primaire locale.")]

    monkeypatch.setitem(__import__("sys").modules, "pypdf",
                        SimpleNamespace(PdfReader=lambda *a, **k: FakeReader()))
    chunks = rag._extraire("guide.pdf", b"%PDF mock")
    assert chunks[0]["page"] == 1
    assert chunks[0]["section"] == "Référence scientifique"


def test_docx_extrait_le_texte_sans_dependance_externe():
    payload = BytesIO()
    xml = (b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           b'<w:body><w:p><w:r><w:t>Consigner la mesure</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    chunks = rag._extraire("procedure.docx", payload.getvalue())
    assert len(chunks) == 1
    assert chunks[0]["text"] == "Consigner la mesure"


def test_erreur_embedding_est_propagee_et_exposable(db, monkeypatch):
    monkeypatch.setattr(rag.embeddings, "encoder", lambda texts: (_ for _ in ()).throw(EmbeddingIndisponible("modele absent")))
    with pytest.raises(EmbeddingIndisponible, match="modele absent"):
        rag.importer(db, "procedure.txt", b"texte importable")


def test_endpoint_recherche_base_vide(client):
    response = client.post("/documents/search", json={"query": "fissure soudure"})
    assert response.status_code == 200
    assert response.json()["statut"] == "aucune_source"


def test_metrics_prometheus_expose_des_compteurs_http(client):
    client.get("/health")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "vistara_http_requests_total" in response.text
    assert 'route="/health"' in response.text


def test_endpoint_import_refuse_format_non_autorise(client):
    response = client.post(
        "/documents", files={"file": ("payload.exe", b"data", "application/octet-stream")}
    )
    assert response.status_code == 400
