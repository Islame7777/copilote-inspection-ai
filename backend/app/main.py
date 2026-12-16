import json
import logging
import os
import re
import asyncio
import csv
import contextvars
import io
import statistics
import threading
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, status, Query, WebSocket, WebSocketDisconnect, Request
from PIL import Image
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm import Session
from sqlalchemy import text, func

from .db import Base, engine, get_db, SessionLocal
from . import models
from .schemas import (
    AssistantRequest, DocumentSearchRequest, InspectionCorrectionRequest, PieceType,
    ReportReviewRequest, WorkOrderCreateRequest, VoiceCommandExecutionRequest,
    VoiceCommandParseRequest, ArchiveInspectionsRequest,
)
from . import vision
from . import patchcore
from . import voice
from . import fusion
from . import decision, rag
from . import embeddings
from . import voice_commands
from .embeddings import EmbeddingIndisponible


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Vistara Industria | Copilote d'inspection industrielle",
              lifespan=lifespan)
logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
LIVE_INFERENCE_LOCK = threading.Lock()
REQUEST_CORRELATION_ID = contextvars.ContextVar("request_correlation_id", default=None)

UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_BYTES = rag.MAX_DOCUMENT_BYTES
VISTARA_LOGO_NAME = "Logo technologique Vistara Industria.png"
_METRICS_LOCK = threading.Lock()
_HTTP_METRICS: dict[tuple[str, str, int], list[float]] = {}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/brand/logo.png", include_in_schema=False)
def vistara_logo():
    """Serve the official logo from the existing data mount without copying it."""
    mounted_logo = Path("/data/logo") / VISTARA_LOGO_NAME
    workspace_logo = Path(__file__).resolve().parents[2] / "data" / "logo" / VISTARA_LOGO_NAME
    path = mounted_logo if mounted_logo.is_file() else workspace_logo
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Logo Vistara Industria introuvable")
    return FileResponse(path, media_type="image/png", filename=VISTARA_LOGO_NAME)


def _gallery_roots() -> list[tuple[str, Path]]:
    mounted = Path("/data")
    root = mounted if mounted.is_dir() else Path(__file__).resolve().parents[2] / "data"
    candidates = [("MVTec AD", root / "raw" / "mvtec-ad"),
                  ("NEU-DET", root / "raw" / "neu-det"),
                  ("Images YOLO", root / "yolo" / "images")]
    return [(name, path.resolve()) for name, path in candidates if path.is_dir()]


def _gallery_items():
    supported = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    for dataset, root in _gallery_roots():
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in supported:
                continue
            try:
                rel = path.resolve().relative_to(root)
            except (OSError, ValueError):
                continue
            parts = rel.parts
            if dataset == "MVTec AD":
                category = parts[0] if parts else "inconnue"
                image_type = "/".join(parts[1:-1]) if len(parts) > 2 else "inconnu"
            elif dataset == "NEU-DET":
                category = parts[0] if parts else "inconnue"
                image_type = parts[1] if len(parts) > 2 else "inconnu"
            else:
                category = "dataset YOLO"
                image_type = parts[0] if len(parts) > 1 else "inconnu"
            relative = path.resolve().relative_to(root.parents[1]).as_posix()
            yield {"path": relative, "name": path.name, "dataset": dataset,
                   "category": category, "image_type": image_type,
                   "provenance": "demo_dataset"}


@app.get("/gallery")
def lister_galerie(q: str | None = Query(None, max_length=200),
                   dataset: str | None = Query(None, max_length=100),
                   category: str | None = Query(None, max_length=100),
                   limit: int = Query(48, ge=1, le=100), offset: int = Query(0, ge=0)):
    items = list(_gallery_items())
    query = (q or "").casefold()
    if dataset:
        items = [item for item in items if item["dataset"].casefold() == dataset.casefold()]
    if category:
        items = [item for item in items if item["category"].casefold() == category.casefold()]
    if query:
        items = [item for item in items if query in " ".join(
            str(item[key]) for key in ("name", "dataset", "category", "image_type")).casefold()]
    total = len(items)
    for item in items[offset:offset + limit]:
        item["thumbnail_url"] = "/gallery/thumbnail?path=" + item["path"]
    return {"items": items[offset:offset + limit], "count": total,
            "limit": limit, "offset": offset,
            "datasets": sorted({item["dataset"] for item in _gallery_items()})}


@app.get("/gallery/thumbnail")
def obtenir_miniature(path: str = Query(..., min_length=1, max_length=1000)):
    requested = Path(path)
    for _, root in _gallery_roots():
        candidate = (root.parents[1] / requested).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if not candidate.is_file() or candidate.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
            break
        try:
            with Image.open(candidate) as source:
                image = source.convert("RGB")
                image.thumbnail((360, 240))
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=78, optimize=True)
            output.seek(0)
            return StreamingResponse(output, media_type="image/jpeg",
                                     headers={"Cache-Control": "public, max-age=3600"})
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Image de dataset illisible.") from exc
    raise HTTPException(status_code=404, detail="Image de dataset introuvable.")


@app.get("/gallery/image")
def obtenir_image_dataset(path: str = Query(..., min_length=1, max_length=1000)):
    requested = Path(path)
    for _, root in _gallery_roots():
        candidate = (root.parents[1] / requested).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if candidate.is_file() and candidate.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
            return FileResponse(candidate, filename=candidate.name)
    raise HTTPException(status_code=404, detail="Image de dataset introuvable.")


def _event(db: Session, correlation_id: str, event_type: str,
           inspection_id: int | None = None, duration_ms: float | None = None,
           details: dict | None = None):
    db.add(models.ProcessingEvent(correlation_id=correlation_id,
                                  inspection_id=inspection_id,
                                  event_type=event_type,
                                  duration_ms=duration_ms, details=details))


def _current_correlation_id():
    return REQUEST_CORRELATION_ID.get() or str(uuid.uuid4())


def _alert(db: Session, inspection_id: int, kind: str, message: str):
    db.add(models.Alert(inspection_id=inspection_id, kind=kind,
                        status="open", message=message))


@app.middleware("http")
async def request_observability(request: Request, call_next):
    correlation_id = (request.headers.get("x-correlation-id") or str(uuid.uuid4()))[:100]
    token = REQUEST_CORRELATION_ID.set(correlation_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", request.url.path)
        with _METRICS_LOCK:
            metric = _HTTP_METRICS.setdefault((request.method, route, response.status_code), [0.0, 0.0])
            metric[0] += 1
            metric[1] += time.perf_counter() - started
        response.headers["X-Correlation-ID"] = correlation_id
        if response.status_code >= 500:
            session = SessionLocal()
            try:
                _event(session, correlation_id, "http_error", details={
                    "method": request.method, "path": request.url.path,
                    "status_code": response.status_code})
                session.commit()
            except Exception:
                session.rollback()
            finally:
                session.close()
        logger.info(json.dumps({"event": "http_request", "correlation_id": correlation_id,
                               "method": request.method, "path": request.url.path,
                               "status_code": response.status_code,
                               "duration_ms": round((time.perf_counter() - started) * 1000, 2)},
                               ensure_ascii=False))
        return response
    except Exception:
        logger.exception(json.dumps({"event": "http_error", "correlation_id": correlation_id,
                                     "method": request.method, "path": request.url.path},
                                    ensure_ascii=False))
        raise
    finally:
        REQUEST_CORRELATION_ID.reset(token)


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    """Minimal Prometheus exposition using bounded route labels and process-local counters."""
    rows = ["# HELP vistara_http_requests_total HTTP requests handled by this process.",
            "# TYPE vistara_http_requests_total counter",
            "# HELP vistara_http_request_duration_seconds_sum Cumulative HTTP request time.",
            "# TYPE vistara_http_request_duration_seconds_sum counter"]
    with _METRICS_LOCK:
        snapshot = [(key, values[:]) for key, values in _HTTP_METRICS.items()]
    for (method, route, status_code), (count, duration) in snapshot:
        labels = f'method="{method}",route="{route}",status="{status_code}"'
        rows.append(f"vistara_http_requests_total{{{labels}}} {int(count)}")
        rows.append(f"vistara_http_request_duration_seconds_sum{{{labels}}} {duration:.6f}")
    return StreamingResponse(iter(["\n".join(rows) + "\n"]), media_type="text/plain; version=0.0.4; charset=utf-8")


def _ollama_base_url():
    base = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in {"host.docker.internal", "127.0.0.1", "localhost"}:
        raise ValueError("Ollama doit être un service HTTP local; hôte externe refusé.")
    return base


@app.get("/", include_in_schema=False)
def accueil():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", include_in_schema=False)
def local_login_screen():
    """Preview the local access design; it intentionally does not authenticate users."""
    return FileResponse(STATIC_DIR / "login.html")


def _save(f: UploadFile, max_bytes: int = MAX_IMAGE_BYTES,
          extensions: set[str] | None = None) -> str:
    filename = Path((f.filename or "image").replace("\\", "/")).name
    if extensions and Path(filename).suffix.lower() not in extensions:
        raise HTTPException(status_code=415, detail="Extension de fichier non prise en charge.")
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}_{filename}"
    payload = f.file.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux.")
    path.write_bytes(payload)

    return str(path)


def _taille_image(chemin: str):
    """(largeur, hauteur) de l'image, ou None si elle ne peut pas être lue."""
    try:
        with Image.open(chemin) as img:
            return img.size
    except Exception:
        return None


@app.post("/inspections")
def create_inspection(
    image: UploadFile = File(...),
    audio: UploadFile | None = File(None),
    piece_type: PieceType = Form(PieceType.surface_acier),
    equipment_name: str | None = Form(None),
    provenance: str = Form("non_verifiee"),
    image_source: str = Form("operateur"),
    dataset_label: str | None = Form(None),
    dataset_split: str | None = Form(None),
    db: Session = Depends(get_db),
):
    if provenance not in {"reelle", "demo", "test", "non_verifiee"}:
        raise HTTPException(status_code=422, detail="Provenance invalide.")
    if image_source not in {"operateur", "dataset_demo"}:
        raise HTTPException(status_code=422, detail="Source d'image invalide.")
    if image_source == "dataset_demo" and provenance == "reelle":
        raise HTTPException(status_code=422,
                            detail="Une image de dataset ne peut pas etre declaree comme inspection reelle.")
    if dataset_label is not None and (dataset_label != "NEU-DET" or dataset_split != "validation"
                                      or image_source != "dataset_demo" or provenance != "demo"):
        raise HTTPException(status_code=422,
                            detail="La source NEU-DET exige une image de demo et la split validation.")
    if dataset_label is None and dataset_split is not None:
        raise HTTPException(status_code=422, detail="La split exige un dataset declare.")
    image_path = None
    audio_path = None
    correlation_id = _current_correlation_id()
    event_log = []

    try:
        image_path = _save(image, MAX_IMAGE_BYTES, {".jpg", ".jpeg", ".png", ".webp", ".bmp"})
        event_log.append(("image_received", None, {"bytes": Path(image_path).stat().st_size}))

        start_time = time.perf_counter()

        if piece_type == PieceType.metal_nut:
            patchcore_result = patchcore.detect_anomalies(image_path)

            detections = {
                "detector": "PatchCore",
                **patchcore_result,
            }

        else:
            yolo_result = vision.detecter(
                chemin_image=image_path,
                conf=0.25,
                imgsz=640,
            )

            detections = {
                "detector": "YOLO11",
                "confidence_threshold": 0.25,
                "results": yolo_result,
            }
        if dataset_label == "NEU-DET":
            detections["dataset_source"] = {
                "dataset": "NEU-DET",
                "split": "validation",
                "label": "Dataset public NEU-DET (exécution réelle du pipeline)",
                "execution": "real_model_inference",
                "detector": detections.get("detector"),
                "sample_id": Path(image.filename or "").stem,
            }

        processing_time_ms = round(
            (time.perf_counter() - start_time) * 1000, 2
        )
        event_log.append(("vision_inference", processing_time_ms,
                          {"detector": detections.get("detector")}))

        # ---- Voix : transcription puis croisement avec la détection ----
        transcript = None
        voice_info = None
        fusion_result = None

        if audio is not None:
            audio_path = _save(audio, MAX_AUDIO_BYTES, voice.FORMATS_AUDIO)
            event_log.append(("audio_received", None, {"bytes": Path(audio_path).stat().st_size}))

            try:
                voice_started = time.perf_counter()
                voix = voice.transcrire(audio_path)
                voice_duration = round((time.perf_counter() - voice_started) * 1000, 2)
                event_log.append(("transcription_completed", voice_duration,
                                  {"status": voix.get("statut", "ok")}))
                transcript = voix["texte"]
                voice_info = {
                    "statut": voix.get("statut", "ok"),
                    "modele": voix.get("modele"),
                    "langue": voix.get("langue"),
                    "probabilite_langue": voix.get("probabilite_langue"),
                    "latence_s": voix.get("latence_s"),
                    "duree_audio_s": voix.get("duree_audio_s"),
                    "confiance": voix.get("confiance"),
                    "segments": voix.get("segments", []),
                    "incertitudes": voix.get("incertitudes", []),
                }
            except voice.VoixIndisponible as exc:
                # La voix est un plus : l'inspection image continue sans elle.
                voice_info = {"statut": "indisponible", "detail": str(exc)}

            if voice_info["statut"] != "indisponible":
                fusion_result = fusion.croiser(
                    transcript,
                    detections,
                    piece_type.value,
                    _taille_image(image_path),
                )
                if voice_info["incertitudes"]:
                    fusion_result["incertitudes_voix"] = voice_info["incertitudes"]
                fusion_result["commande_vocale"] = fusion.extraire_commande(
                    transcript, piece_type.value
                )
                parsed_voice_command = voice_commands.extraire_commande(transcript)
                fusion_result["commande_vocale_executeur"] = parsed_voice_command.model_dump()
                if parsed_voice_command.action == "question_image":
                    visual_defects = ((detections.get("results") or {}).get("defauts") or [])
                    fusion_result["question_image"] = voice_commands.repondre_question_image(
                        transcript, visual_defects
                    )
                detections["fusion"] = fusion_result
                event_log.append(("multimodal_fusion", None,
                                  {"status": fusion_result.get("statut"),
                                   "conflict": bool(fusion_result.get("conflit"))}))

            if voice_info is not None:
                # JSON column: retain timing/confidence details for inspection retrieval.
                detections["voice"] = voice_info

        conflict = bool(fusion_result and fusion_result["conflit"])

        insp = models.Inspection(
            image_path=image_path,
            audio_path=audio_path,
            transcript=transcript,
            detections=detections,
            conflict_flag=conflict,
            status="pending",
            provenance=provenance,
        )

        db.add(insp)
        db.flush()
        for event_type, duration, details in event_log:
            _event(db, correlation_id, event_type, insp.id, duration, details)
        db.add(models.InspectionContext(
            inspection_id=insp.id,
            equipment_name=equipment_name.strip()[:200] if equipment_name else None,
            details={"piece_type": piece_type.value, "image_source": image_source,
                     **({"dataset_label": dataset_label, "dataset_split": dataset_split}
                        if dataset_label else {})},
        ))

        rag_query = decision.construire_requete(detections, transcript, fusion_result)
        rag_started = time.perf_counter()
        try:
            with db.begin_nested():
                rag_result = rag.rechercher(db, rag_query)
        except EmbeddingIndisponible as exc:
            rag_result = {"statut": "erreur", "sources": [], "proposition": None,
                          "message": str(exc)}
        except Exception:
            logger.exception("La recherche documentaire a échoué pour l'inspection %s", insp.id)
            rag_result = {"statut": "erreur", "sources": [], "proposition": None,
                          "message": "La recherche documentaire est momentanément indisponible."}
        _event(db, correlation_id, "rag_search", insp.id,
               round((time.perf_counter() - rag_started) * 1000, 2),
               {"status": rag_result.get("statut"),
                "source_count": len(rag_result.get("sources", []))})
        decision_result = decision.analyser(
            detections, transcript, fusion_result, voice_info, rag_result,
            equipment_name.strip() if equipment_name else None,
        )
        detections["rag"] = rag_result
        detections["decision"] = decision_result
        detections["telemetry"] = {"vision_inference_ms": processing_time_ms,
                                   "total_pipeline_ms": round((time.perf_counter() - start_time) * 1000, 2)}
        # SQLAlchemy's plain JSON type does not track nested dict mutations.
        insp.detections = dict(detections)
        flag_modified(insp, "detections")

        report_content = {
            "inspection_id": insp.id,
            "date": insp.created_at.isoformat() if insp.created_at else None,
            "equipement": {"nom": equipment_name.strip() if equipment_name else None},
            "resultats_visuels": detections.get("results") or {
                "detector": detections.get("detector"),
                "is_anomaly": detections.get("is_anomaly"),
                "image_score": detections.get("image_score"),
                "threshold": detections.get("threshold"),
            },
            "image_source": image_source,
            "dataset_source": detections.get("dataset_source"),
            "observation_vocale": {"texte": transcript, "details": voice_info},
            "fusion": fusion_result,
            "incertitudes": decision_result["incertitudes"],
            "contradictions": decision_result["contradictions"],
            "decision": decision_result,
            "documents_rag": rag_result,
            "recommandation": decision_result["recommandation"],
            "validation": {"statut": "draft", "valide_par": None},
        }
        report = models.Report(
            inspection_id=insp.id,
            content=json.dumps(report_content, ensure_ascii=False),
            procedure_citation=json.dumps(decision_result["recommandation"]["references"],
                                          ensure_ascii=False),
        )
        db.add(report)
        db.flush()
        db.add(models.ReportReview(report_id=report.id, status="draft"))
        _event(db, correlation_id, "decision_created", insp.id,
               details={"status": decision_result.get("statut")})
        _event(db, correlation_id, "report_draft_created", insp.id,
               details={"report_id": report.id})
        if conflict:
            _alert(db, insp.id, "multimodal_conflict",
                   "Contradiction détectée entre les observations; revue technicien requise.")
        elif decision_result.get("anomalie_observee") is True:
            _alert(db, insp.id, "anomaly_review",
                   "Anomalie observée par le pipeline; confirmer par une revue technicien.")
        db.commit()
        db.refresh(insp)

        return {
            "id": insp.id,
            "status": insp.status,
            "provenance": insp.provenance,
            "piece_type": piece_type.value,
            "image_source": image_source,
            "dataset_source": detections.get("dataset_source"),
            "detections": detections,
            "transcript": transcript,
            "voice": voice_info,
            "conflict": conflict,
            "fusion": fusion_result,
            "rag": rag_result,
            "decision": decision_result,
            "report_id": report.id,
            "correlation_id": correlation_id,
            "processing_time_ms": processing_time_ms,
        }

    except FileNotFoundError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=f"Modèle de détection indisponible : {exc}",
        )

    except voice.AudioInvalide as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Audio invalide : {exc}",
        )

    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Image invalide : {exc}",
        )

    except Exception:
        db.rollback()
        raise

    finally:
        image.file.close()
        if audio is not None:
            audio.file.close()


@app.get("/inspections/{insp_id}")
def get_inspection(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)

    if not insp:
        raise HTTPException(
            status_code=404,
            detail="Inspection introuvable",
        )

    context = db.query(models.InspectionContext).filter_by(inspection_id=insp.id).first()
    report = db.query(models.Report).filter_by(inspection_id=insp.id).first()
    return {
        "id": insp.id,
        "created_at": insp.created_at.isoformat() if insp.created_at else None,
        "status": insp.status,
        "provenance": insp.provenance,
        "equipment": context.equipment_name if context else None,
        "report_id": report.id if report else None,
        "transcript": insp.transcript,
        "detections": insp.detections,
        "conflict": insp.conflict_flag,
        "decision": (insp.detections or {}).get("decision"),
    }


@app.post("/inspections/archive")
def archiver_inspections(request: ArchiveInspectionsRequest,
                         db: Session = Depends(get_db)):
    ids = sorted(set(request.inspection_ids))
    rows = db.query(models.Inspection).filter(models.Inspection.id.in_(ids)).all()
    found = {row.id for row in rows}
    if not rows:
        raise HTTPException(status_code=404, detail="Aucune inspection correspondante.")
    timestamp = datetime.utcnow() if request.archive else None
    changed = []
    for row in rows:
        if (request.archive and row.archived_at is not None) or (
            not request.archive and row.archived_at is None
        ):
            continue
        row.archived_at = timestamp
        changed.append(row.id)
        _event(db, _current_correlation_id(),
               "inspection_archived" if request.archive else "inspection_restored",
               row.id, details={"reversible": True})
    db.commit()
    return {"archive": request.archive, "changed_ids": changed,
            "not_found_ids": sorted(set(ids) - found),
            "message": "Archivage reversible; aucune inspection ni image n'a ete effacee."}


@app.post("/inspections/{insp_id}/voice-command")
def executer_commande_vocale(insp_id: int, request: VoiceCommandExecutionRequest,
                             db: Session = Depends(get_db)):
    inspection = db.get(models.Inspection, insp_id)
    if not inspection or inspection.archived_at is not None:
        raise HTTPException(status_code=404, detail="Inspection active introuvable.")
    command = voice_commands.extraire_commande(request.transcription)
    if command.action == "resumer":
        return {"statut": "resume", "commande": command.model_dump(),
                "resultats": inspection.detections or {}}
    if command.action == "arreter":
        return {"statut": "arret_demande", "commande": command.model_dump(),
                "message": "La commande demande l arret de la camera live; aucune inference n a ete lancee."}
    if command.action == "afficher_heatmap":
        has_map = bool((inspection.detections or {}).get("anomaly_map_path"))
        return {"statut": "heatmap_disponible" if has_map else "heatmap_absente",
                "commande": command.model_dump(),
                "heatmap_url": f"/inspections/{insp_id}/heatmap" if has_map else None,
                "message": command.raison}
    if command.action != "detecter" or not command.supportee:
        return {"statut": "commande_non_supportee", "commande": command.model_dump(),
                "message": command.raison}
    if command.zone == "pres_de_soudure":
        return {"statut": "precision_requise", "commande": command.model_dump(),
                "message": "Le modele ne localise pas les soudures; selectionnez une zone de l'image ou reformulez."}
    if not request.confirmer:
        return {"statut": "confirmation_requise", "commande": command.model_dump(),
                "message": "Confirmez pour relancer YOLO11 sur l'image enregistree."}
    previous = (inspection.detections or {}).get("voice_command_result")
    if previous and previous.get("commande") == command.model_dump():
        return {"statut": "deja_executee", **previous}

    context = db.query(models.InspectionContext).filter_by(inspection_id=insp_id).first()
    if (context.details if context else {}).get("piece_type") == PieceType.metal_nut.value:
        raise HTTPException(status_code=409,
                            detail="La commande de classe n'est pas compatible avec le pipeline PatchCore.")
    if command.classe not in set(vision.CLASS_NAMES.values()):
        return {"statut": "classe_non_supportee", "commande": command.model_dump(),
                "message": "La classe demandee n'existe pas dans la liste de classes YOLO11 active."}
    image = cv2.imread(inspection.image_path)
    if image is None:
        raise HTTPException(status_code=409, detail="Image originale absente ou illisible.")
    height, width = image.shape[:2]
    started = time.perf_counter()
    detections = vision.detecter(inspection.image_path, conf=0.25, imgsz=640)
    selected = voice_commands.filtrer_detections(
        detections.get("defauts", []), command.classe, command.zone, width, height)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    result = {"commande": command.model_dump(), "detections": selected,
              "n_detections": len(selected), "modele": detections.get("modele"),
              "latence_ms": elapsed_ms, "dimensions_image": {"largeur": width, "hauteur": height},
              "score_calibre": False,
              "message": "Aucune detection correspondante." if not selected else
                         "Detection filtree selon la classe et la zone; revue humaine requise."}
    data = dict(inspection.detections or {})
    data["voice_command_result"] = result
    inspection.detections = data
    flag_modified(inspection, "detections")
    _event(db, _current_correlation_id(), "voice_command_vision_executed", insp_id,
           elapsed_ms, {"action": command.action, "classe": command.classe,
                        "zone": command.zone, "detections": len(selected)})
    report = db.query(models.Report).filter_by(inspection_id=insp_id).first()
    if report:
        try:
            report_content = json.loads(report.content)
        except (TypeError, json.JSONDecodeError):
            report_content = {}
        report_content["commande_vocale"] = result
        report.content = json.dumps(report_content, ensure_ascii=False)
    db.commit()
    return {"statut": "execute", **result}


@app.get("/inspections/{insp_id}/image")
def inspection_image(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    path = Path(insp.image_path).resolve()
    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Image d’inspection introuvable")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image d’inspection absente")
    return FileResponse(path)


@app.get("/inspections/{insp_id}/heatmap")
def inspection_heatmap(insp_id: int, db: Session = Depends(get_db)):
    inspection = db.get(models.Inspection, insp_id)
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    raw_path = ((inspection.detections or {}).get("anomaly_map_path"))
    if not raw_path:
        raise HTTPException(status_code=404, detail="Aucune heatmap PatchCore pour cette inspection")
    path = Path(raw_path).resolve()
    try:
        path.relative_to(patchcore.OUTPUT_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Heatmap introuvable")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Heatmap PatchCore absente")
    return FileResponse(path, media_type="image/png")


@app.post("/inspections/{insp_id}/corrections", status_code=status.HTTP_201_CREATED)
def enregistrer_correction(insp_id: int, request: InspectionCorrectionRequest,
                           db: Session = Depends(get_db)):
    inspection = db.get(models.Inspection, insp_id)
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    image_size = _taille_image(inspection.image_path)
    if not image_size:
        raise HTTPException(status_code=409, detail="Image source absente ou invalide")
    width, height = image_size
    boxes = []
    for item in request.boites_ajoutees_ou_corrigees:
        x1, y1, x2, y2 = item.boite
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise HTTPException(status_code=422, detail="Une boîte sort des limites de l'image")
        boxes.append({"classe": item.classe.strip(), "boite": [x1, y1, x2, y2]})
    detected = ((inspection.detections or {}).get("results") or {}).get("defauts", [])
    if any(index < 0 or index >= len(detected) for index in request.detections_supprimees):
        raise HTTPException(status_code=422, detail="Indice de détection supprimée invalide")
    event = models.ProcessingEvent(
        correlation_id=_current_correlation_id(), inspection_id=insp_id,
        event_type="human_correction", details={
            "technicien_declare": request.technicien.strip()[:100],
            "boites_ajoutees_ou_corrigees": boxes,
            "detections_supprimees": request.detections_supprimees,
            "image_width": width, "image_height": height,
            "provenance": "correction_humaine_non_authentifiee",
        },
    )
    db.add(event)
    db.commit()
    return {"inspection_id": insp_id, "event_id": event.id,
            "corrections_enregistrees": len(boxes) + len(request.detections_supprimees),
            "statut": "en_attente_de_revue_dataset"}


@app.get("/learning/queue")
def queue_apprentissage(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    events = (db.query(models.ProcessingEvent)
              .filter_by(event_type="human_correction")
              .order_by(models.ProcessingEvent.occurred_at.desc())
              .limit(limit).all())
    return {"corrections": [{"event_id": row.id, "inspection_id": row.inspection_id,
                              "occurred_at": row.occurred_at.isoformat(),
                              "details": row.details, "eligible_for_training": False}
                             for row in events],
            "note": "Les corrections sont journalisées pour revue. Aucun réentraînement automatique n'est lancé."}


@app.get("/inspections/{insp_id}/events")
def inspection_events(insp_id: int, db: Session = Depends(get_db)):
    if not db.get(models.Inspection, insp_id):
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    rows = (db.query(models.ProcessingEvent).filter_by(inspection_id=insp_id)
            .order_by(models.ProcessingEvent.occurred_at, models.ProcessingEvent.id).all())
    return {"inspection_id": insp_id, "events": [
        {"type": e.event_type, "at": e.occurred_at.isoformat(),
         "duration_ms": e.duration_ms, "correlation_id": e.correlation_id,
         "details": e.details} for e in rows]}


@app.get("/inspections")
def search_inspections(limit: int = Query(100, ge=1, le=500),
                       status_filter: str | None = Query(None, alias="status"),
                       equipment: str | None = None, defect: str | None = None,
                       conflict: bool | None = None, since: datetime | None = None,
                       until: datetime | None = None, include_archived: bool = False,
                       db: Session = Depends(get_db)):
    query = db.query(models.Inspection)
    if not include_archived:
        query = query.filter(models.Inspection.archived_at.is_(None))
    if status_filter:
        query = query.filter(models.Inspection.status == status_filter)
    if conflict is not None:
        query = query.filter(models.Inspection.conflict_flag == conflict)
    if since:
        query = query.filter(models.Inspection.created_at >= since)
    if until:
        query = query.filter(models.Inspection.created_at <= until)
    if equipment:
        query = query.join(models.InspectionContext).filter(
            models.InspectionContext.equipment_name.ilike(f"%{equipment[:200]}%"))
    rows = query.order_by(models.Inspection.created_at.desc()).limit(limit).all()
    output = []
    for i in rows:
        d = i.detections or {}
        context = db.query(models.InspectionContext).filter_by(inspection_id=i.id).first()
        classes = [x.get("classe") for x in (d.get("results") or {}).get("defauts", [])
                   if isinstance(x, dict) and x.get("classe")]
        if d.get("is_anomaly"):
            classes.append("anomaly_patchcore")
        if defect and defect.casefold() not in " ".join(classes).casefold():
            continue
        output.append({"id": i.id, "created_at": i.created_at.isoformat(),
                       "status": i.status, "equipment": context.equipment_name if context else None,
                       "provenance": i.provenance,
                       "dataset_source": d.get("dataset_source"),
                       "archived_at": i.archived_at.isoformat() if i.archived_at else None,
                       "detector": d.get("detector"), "defects": classes,
                       "conflict": i.conflict_flag,
                       "decision": (d.get("decision") or {}).get("statut"),
                       "report_id": (db.query(models.Report.id)
                                     .filter_by(inspection_id=i.id).scalar())})
    return {"inspections": output, "count": len(output), "include_archived": include_archived}


@app.get("/analytics/overview")
def analytics_overview(since: datetime | None = None, until: datetime | None = None,
                       equipment: str | None = None, status_filter: str | None = Query(None, alias="status"),
                       provenance: str = Query("reelle", pattern="^(reelle|demo|test|non_verifiee|toutes)$"),
                       include_neu_det: bool = False, defect: str | None = None,
                       db: Session = Depends(get_db)):
    query = db.query(models.Inspection).filter(models.Inspection.archived_at.is_(None))
    if provenance != "toutes":
        query = query.filter(models.Inspection.provenance == provenance)
    if since:
        query = query.filter(models.Inspection.created_at >= since)
    if until:
        query = query.filter(models.Inspection.created_at <= until)
    if status_filter:
        query = query.filter(models.Inspection.status == status_filter)
    if equipment:
        query = query.join(models.InspectionContext).filter(
            models.InspectionContext.equipment_name.ilike(f"%{equipment[:200]}%"))
    inspections = query.order_by(models.Inspection.created_at).all()
    excluded_neu_det = sum(
        1 for insp in inspections
        if ((insp.detections or {}).get("dataset_source") or {}).get("dataset") == "NEU-DET"
    )
    if not include_neu_det:
        inspections = [insp for insp in inspections
                       if ((insp.detections or {}).get("dataset_source") or {}).get("dataset") != "NEU-DET"]
    if defect:
        inspections = [insp for insp in inspections
                       if defect in {
                           item.get("classe") for item in
                           ((insp.detections or {}).get("results") or {}).get("defauts", [])
                           if isinstance(item, dict)
                       }]
    provenance_counts = {}
    for insp in inspections:
        provenance_counts[insp.provenance] = provenance_counts.get(insp.provenance, 0) + 1
    by_status, by_defect, by_equipment, by_day = {}, {}, {}, {}
    total_defects = contradictions = pending = validated = intervention = detected_count = 0
    durations, model_latencies = [], []
    for insp in inspections:
        data = insp.detections or {}
        by_status[insp.status] = by_status.get(insp.status, 0) + 1
        day = insp.created_at.date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
        contradictions += int(bool(insp.conflict_flag))
        pending += int(insp.status in {"pending", "draft"})
        validated += int(insp.status == "validated")
        decision_data = data.get("decision") or {}
        intervention += int(decision_data.get("anomalie_observee") is True
                             or bool(insp.conflict_flag)
                             or insp.status in {"pending", "draft"})
        found = [d.get("classe") for d in (data.get("results") or {}).get("defauts", [])
                 if isinstance(d, dict) and d.get("classe")]
        if data.get("is_anomaly"):
            found.append("anomaly_patchcore")
        if defect:
            found = [kind for kind in found if kind == defect]
        total_defects += len(found)
        detected_count += int(bool(found))
        for kind in found:
            by_defect[kind] = by_defect.get(kind, 0) + 1
        context = db.query(models.InspectionContext).filter_by(inspection_id=insp.id).first()
        equip = context.equipment_name if context else "(non renseigné)"
        by_equipment[equip] = by_equipment.get(equip, 0) + 1
        telemetry = data.get("telemetry") or {}
        if isinstance(telemetry.get("total_pipeline_ms"), (int, float)):
            durations.append(float(telemetry["total_pipeline_ms"]))
        if isinstance(telemetry.get("vision_inference_ms"), (int, float)):
            model_latencies.append(float(telemetry["vision_inference_ms"]))
    count = len(inspections)
    inspection_ids = [i.id for i in inspections]
    reviews = (db.query(models.ReportReview).join(models.Report)
               .filter(models.Report.inspection_id.in_(inspection_ids)).all()) if inspection_ids else []
    review_count = len(reviews)
    return {"generated_at": datetime.utcnow().isoformat() + "Z", "filters": {
                "since": since.isoformat() if since else None,
                "until": until.isoformat() if until else None,
                "equipment": equipment, "status": status_filter, "provenance": provenance,
                "include_neu_det": include_neu_det, "defect": defect},
            "total_inspections": count, "total_defects": total_defects,
            "provenance_counts": provenance_counts,
            "all_provenance_inspections": sum(provenance_counts.values()),
            "non_verified_excluded": provenance == "reelle",
            "include_neu_det": include_neu_det,
            "excluded_neu_det_count": excluded_neu_det if not include_neu_det else 0,
            "active_defect_filter": defect,
            "detection_rate": round(detected_count / count, 4) if count else None,
            "validation_rate": round(validated / count, 4) if count else None,
            "report_validation_rate": round(sum(r.status == "validated" for r in reviews) / review_count, 4) if review_count else None,
            "pending": pending, "validated": validated, "requiring_review": intervention,
            "contradictions": contradictions, "status_counts": by_status,
            "defects_by_class": by_defect, "inspections_by_equipment": by_equipment,
            "inspections_by_day": dict(sorted(by_day.items())),
            "average_pipeline_ms": round(statistics.mean(durations), 2) if durations else None,
            "average_vision_ms": round(statistics.mean(model_latencies), 2) if model_latencies else None,
            "measured_duration_samples": len(durations),
            "note": "Les taux sont calculés sur les inspections persistées filtrées; aucune gravité n'est inférée."}


@app.get("/analytics/export.csv")
def analytics_export_csv(db: Session = Depends(get_db)):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    # Keep the existing CSV prefix stable for downstream consumers; provenance is additive.
    writer.writerow(["inspection_id", "created_at", "equipment", "status", "detector",
                     "defect_classes", "conflict", "decision", "vision_ms", "pipeline_ms",
                     "provenance"])
    for i in (db.query(models.Inspection).filter(models.Inspection.archived_at.is_(None))
              .order_by(models.Inspection.created_at).all()):
        data = i.detections or {}
        c = db.query(models.InspectionContext).filter_by(inspection_id=i.id).first()
        classes = [d.get("classe") for d in (data.get("results") or {}).get("defauts", [])
                   if isinstance(d, dict)]
        t = data.get("telemetry") or {}
        writer.writerow([i.id, i.created_at.isoformat(), c.equipment_name if c else "",
                         i.status, data.get("detector"), ";".join(filter(None, classes)),
                         i.conflict_flag, (data.get("decision") or {}).get("statut"),
                         t.get("vision_inference_ms"), t.get("total_pipeline_ms"), i.provenance])
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=inspections.csv"})


@app.get("/analytics/recurrence")
def analytics_recurrence(minimum_inspections: int = Query(2, ge=2, le=100),
                          db: Session = Depends(get_db)):
    counts = {}
    for insp in (db.query(models.Inspection).filter_by(provenance="reelle")
                 .filter(models.Inspection.archived_at.is_(None))
                 .order_by(models.Inspection.created_at).all()):
        context = db.query(models.InspectionContext).filter_by(inspection_id=insp.id).first()
        equipment = context.equipment_name if context and context.equipment_name else None
        if not equipment:
            continue
        data = insp.detections or {}
        classes = {d.get("classe") for d in (data.get("results") or {}).get("defauts", [])
                   if isinstance(d, dict) and d.get("classe")}
        if data.get("is_anomaly"):
            classes.add("anomaly_patchcore")
        for defect_class in classes:
            key = (equipment, defect_class)
            counts.setdefault(key, []).append(insp.created_at.isoformat())
    repeated = [{"equipment": equipment, "defect_class": defect,
                 "inspection_count": len(dates), "dates": dates}
                for (equipment, defect), dates in counts.items()
                if len(dates) >= minimum_inspections]
    return {"recurrences": repeated,
            "note": "Constat historique descriptif uniquement; ce résultat ne prédit pas une panne et n'établit aucune causalité."}


@app.get("/system/status")
def system_status(db: Session = Depends(get_db)):
    components = {}
    try:
        db.execute(text("SELECT 1"))
        components["postgresql"] = {"status": "operationnel"}
    except Exception as exc:
        components["postgresql"] = {"status": "indisponible", "detail": type(exc).__name__}
    try:
        import redis
        from .config import settings
        redis.Redis.from_url(settings.redis_url, socket_connect_timeout=0.4,
                             socket_timeout=0.4).ping()
        components["redis"] = {"status": "operationnel"}
    except Exception as exc:
        components["redis"] = {"status": "indisponible", "detail": type(exc).__name__}
    components["yolo"] = {"status": "disponible" if Path(vision.MODEL_PATH).is_file() else "indisponible",
                           "provider": "CPUExecutionProvider", "model": Path(vision.MODEL_PATH).name}
    components["patchcore"] = {"status": "disponible" if patchcore.BACKBONE_PATH.is_file() and patchcore.CORESET_PATH.is_file() else "indisponible",
                               "device": str(patchcore.DEVICE)}
    try:
        voice._resoudre_modele_local(voice.WHISPER_MODEL)
        voice_status = "disponible"
    except Exception:
        voice_status = "indisponible"
    components["faster_whisper"] = {"status": voice_status, "device": voice.WHISPER_DEVICE,
                                     "compute_type": voice.WHISPER_COMPUTE_TYPE}
    components["fusion"] = {"status": "operationnel"}
    components["decision"] = {"status": "operationnel"}
    components["rag"] = {"status": "disponible" if (embeddings.EMBEDDING_DIR / embeddings.EMBEDDING_MODEL).is_dir() else "indisponible"}
    try:
        import urllib.request
        with urllib.request.urlopen(_ollama_base_url() + "/api/tags", timeout=0.4) as response:
            ollama_data = json.loads(response.read())
        components["ollama"] = {"status": "operationnel", "models": [m.get("name") for m in ollama_data.get("models", [])]}
    except Exception:
        components["ollama"] = {"status": "indisponible"}
    memory = {}
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                memory["process_rss_mb"] = round(int(line.split()[1]) / 1024, 1)
                break
        current = Path("/sys/fs/cgroup/memory.current")
        limit = Path("/sys/fs/cgroup/memory.max")
        if current.is_file():
            memory["container_memory_mb"] = round(int(current.read_text()) / (1024 * 1024), 1)
        if limit.is_file() and limit.read_text().strip() != "max":
            memory["container_limit_mb"] = round(int(limit.read_text()) / (1024 * 1024), 1)
    except (OSError, ValueError):
        pass
    components["backend"] = {"status": "operationnel", "memory": memory}
    return {"status": "operationnel" if components["postgresql"]["status"] == "operationnel" else "degrade",
            "components": components, "checked_at": datetime.utcnow().isoformat() + "Z"}


@app.get("/alerts")
def list_alerts(status_filter: str | None = Query("open", alias="status"),
                limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    q = db.query(models.Alert)
    if status_filter:
        q = q.filter(models.Alert.status == status_filter)
    rows = q.order_by(models.Alert.created_at.desc()).limit(limit).all()
    return {"alerts": [{"id": a.id, "inspection_id": a.inspection_id, "kind": a.kind,
                         "status": a.status, "message": a.message,
                         "created_at": a.created_at.isoformat(),
                         "acknowledged_by": a.acknowledged_by} for a in rows]}


@app.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, technicien: str = Form(...), db: Session = Depends(get_db)):
    alert = db.get(models.Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alerte introuvable")
    alert.status = "acknowledged"
    alert.acknowledged_by = technicien.strip()[:100]
    alert.acknowledged_at = datetime.utcnow()
    db.commit()
    return {"id": alert.id, "status": alert.status, "acknowledged_by": alert.acknowledged_by}


@app.post("/inspections/{insp_id}/validate")
def validate(insp_id: int, technicien: str, comment: str | None = None,
             db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)

    if not insp:
        raise HTTPException(
            status_code=404,
            detail="Inspection introuvable",
        )

    insp.status = "validated"
    _event(db, _current_correlation_id(), "technician_validated", insp.id,
           details={"technicien": technicien[:100]})
    report = db.query(models.Report).filter_by(inspection_id=insp_id).first()
    if report:
        review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
        if review is None:
            review = models.ReportReview(report_id=report.id)
            db.add(review)
        review.status = "validated"
        review.comment = comment
        review.reviewed_by = technicien
        review.reviewed_at = datetime.utcnow()
        report.validated_by = technicien
    db.commit()

    return {
        "id": insp.id,
        "status": insp.status,
        "validated_by": technicien,
    }


@app.post("/transcriptions")
def transcrire_audio(audio: UploadFile = File(...)):
    path = None
    try:
        path = _save(audio, MAX_AUDIO_BYTES, voice.FORMATS_AUDIO)
        result = voice.transcrire(path)
        return {**result, "commande": voice_commands.extraire_commande(
            result.get("texte", "")).model_dump(),
            "note_confiance": "Les scores Whisper et les regles d'intention ne sont pas calibres."}
    except voice.VoixIndisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except voice.AudioInvalide as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        audio.file.close()


@app.post("/voice/commands/parse")
def analyser_commande_vocale(request: VoiceCommandParseRequest):
    return {"commande": voice_commands.extraire_commande(request.transcription).model_dump(),
            "transcription": request.transcription,
            "modeles_classes": vision.CLASS_NAMES,
            "note": "Extraction par regles deterministes; pas de score de confiance calibre."}


@app.get("/voice/commands/examples")
def exemples_commandes_vocales():
    return {"examples": voice_commands.EXEMPLES_COMMANDES,
            "language": "fr", "darija_validated": False}


@app.post("/documents", status_code=status.HTTP_201_CREATED)
def importer_document(file: UploadFile = File(...), version: str | None = Form(None),
                      db: Session = Depends(get_db)):
    payload = file.file.read(MAX_DOCUMENT_BYTES + 1)
    try:
        if len(payload) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="Le document dépasse la limite de 20 Mio.")
        result = rag.importer(db, file.filename or "", payload, version)
        _event(db, _current_correlation_id(), "document_imported",
               details={"document_id": result["document_id"], "name": result["nom"],
                        "version": version})
        db.commit()
        return result
    except rag.DocumentInvalide as exc:
        db.rollback()
        code = 413 if "dépasse la limite" in str(exc) else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except EmbeddingIndisponible as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        file.file.close()


@app.get("/documents")
def lister_documents(db: Session = Depends(get_db)):
    return {"documents": rag.lister(db)}


@app.get("/documents/{document_id}/chunks/{chunk_id}")
def document_chunk(document_id: int, chunk_id: int, db: Session = Depends(get_db)):
    chunk = (db.query(models.DocumentChunk).join(models.Document)
             .filter(models.DocumentChunk.id == chunk_id,
                     models.DocumentChunk.document_id == document_id,
                     models.Document.active.is_(True)).first())
    if not chunk:
        raise HTTPException(status_code=404, detail="Référence documentaire introuvable ou inactive.")
    return {"document_id": document_id, "document": chunk.document.name,
            "page": chunk.page, "section": chunk.section, "passage": chunk.content}


@app.delete("/documents/{document_id}")
def desactiver_document(document_id: int, db: Session = Depends(get_db)):
    document = db.get(models.Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document introuvable")
    document.active = False
    _event(db, _current_correlation_id(), "document_deactivated",
           details={"document_id": document.id, "name": document.name})
    db.commit()
    return {"document_id": document.id, "active": False,
            "message": "Document désactivé; les passages et citations historiques sont conservés."}


@app.post("/documents/search")
def rechercher_documents(request: DocumentSearchRequest, db: Session = Depends(get_db)):
    try:
        return rag.rechercher(db, request.query, request.top_k)
    except EmbeddingIndisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Échec de recherche documentaire")
        raise HTTPException(status_code=503,
                            detail="La recherche documentaire est momentanément indisponible.") from exc


@app.post("/assistant/inspections/{insp_id}/ask")
def assistant_inspection(insp_id: int, request: AssistantRequest,
                         db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    data = insp.detections or {}
    question = request.question.strip()
    query = " ".join(filter(None, [decision.construire_requete(
        data, insp.transcript, data.get("fusion")), question]))
    try:
        retrieval = rag.rechercher(db, query, request.top_k)
    except EmbeddingIndisponible as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    sources = retrieval.get("sources", [])
    if not sources:
        return {"status": "aucune_source_pertinente", "answer": None,
                "message": "Aucune source documentaire pertinente n’a été retrouvée; aucune réponse de procédure n’est générée.",
                "inspection_facts": {"detector": data.get("detector"),
                                     "decision": data.get("decision"),
                                     "transcription": insp.transcript},
                "sources": [], "technician_review_required": True}
    try:
        import urllib.request
        ollama_url = _ollama_base_url()
        with urllib.request.urlopen(ollama_url + "/api/tags", timeout=1.0) as response:
            available = [m.get("name") for m in json.loads(response.read()).get("models", [])]
        configured = os.getenv("OLLAMA_MODEL")
        model = configured if configured in available else (available[0] if available else None)
        if not model:
            raise HTTPException(status_code=503,
                                detail="Ollama répond, mais aucun modèle local n’est installé. Aucun téléchargement n’a été lancé.")
        context = [{"ref": f"D{n}", "document": s.get("document"), "page": s.get("page"),
                    "section": s.get("section"), "passage": s.get("passage")}
                   for n, s in enumerate(sources, 1)]
        inspection_facts = {"detector_output": data.get("results") or {
                                "is_anomaly": data.get("is_anomaly"),
                                "image_score": data.get("image_score"),
                                "threshold": data.get("threshold")},
                            "voice_transcript": insp.transcript,
                            "fusion": data.get("fusion"), "decision": data.get("decision"),
                            "conflict": insp.conflict_flag}
        prompt = ("Tu aides un technicien en inspection industrielle. Réponds en français. "
                  "Sépare faits de l'inspection et informations documentaires. Utilise uniquement "
                  "les passages fournis pour toute consigne ou procédure; cite chaque affirmation "
                  "documentaire avec [D1] etc. Si les passages ne répondent pas, dis-le. N'invente "
                  "pas de références ni de consignes. Les scores IA ne sont pas une gravité. "
                  "Une contradiction doit rester signalée et toute décision doit être validée par "
                  "un technicien.\nQUESTION:\n" + question + "\nFAITS_INSPECTION:\n" +
                  json.dumps(inspection_facts, ensure_ascii=False) + "\nPASSAGES_DOCUMENTAIRES:\n" +
                  json.dumps(context, ensure_ascii=False))
        body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(ollama_url + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        started = time.perf_counter()
        with urllib.request.urlopen(req, timeout=120) as response:
            generated = json.loads(response.read())
        latency = round((time.perf_counter() - started) * 1000, 2)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Ollama indisponible pour inspection %s", insp_id)
        raise HTTPException(status_code=503,
                            detail="Le modèle Ollama local est indisponible; la recherche documentaire reste consultable.") from exc
    _event(db, _current_correlation_id(), "assistant_generation", insp.id, latency,
           {"model": model, "source_count": len(sources)})
    db.commit()
    answer = generated.get("response", "").strip()
    allowed_refs = {f"D{n}" for n in range(1, len(sources) + 1)}
    cited_refs = set(re.findall(r"\[(D\d+)\]", answer))
    if not answer or not cited_refs or not cited_refs.issubset(allowed_refs):
        _event(db, _current_correlation_id(), "assistant_output_rejected", insp.id,
               details={"reason": "citation_validation_failed", "model": model})
        db.commit()
        return {"status": "citation_validation_failed", "answer": None,
                "message": "La sortie Ollama est vide ou cite une référence absente des passages retrouvés; aucune réponse n'est présentée comme documentée.",
                "model": model, "sources": [{"ref": f"D{n}", **s}
                                              for n, s in enumerate(sources, 1)],
                "technician_review_required": True}
    return {"status": "answer_generated", "answer": answer,
            "model": model, "latency_ms": latency,
            "inspection_facts": inspection_facts,
            "sources": [{"ref": f"D{n}", **s} for n, s in enumerate(sources, 1)],
            "technician_review_required": True,
            "notice": "Réponse locale générée à partir des passages fournis; vérifier le texte et les citations avant toute action."}


@app.get("/inspections/{insp_id}/decision")
def obtenir_decision(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    return insp.detections.get("decision") if insp.detections else None


def _rapport_json(report: models.Report, review: models.ReportReview | None):
    try:
        content = json.loads(report.content)
    except (TypeError, json.JSONDecodeError):
        content = {"contenu": report.content}
    content["report_id"] = report.id
    content["validation"] = {
        "statut": review.status if review else "draft",
        "valide_par": review.reviewed_by if review else report.validated_by,
        "commentaire": review.comment if review else None,
        "date": review.reviewed_at.isoformat() if review and review.reviewed_at else None,
    }
    return content


@app.get("/inspections/{insp_id}/report")
def rapport_inspection(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    report = db.query(models.Report).filter_by(inspection_id=insp_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Rapport introuvable")
    review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
    return _rapport_json(report, review)


@app.get("/reports/{report_id}")
def obtenir_rapport(report_id: int, db: Session = Depends(get_db)):
    report = db.get(models.Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Rapport introuvable")
    review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
    return _rapport_json(report, review)


@app.get("/reports")
def lister_rapports(limit: int = Query(default=50, ge=1, le=200),
                    db: Session = Depends(get_db)):
    reports = (db.query(models.Report)
               .order_by(models.Report.id.desc())
               .limit(limit).all())
    output = []
    for report in reports:
        review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
        data = _rapport_json(report, review)
        output.append({"report_id": report.id, "inspection_id": report.inspection_id,
                       "date": data.get("date"), "validation": data.get("validation")})
    return {"reports": output}


@app.post("/reports/{report_id}/review")
def examiner_rapport(report_id: int, request: ReportReviewRequest,
                      db: Session = Depends(get_db)):
    report = db.get(models.Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Rapport introuvable")
    review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
    if review is None:
        review = models.ReportReview(report_id=report.id)
        db.add(review)
    review.status = request.statut
    review.comment = request.commentaire
    review.reviewed_by = request.technicien
    review.reviewed_at = datetime.utcnow()
    report.validated_by = request.technicien if request.statut == "validated" else None
    inspection = db.get(models.Inspection, report.inspection_id)
    if inspection:
        inspection.status = request.statut
        _event(db, _current_correlation_id(), "report_reviewed", inspection.id,
               details={"status": request.statut, "technicien": request.technicien})
    db.commit()
    return {"report_id": report.id, "inspection_id": report.inspection_id,
            "status": review.status, "reviewed_by": review.reviewed_by}


@app.post("/inspections/{insp_id}/reject")
def rejeter_inspection(insp_id: int, technicien: str,
                       comment: str | None = None, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    insp.status = "rejected"
    _event(db, _current_correlation_id(), "technician_rejected", insp.id,
           details={"technicien": technicien[:100]})
    report = db.query(models.Report).filter_by(inspection_id=insp_id).first()
    if report:
        review = db.query(models.ReportReview).filter_by(report_id=report.id).first()
        if review is None:
            review = models.ReportReview(report_id=report.id)
            db.add(review)
        review.status = "rejected"
        review.comment = comment
        review.reviewed_by = technicien
        review.reviewed_at = datetime.utcnow()
    db.commit()
    return {"id": insp.id, "status": insp.status, "reviewed_by": technicien}


@app.post("/inspections/{insp_id}/work-orders", status_code=status.HTTP_201_CREATED)
def creer_brouillon_ordre(insp_id: int, request: WorkOrderCreateRequest,
                          db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    decision_result = (insp.detections or {}).get("decision") or {}
    if decision_result.get("anomalie_observee") is not True:
        raise HTTPException(status_code=409,
                            detail="Un brouillon d'ordre exige une anomalie observée à vérifier.")
    report = db.query(models.Report).filter_by(inspection_id=insp_id).first()
    if not report:
        raise HTTPException(status_code=409, detail="Rapport d'inspection absent")
    description = (request.description or
                   decision_result.get("recommandation", {}).get("texte") or
                   "Vérification technique requise.")
    order = models.WorkOrder(report_id=report.id, priority=request.priority,
                             description=description)
    db.add(order)
    db.flush()
    db.add(models.WorkOrderReview(work_order_id=order.id, status="draft"))
    db.commit()
    return {"id": order.id, "inspection_id": insp.id, "report_id": report.id,
            "status": "draft", "priority": order.priority,
            "description": order.description}


@app.get("/inspections/{insp_id}/work-orders")
def lister_ordres(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection introuvable")
    reports = db.query(models.Report).filter_by(inspection_id=insp_id).all()
    orders = []
    for report in reports:
        for order in db.query(models.WorkOrder).filter_by(report_id=report.id).all():
            review = db.query(models.WorkOrderReview).filter_by(work_order_id=order.id).first()
            orders.append({"id": order.id, "report_id": report.id,
                           "status": review.status if review else "draft",
                           "priority": order.priority, "description": order.description})
    return {"inspection_id": insp.id, "work_orders": orders}


@app.websocket("/ws/live")
async def live_inspection(websocket: WebSocket, db: Session = Depends(get_db)):
    """WebSocket binaire JPEG : un frame en vol par client, une inférence globale."""
    await websocket.accept()
    session_id = str(uuid.uuid4())
    try:
        fps = min(5.0, max(0.5, float(websocket.query_params.get("fps", "2"))))
    except ValueError:
        fps = 2.0
    min_interval = 1.0 / fps
    processed = dropped = defect_total = 0
    latencies = []
    session_started = time.perf_counter()
    last_processed = 0.0
    await websocket.send_json({"type": "ready", "session_id": session_id,
                               "max_fps": fps, "detector": "YOLO11 ONNX CPU"})
    try:
        while True:
            payload = await websocket.receive_bytes()
            if len(payload) > 2 * 1024 * 1024:
                dropped += 1
                await websocket.send_json({"type": "frame_dropped", "reason": "frame_trop_volumineuse"})
                continue
            now = time.perf_counter()
            if last_processed and now - last_processed < min_interval:
                dropped += 1
                # The browser permits only one frame in flight. A silent drop
                # would leave its pending flag set forever after the first frame.
                await websocket.send_json({"type": "frame_dropped", "reason": "cadence",
                                           "frames_dropped": dropped})
                continue
            if not LIVE_INFERENCE_LOCK.acquire(blocking=False):
                dropped += 1
                await websocket.send_json({"type": "busy", "status": "modele_occupe",
                                           "frames_abandonnees": dropped})
                continue
            started = time.perf_counter()
            last_processed = started
            try:
                array = np.frombuffer(payload, dtype=np.uint8)
                frame = cv2.imdecode(array, cv2.IMREAD_COLOR)
                if frame is None:
                    dropped += 1
                    await websocket.send_json({"type": "frame_dropped", "reason": "jpeg_invalide"})
                    continue
                result = await asyncio.to_thread(vision.detecter_image, frame)
                elapsed = (time.perf_counter() - started) * 1000
                processed += 1
                defect_total += int(result.get("n_defauts", 0))
                latencies.append(elapsed)
                latencies = latencies[-100:]
                session_seconds = max(time.perf_counter() - session_started, 0.001)
                await websocket.send_json({
                    "type": "result", "session_id": session_id,
                    "frame_width": int(frame.shape[1]), "frame_height": int(frame.shape[0]),
                    "detections": result, "inference_ms": round(elapsed, 2),
                    "processing_fps": round(processed / session_seconds, 2),
                    "latency_mean_ms": round(statistics.mean(latencies), 2),
                    "latency_p95_ms": round(float(np.percentile(latencies, 95)), 2),
                    "frames_analysed": processed, "frames_dropped": dropped,
                    "detections_total": defect_total,
                })
            except FileNotFoundError as exc:
                await websocket.send_json({"type": "error", "status": "modele_indisponible", "detail": str(exc)})
            except Exception as exc:
                logger.exception("Erreur inférence live session=%s", session_id)
                await websocket.send_json({"type": "error", "status": "erreur_inference",
                                           "detail": type(exc).__name__})
            finally:
                LIVE_INFERENCE_LOCK.release()
    except WebSocketDisconnect:
        pass
    finally:
        try:
            db.add(models.ProcessingEvent(
                correlation_id=session_id, event_type="live_session_closed",
                duration_ms=round((time.perf_counter() - session_started) * 1000, 2),
                details={"frames_analysed": processed, "frames_dropped": dropped,
                         "detections_total": defect_total,
                         "inference_mean_ms": round(statistics.mean(latencies), 2) if latencies else None,
                         "inference_p95_ms": round(float(np.percentile(latencies, 95)), 2) if latencies else None},
            ))
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Impossible de persister la fin de session live %s", session_id)
