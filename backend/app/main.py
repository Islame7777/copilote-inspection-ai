import json
import hashlib
import base64
import ipaddress
import sqlite3
import logging
import os
import re
import secrets
import asyncio
import csv
import contextvars
import io
import statistics
import threading
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlencode, urlparse
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import redis as redis_client
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, status, Query, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from PIL import Image
import qrcode
import qrcode.constants
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm import Session
from sqlalchemy import text, func

from .db import Base, engine, get_db, SessionLocal
from .config import settings
from . import models
from .schemas import (
    AssistantRequest, DocumentSearchRequest, InspectionCorrectionRequest, PieceType,
    ReportReviewRequest, WorkOrderCreateRequest, VoiceCommandExecutionRequest,
    VoiceCommandParseRequest, ArchiveInspectionsRequest,
)
from . import vision
from . import patchcore
from . import object_learning
from . import voice
from . import fusion
from . import decision, rag
from . import embeddings
from . import voice_commands
from . import data_quality
from .embeddings import EmbeddingIndisponible


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Vistara Industria | Copilote d'inspection industrielle",
              lifespan=lifespan)

def _local_host(host_header: str) -> bool:
    """Allow only loopback authorities and the Compose backend port (DNS rebinding defense)."""
    try:
        parsed = urlparse("//" + host_header)
        hostname = parsed.hostname
        port = parsed.port
        if (not hostname or parsed.username or parsed.password or parsed.path or parsed.query
                or parsed.fragment or port not in (None, 8000)):
            return False
        if hostname.casefold() in ("localhost", "backend"):
            return True
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _origin_matches(origin: str, host: str, scheme: str) -> bool:
    try:
        parsed = urlparse(origin)
        return (parsed.scheme.casefold() == scheme.casefold()
                and parsed.netloc.casefold() == host.casefold()
                and not parsed.username and not parsed.password
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment)
    except ValueError:
        return False
logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
LIVE_INFERENCE_LOCK = threading.Lock()
MOBILE_SESSIONS: dict[str, dict] = {}
MOBILE_SESSIONS_LOCK = threading.Lock()
MOBILE_SESSION_TTL_SECONDS = 900
MOBILE_PUBLIC_BASE_URL = os.getenv("MOBILE_PUBLIC_BASE_URL", "").strip().rstrip("/")
REQUEST_CORRELATION_ID = contextvars.ContextVar("request_correlation_id", default=None)

UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_BYTES = rag.MAX_DOCUMENT_BYTES
VISTARA_LOGO_NAME = "Logo technologique Vistara Industria.png"
_METRICS_LOCK = threading.Lock()
_HTTP_METRICS: dict[tuple[str, str, int], list[float]] = {}
_MODEL_METRICS: dict[tuple[str, str, str], list[float]] = {}
_PIPELINE_METRICS: dict[str, list[float]] = {}
_VOICE_METRICS: dict[str, list[float]] = {}
_STAGE_METRICS: dict[tuple[str, str], list[float]] = {}
_DETECTION_TOTALS: dict[str, int] = {}
_PATCHCORE_SCORE_HISTOGRAMS: dict[str, dict] = {}
_RAG_METRICS: dict[str, list[float]] = {}
_HISTOGRAMS: dict[tuple[str, tuple[str, ...]], dict] = {}
_DEPENDENCY_STATUS = {"postgresql": 0, "redis": 0}
_DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _record_metric(store, key, duration_s: float):
    with _METRICS_LOCK:
        metric = store.setdefault(key, [0.0, 0.0])
        metric[0] += 1
        metric[1] += max(0.0, duration_s)


def _record_histogram(name: str, labels: tuple[str, ...], value: float,
                      buckets: tuple[float, ...] = _DURATION_BUCKETS):
    if not np.isfinite(value) or value < 0:
        return
    key = (name, labels)
    with _METRICS_LOCK:
        histogram = _HISTOGRAMS.setdefault(key, {
            "count": 0, "sum": 0.0, "buckets": [0] * len(buckets),
        })
        histogram["count"] += 1
        histogram["sum"] += value
        for index, upper_bound in enumerate(buckets):
            if value <= upper_bound:
                histogram["buckets"][index] += 1


def _record_inference(model: str, model_version: str, outcome: str,
                      duration_s: float):
    key = (model, model_version, outcome)
    _record_metric(_MODEL_METRICS, key, duration_s)
    _record_histogram("vistara_model_inference_duration_seconds", key, duration_s)


def _record_stage(stage: str, outcome: str, duration_s: float):
    key = (stage, outcome)
    _record_metric(_STAGE_METRICS, key, duration_s)
    _record_histogram("vistara_pipeline_stage_duration_seconds", key, duration_s)


def _record_rag(outcome: str, duration_s: float):
    _record_metric(_RAG_METRICS, outcome, duration_s)
    _record_histogram("vistara_rag_search_duration_seconds", (outcome,), duration_s)


def _render_histograms(rows: list[str], name: str, label_names: tuple[str, ...],
                       snapshots: list[tuple[tuple[str, ...], dict]],
                       buckets: tuple[float, ...] = _DURATION_BUCKETS):
    rows.extend([f"# HELP {name} Observed duration or score distribution.",
                 f"# TYPE {name} histogram"])
    for labels, histogram in snapshots:
        label_prefix = ",".join(f'{label}="{value}"'
                                for label, value in zip(label_names, labels))
        for upper_bound, bucket_count in zip(buckets, histogram["buckets"]):
            suffix = f",{label_prefix}" if label_prefix else ""
            rows.append(f'{name}_bucket{{le="{upper_bound}"{suffix}}} {bucket_count}')
        suffix = f",{label_prefix}" if label_prefix else ""
        rows.append(f'{name}_bucket{{le="+Inf"{suffix}}} {histogram["count"]}')
        rows.append(f'{name}_sum{{{label_prefix}}} {histogram["sum"]:.9f}' if label_prefix
                    else f'{name}_sum {histogram["sum"]:.9f}')
        rows.append(f'{name}_count{{{label_prefix}}} {histogram["count"]}' if label_prefix
                    else f'{name}_count {histogram["count"]}')


def _dependency_status() -> dict[str, int]:
    status = {"postgresql": 0, "redis": 0}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        status["postgresql"] = 1
    except Exception:
        pass
    client = None
    try:
        client = redis_client.Redis.from_url(
            settings.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5,
            health_check_interval=0,
        )
        status["redis"] = int(bool(client.ping()))
    except Exception:
        pass
    finally:
        if client is not None:
            client.close()
    return status


def _container_resource_snapshot() -> dict[str, float]:
    """Read Linux cgroup-v2 counters for this container, not Windows host totals."""
    values = {}
    try:
        cpu_stat = Path("/sys/fs/cgroup/cpu.stat")
        if cpu_stat.is_file():
            fields = dict(line.split(maxsplit=1) for line in cpu_stat.read_text().splitlines()
                          if len(line.split(maxsplit=1)) == 2)
            if "usage_usec" in fields:
                values["cpu_usage_seconds_total"] = int(fields["usage_usec"]) / 1_000_000
    except (OSError, ValueError):
        pass
    try:
        memory_current = Path("/sys/fs/cgroup/memory.current")
        memory_max = Path("/sys/fs/cgroup/memory.max")
        if memory_current.is_file():
            values["memory_bytes"] = int(memory_current.read_text().strip())
        if memory_max.is_file() and memory_max.read_text().strip() != "max":
            values["memory_limit_bytes"] = int(memory_max.read_text().strip())
    except (OSError, ValueError):
        pass
    return values


@lru_cache(maxsize=32)
def _sha256_model_file(path: str, size: int, modified_ns: int) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as model_file:
        for block in iter(lambda: model_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _artifact_sha256(path: Path) -> str | None:
    try:
        stat_result = path.stat()
        if not path.is_file():
            return None
        return _sha256_model_file(str(path.resolve()), stat_result.st_size,
                                  stat_result.st_mtime_ns)
    except OSError:
        return None


def _model_provenance(piece_type: PieceType) -> dict:
    if piece_type == PieceType.metal_nut:
        name = "patchcore-metal_nut"
        engine = "pytorch"
        files = {"backbone": patchcore.BACKBONE_PATH,
                 "coreset": patchcore.CORESET_PATH}
    else:
        name = "yolo11"
        engine = "onnxruntime-cpu"
        files = {"model": Path(vision.MODEL_PATH)}
    hashes = {label: _artifact_sha256(path) for label, path in files.items()}
    if all(hashes.values()):
        manifest = json.dumps(hashes, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(manifest.encode("utf-8")).hexdigest()
    else:
        digest = None
    return {"name": name, "version": f"sha256:{digest}" if digest else "unavailable",
            "sha256": digest, "artifact_sha256": hashes, "engine": engine,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat()}


def _transcrire_mesure(path: str) -> dict:
    started = time.perf_counter()
    try:
        result = voice.transcrire(path)
    except voice.VoixIndisponible:
        duration = time.perf_counter() - started
        _record_metric(_VOICE_METRICS, "unavailable", duration)
        _record_histogram("vistara_transcription_duration_seconds", ("unavailable",), duration)
        _record_stage("whisper_transcription", "unavailable", duration)
        raise
    except Exception:
        duration = time.perf_counter() - started
        _record_metric(_VOICE_METRICS, "error", duration)
        _record_histogram("vistara_transcription_duration_seconds", ("error",), duration)
        _record_stage("whisper_transcription", "error", duration)
        raise
    outcome = result.get("statut", "ok")
    if outcome not in {"ok", "incertain", "vide"}:
        outcome = "error"
    duration = time.perf_counter() - started
    _record_metric(_VOICE_METRICS, outcome, duration)
    _record_histogram("vistara_transcription_duration_seconds", (outcome,), duration)
    _record_stage("whisper_transcription", outcome, duration)
    return result


def _rechercher_rag_mesure(db: Session, query: str, top_k: int = 5) -> dict:
    started = time.perf_counter()
    outcome = "error"
    try:
        result = rag.rechercher(db, query, top_k)
        outcome = ("success" if result.get("statut") == "sources_trouvees"
                   else "no_source" if result.get("statut") in {
                       "aucune_source", "aucune_source_pertinente"}
                   else "error")
        return result
    finally:
        duration = time.perf_counter() - started
        _record_rag(outcome, duration)
        _record_stage("rag_search", outcome, duration)


def _mobile_token_from_path(path: str) -> str | None:
    match = re.fullmatch(r"/(?:mobile|ws/mobile/(?:phone|control))/([A-Za-z0-9_-]{43})", path)
    return match.group(1) if match else None


def _get_mobile_session(token: str | None) -> dict | None:
    if not token:
        return None
    with MOBILE_SESSIONS_LOCK:
        session = MOBILE_SESSIONS.get(token)
        if not session or session["expires_at"] <= time.monotonic():
            MOBILE_SESSIONS.pop(token, None)
            return None
        return session


def _validated_mobile_public_base(value: str) -> tuple[str, str] | None:
    """Accept only an explicit HTTPS Quick Tunnel origin; forwarded headers are never used."""
    if not value:
        return None
    try:
        parsed = urlparse(value)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port
                or parsed.path or parsed.query or parsed.fragment
                or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com", host, re.I)):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=503, detail="MOBILE_PUBLIC_BASE_URL doit être une origine HTTPS trycloudflare.com valide.")
    return f"https://{host.lower()}", host.lower()


@app.middleware("http")
async def local_origin_protection(request: Request, call_next):
    """Keep HTTP local, with one session-bound phone-page exception through Nginx."""
    host = request.headers.get("host", "")
    if _local_host(host):
        origin = request.headers.get("origin")
        if origin is not None and not _origin_matches(origin, host, request.url.scheme):
            return JSONResponse(status_code=403, content={"detail": "Origine externe refusée."})
        return await call_next(request)
    if mobile_gateway_guard(request):
        return await call_next(request)
    return JSONResponse(status_code=403, content={"detail": "Hôte local invalide."})


def mobile_gateway_guard(request: Request) -> bool:
    """Normalize only session-bound mobile page, status and analysis requests."""
    match = re.fullmatch(r"/mobile/([A-Za-z0-9_-]{43})(?:/(status|analyze))?", request.url.path)
    if not match or (request.method, match.group(2)) not in {
            ("GET", None), ("GET", "status"), ("POST", "analyze")}:
        return False
    token = match.group(1)
    host = request.headers.get("host", "")
    session = _get_mobile_session(token)
    origin = request.headers.get("origin", "")
    if (not session or host.casefold() != session["gateway_host"].casefold()
            or (origin and origin.casefold() != session["gateway_origin"].casefold())):
        return False
    # local_origin_protection owns the allow decision and normalizes the request
    # before the route runs. No forwarded header participates in this decision.
    request.scope["headers"] = [
        (key, value) for key, value in request.scope["headers"]
        if key.lower() not in (b"host", b"origin", b"x-forwarded-host", b"x-forwarded-proto")
    ] + [(b"host", b"localhost:8000")]
    return True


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
    """Expose bounded counters, gauges and bucketed histograms without user data."""
    dependency_status = _dependency_status()
    resources = _container_resource_snapshot()
    with _METRICS_LOCK:
        snapshot = [(key, values[:]) for key, values in _HTTP_METRICS.items()]
        model_snapshot = [(key, values[:]) for key, values in _MODEL_METRICS.items()]
        pipeline_snapshot = [(key, values[:]) for key, values in _PIPELINE_METRICS.items()]
        voice_snapshot = [(key, values[:]) for key, values in _VOICE_METRICS.items()]
        stage_snapshot = [(key, values[:]) for key, values in _STAGE_METRICS.items()]
        rag_snapshot = [(key, values[:]) for key, values in _RAG_METRICS.items()]
        detection_snapshot = dict(_DETECTION_TOTALS)
        histogram_snapshot = [(key, {"count": value["count"], "sum": value["sum"],
                                    "buckets": value["buckets"][:]})
                              for key, value in _HISTOGRAMS.items()]
    rows = ["# HELP vistara_http_requests_total HTTP requests handled by this process.",
            "# TYPE vistara_http_requests_total counter",
            "# HELP vistara_model_inferences_total Model inference calls.",
            "# TYPE vistara_model_inferences_total counter",
            "# HELP vistara_yolo_detections_total YOLO detections returned by successful inferences.",
            "# TYPE vistara_yolo_detections_total counter",
            "# HELP vistara_inspection_pipeline_total End-to-end inspection pipeline calls.",
            "# TYPE vistara_inspection_pipeline_total counter",
            "# HELP vistara_pipeline_stage_total Instrumented pipeline stage calls.",
            "# TYPE vistara_pipeline_stage_total counter",
            "# HELP vistara_transcriptions_total Faster-Whisper transcription calls.",
            "# TYPE vistara_transcriptions_total counter",
            "# HELP vistara_rag_searches_total RAG retrieval calls by bounded outcome.",
            "# TYPE vistara_rag_searches_total counter",
            "# HELP vistara_dependency_up PostgreSQL and Redis dependency reachability (1=up).",
            "# TYPE vistara_dependency_up gauge",
            "# HELP vistara_container_cpu_usage_seconds_total Cgroup CPU time for this backend container.",
            "# TYPE vistara_container_cpu_usage_seconds_total counter",
            "# HELP vistara_container_memory_bytes Current cgroup memory for this backend container.",
            "# TYPE vistara_container_memory_bytes gauge",
            "# HELP vistara_container_memory_limit_bytes Cgroup memory limit for this backend container.",
            "# TYPE vistara_container_memory_limit_bytes gauge"]
    for (method, route, status_code), (count, duration) in snapshot:
        labels = f'method="{method}",route="{route}",status="{status_code}"'
        rows.append(f"vistara_http_requests_total{{{labels}}} {int(count)}")
        rows.append(f"vistara_http_request_duration_seconds_sum{{{labels}}} {duration:.6f}")
    for (model, model_version, outcome), (count, duration) in model_snapshot:
        labels = f'model="{model}",model_version="{model_version}",outcome="{outcome}"'
        rows.append(f"vistara_model_inferences_total{{{labels}}} {int(count)}")
    for model_version, count in detection_snapshot.items():
        rows.append(f'vistara_yolo_detections_total{{model_version="{model_version}"}} {count}')
    for outcome, (count, _duration) in pipeline_snapshot:
        labels = f'outcome="{outcome}"'
        rows.append(f"vistara_inspection_pipeline_total{{{labels}}} {int(count)}")
    for (stage, outcome), (count, _duration) in stage_snapshot:
        rows.append(f'vistara_pipeline_stage_total{{stage="{stage}",outcome="{outcome}"}} {int(count)}')
    for outcome, (count, duration) in voice_snapshot:
        labels = f'outcome="{outcome}"'
        rows.append(f"vistara_transcriptions_total{{{labels}}} {int(count)}")
    for outcome, (count, _duration) in rag_snapshot:
        rows.append(f'vistara_rag_searches_total{{outcome="{outcome}"}} {int(count)}')
    for dependency, up in dependency_status.items():
        rows.append(f'vistara_dependency_up{{dependency="{dependency}"}} {up}')
    if "cpu_usage_seconds_total" in resources:
        rows.append("vistara_container_cpu_usage_seconds_total " +
                    f'{resources["cpu_usage_seconds_total"]:.6f}')
    if "memory_bytes" in resources:
        rows.append(f'vistara_container_memory_bytes {resources["memory_bytes"]:.0f}')
    if "memory_limit_bytes" in resources:
        rows.append(f'vistara_container_memory_limit_bytes {resources["memory_limit_bytes"]:.0f}')
    for name in ("vistara_model_inference_duration_seconds",
                 "vistara_inspection_pipeline_duration_seconds",
                 "vistara_pipeline_stage_duration_seconds",
                 "vistara_transcription_duration_seconds",
                 "vistara_rag_search_duration_seconds",
                 "vistara_patchcore_anomaly_score"):
        label_names = {
            "vistara_model_inference_duration_seconds": ("model", "model_version", "outcome"),
            "vistara_inspection_pipeline_duration_seconds": ("outcome",),
            "vistara_pipeline_stage_duration_seconds": ("stage", "outcome"),
            "vistara_transcription_duration_seconds": ("outcome",),
            "vistara_rag_search_duration_seconds": ("outcome",),
            "vistara_patchcore_anomaly_score": ("model_version",),
        }[name]
        buckets = ((0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0)
                   if name == "vistara_patchcore_anomaly_score" else _DURATION_BUCKETS)
        samples = [(labels, histogram) for (metric_name, labels), histogram
                   in histogram_snapshot if metric_name == name]
        _render_histograms(rows, name, label_names, samples, buckets)
    return StreamingResponse(iter(["\n".join(rows) + "\n"]), media_type="text/plain; version=0.0.4; charset=utf-8")


def _ollama_base_url():
    base = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in {"host.docker.internal", "127.0.0.1", "localhost"}:
        raise ValueError("Ollama doit être un service HTTP local; hôte externe refusé.")
    return base


@app.post("/mobile/sessions")
def create_mobile_session(payload: dict):
    public_base = _validated_mobile_public_base(MOBILE_PUBLIC_BASE_URL)
    if public_base:
        phone_url, gateway_origin = public_base[0], public_base[0]
        # cloudflared uses the local service URL as the origin Host unless an
        # httpHostHeader override is configured. The loopback listener is exact
        # and not reachable from the phone or the LAN.
        gateway_host = "127.0.0.1:8080"
        phone_host = None
    else:
        raw_host = str(payload.get("phone_host", "")).strip()
        try:
            address = ipaddress.ip_address(raw_host)
        except ValueError:
            raise HTTPException(status_code=422, detail="Saisissez l’IPv4 privée du PC pour le mode LAN, ou démarrez le script Cloudflare Quick Tunnel.")
        if not isinstance(address, ipaddress.IPv4Address) or not address.is_private or address.is_loopback:
            raise HTTPException(status_code=422, detail="Adresse IPv4 privée du PC requise.")
        phone_url = f"https://{address}:8443"
        gateway_origin = phone_url
        gateway_host = f"{address}:8443"
        phone_host = str(address)
    now = time.monotonic()
    token = secrets.token_urlsafe(32)
    with MOBILE_SESSIONS_LOCK:
        for key in [key for key, value in MOBILE_SESSIONS.items() if value["expires_at"] <= now]:
            MOBILE_SESSIONS.pop(key, None)
        if len(MOBILE_SESSIONS) >= 8:
            raise HTTPException(status_code=429, detail="Trop de sessions téléphone actives.")
        station_name = str(payload.get("station_name", "")).strip()[:200] or None
        MOBILE_SESSIONS[token] = {"expires_at": now + MOBILE_SESSION_TTL_SECONDS,
                                  "id": str(uuid.uuid4()),
                                  "station_name": station_name,
                                  "phone_url": phone_url,
                                  "phone_host": phone_host, "gateway_host": gateway_host,
                                  "gateway_origin": gateway_origin, "phone": None, "control": None,
                                  "camera_connected": False,
                                  "latest_frame": None, "frames": 0, "paused": False,
                                  "training": None, "inspection_object": None,
                                  "capture_requested_id": None,
                                  "verdicts": 0, "defects": 0}
    return {"token": token, "url": f"{phone_url}/mobile/{token}",
            "qr_url": f"/mobile/sessions/{token}/qr.png",
            "connection_mode": "cloudflare" if public_base else "lan",
            "expires_in": MOBILE_SESSION_TTL_SECONDS}


@app.get("/mobile/sessions/{token}/status")
def mobile_session_status(token: str):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    return {"session_id": session["id"], "station_name": session.get("station_name"),
            "phone_connected": session.get("phone") is not None,
            "camera_connected": bool(session.get("camera_connected")),
            "desktop_connected": session.get("control") is not None,
            "camera_frames_received": int(session.get("frames", 0)),
            "inspection_active": bool(session.get("inspection_object") or session.get("training")),
            "stream_requested": bool(session.get("inspection_object") or session.get("training")),
            "paused": bool(session.get("paused"))}


@app.get("/mobile/{token}/status", include_in_schema=False)
def mobile_public_session_status(token: str):
    return mobile_session_status(token)


@app.post("/mobile/{token}/analyze", include_in_schema=False)
def mobile_analyze_selected_photo(token: str, image: UploadFile = File(...),
                                  piece_type: PieceType = Form(PieceType.surface_acier),
                                  equipment_name: str | None = Form(None),
                                  db: Session = Depends(get_db)):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    result = create_inspection(image=image, audio=None, piece_type=piece_type,
        equipment_name=(equipment_name or session.get("station_name")),
        description="Analyse envoyée depuis la galerie mobile Vistara.",
        provenance="non_verifiee", image_source="operateur", dataset_label=None,
        dataset_split=None, db=db)
    db.add(models.ProcessingEvent(correlation_id=session["id"],
        inspection_id=result["id"], event_type="mobile_photo_analyzed",
        details={"inspection_id": result["id"], "detector": result["detections"].get("detector")}))
    db.commit()
    detections = dict(result["detections"])
    defects = (detections.get("results") or {}).get("defauts") or []
    defect_guidance = []
    if detections.get("detector") == "YOLO11":
        class_names = list(dict.fromkeys(
            str(defect.get("classe", "")).strip() for defect in defects
            if isinstance(defect, dict) and str(defect.get("classe", "")).strip()))
        for class_name in class_names:
            try:
                guidance = _rechercher_rag_mesure(db,
                    f"Défaut de surface acier {class_name}: causes possibles et actions correctives documentées.",
                    top_k=3)
            except Exception:
                logger.exception("RAG mobile indisponible pour la classe %s", class_name)
                guidance = {"statut": "erreur", "sources": [],
                            "message": "Recherche documentaire indisponible."}
            defect_guidance.append({"classe": class_name, "guidance": guidance})
        detections["mobile_defect_guidance"] = defect_guidance
        inspection = db.get(models.Inspection, result["id"])
        if inspection:
            inspection.detections = detections
            flag_modified(inspection, "detections")
            result["detections"] = detections
        db.commit()
    anomaly = bool(detections.get("is_anomaly")) or detections.get("prediction") == "anomaly" or bool(defects)
    session["verdicts"] += 1
    session["defects"] += int(anomaly)
    score = detections.get("image_score")
    if score is None and defects:
        score = max((item.get("confiance") for item in defects
                     if isinstance(item.get("confiance"), (int, float))), default=None)
    control_loop = session.get("control_loop")
    if session.get("control") and control_loop and control_loop.is_running():
        asyncio.run_coroutine_threadsafe(_mobile_control_send(session, {
            "type": "mobile_inspection_result", "inspection_id": result["id"],
            "detector": result["detections"].get("detector"),
            "detections": result["detections"], "status": result.get("status"),
            "anomaly": anomaly, "score": score, "verdicts": session["verdicts"],
            "defects": session["defects"],
            "image_url": f"/mobile/sessions/{token}/captures/{result['id']}/image",
        }), control_loop)
    return result


@app.get("/mobile/sessions/{token}/qr.png", include_in_schema=False)
def mobile_session_qr(token: str):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=404, detail="Invitation téléphone expirée ou révoquée.")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=3)
    qr.add_data(f"{session['phone_url']}/mobile/{token}")
    qr.make(fit=True)
    image = qr.make_image(fill_color="#3A1F3D", back_color="#FBF7EF")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return Response(stream.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "no-store, max-age=0"})


@app.delete("/mobile/sessions/{token}")
def revoke_mobile_session(token: str):
    with MOBILE_SESSIONS_LOCK:
        existed = MOBILE_SESSIONS.pop(token, None) is not None
    return {"revoked": existed}


@app.post("/mobile/sessions/{token}/false-alert")
def mobile_false_alert(token: str, payload: dict, db: Session = Depends(get_db)):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    if not isinstance(payload.get("score"), (int, float)) or not isinstance(payload.get("threshold"), (int, float)):
        raise HTTPException(status_code=422, detail="Score et seuil sont requis.")
    db.add(models.ProcessingEvent(correlation_id=session["id"], event_type="line_false_alert_confirmed",
        details={"object_id": str(payload.get("object_id", ""))[:50], "score": float(payload["score"]),
                 "threshold": float(payload["threshold"]), "confirmation": "operateur"}))
    db.commit()
    return {"saved": True, "message": "Fausse alerte tracée comme confirmation humaine."}


@app.post("/mobile/sessions/{token}/human-review")
def mobile_human_review(token: str, payload: dict, db: Session = Depends(get_db)):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    verdict = payload.get("verdict")
    if verdict not in {"normal", "anomaly"}:
        raise HTTPException(status_code=422, detail="Verdict humain invalide.")
    db.add(models.ProcessingEvent(correlation_id=session["id"], event_type="line_human_vs_ai_review",
        details={"object_id": str(payload.get("object_id", ""))[:50],
                 "human_verdict": verdict, "model_verdict": str(payload.get("model_verdict", ""))[:20],
                 "score": payload.get("score"), "threshold": payload.get("threshold")}))
    db.commit()
    return {"saved": True, "human_verdict": verdict, "model_verdict": payload.get("model_verdict")}


@app.get("/mobile/sessions/{token}/captures")
def mobile_session_captures(token: str, db: Session = Depends(get_db)):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    events = (db.query(models.ProcessingEvent)
              .filter(models.ProcessingEvent.correlation_id == session["id"],
                      models.ProcessingEvent.event_type.in_(("line_piece_captured", "mobile_photo_analyzed")))
              .order_by(models.ProcessingEvent.id.asc()).all())
    rows = []
    for event in events:
        details = event.details or {}
        inspection_id = event.inspection_id or details.get("inspection_id")
        if event.event_type == "mobile_photo_analyzed":
            inspection = db.get(models.Inspection, inspection_id)
            if not inspection:
                continue
            detections = inspection.detections or {}
            detector = detections.get("detector", "Analyse")
            results = detections.get("results") or {}
            defects = results.get("defauts") or []
            is_patchcore_anomaly = bool(detections.get("is_anomaly")) or detections.get("prediction") == "anomaly"
            score = detections.get("image_score")
            if score is None and defects:
                score = max((item.get("confiance") for item in defects
                             if isinstance(item.get("confiance"), (int, float))), default=None)
            context = (db.query(models.InspectionContext)
                       .filter_by(inspection_id=inspection_id).first())
            rows.append({"inspection_id": inspection_id,
                         "object_name": context.equipment_name if context else "Pièce mobile",
                         "detector": detector, "defect_count": len(defects),
                         "score": score, "threshold": detections.get("threshold"),
                         "verdict": "anomaly" if is_patchcore_anomaly or defects else "normal",
                         "occurred_at": event.occurred_at.isoformat() if event.occurred_at else None,
                         "image_url": f"/mobile/sessions/{token}/captures/{inspection_id}/image"})
            continue
        rows.append({"inspection_id": details.get("inspection_id"),
                     "object_id": details.get("object_id"),
                     "object_name": details.get("object_name"),
                     "score": details.get("score"), "threshold": details.get("threshold"),
                     "verdict": details.get("verdict"), "detector": details.get("detector", "PatchCore"),
                     "defect_count": int(details.get("verdict") == "anomaly"),
                     "occurred_at": event.occurred_at.isoformat() if event.occurred_at else None,
                     "image_url": f"/mobile/sessions/{token}/captures/{details.get('inspection_id')}/image"})
    return {"captures": rows}


@app.get("/mobile/sessions/{token}/captures/{inspection_id}/image", include_in_schema=False)
def mobile_session_capture_image(token: str, inspection_id: int, db: Session = Depends(get_db)):
    session = _get_mobile_session(token)
    if not session:
        raise HTTPException(status_code=410, detail="Invitation téléphone expirée.")
    event = (db.query(models.ProcessingEvent)
             .filter(models.ProcessingEvent.correlation_id == session["id"],
                     models.ProcessingEvent.inspection_id == inspection_id,
                     models.ProcessingEvent.event_type.in_(("line_piece_captured", "mobile_photo_analyzed")))
             .first())
    inspection = db.get(models.Inspection, inspection_id) if event else None
    if not event or not inspection:
        raise HTTPException(status_code=404, detail="Capture introuvable pour cette session.")
    path = Path(inspection.image_path).resolve()
    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Capture introuvable.")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Fichier de capture absent.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


def _persist_line_capture(session: dict, payload: bytes, result: dict) -> dict:
    capture_dir = UPLOAD_DIR / "line" / session["id"]
    capture_dir.mkdir(parents=True, exist_ok=True)
    image_path = capture_dir / f"{uuid.uuid4().hex}.jpg"
    image_path.write_bytes(payload)
    db = SessionLocal()
    try:
        detections = {"detector": "PatchCore ResNet18 (mémoire dédiée)",
                      "object_id": result["object_id"], "object_name": result["object_name"],
                      "score": float(result["score"]), "threshold": float(result["threshold"]),
                      "verdict": result["verdict"]}
        inspection = models.Inspection(image_path=str(image_path), detections=detections,
                                       status="pending", provenance="non_verifiee")
        db.add(inspection)
        db.flush()
        db.add(models.InspectionContext(inspection_id=inspection.id,
            equipment_name=result["object_name"],
            details={"source": "ligne_mobile", "object_id": result["object_id"]}))
        _event(db, session["id"], "line_piece_captured", inspection.id,
               details={**detections, "inspection_id": inspection.id, "image_path": str(image_path)})
        db.commit()
        return {"inspection_id": inspection.id, **detections}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@app.get("/patchcore/objects")
def patchcore_objects():
    return {"objects": object_learning.list_objects(), "model_family": "PatchCore ResNet18"}


@app.delete("/patchcore/objects/{object_id}")
def delete_patchcore_object(object_id: str):
    with MOBILE_SESSIONS_LOCK:
        active_sessions = list(MOBILE_SESSIONS.values())
    if any(session.get("inspection_object") == object_id or
           (session.get("training") or {}).get("object_id") == object_id
           for session in active_sessions):
        raise HTTPException(status_code=409,
                            detail="Cette mémoire est utilisée par une session active. Arrêtez-la avant suppression.")
    try:
        deleted = object_learning.delete_object_memory(object_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Mémoire d’apprentissage introuvable.")
    return {"deleted": True, "object_id": object_id}


async def _mobile_control_send(session: dict, payload, binary: bool = False):
    control = session.get("control")
    if not control:
        return
    lock = session.get("control_send_lock")
    if lock is None:
        lock = session.setdefault("control_send_lock", asyncio.Lock())
    async with lock:
        if binary:
            await control.send_bytes(payload)
        else:
            await control.send_json(payload)


@app.get("/mobile/{token}", response_class=HTMLResponse, include_in_schema=False)
def mobile_camera_page(token: str):
    if not _get_mobile_session(token):
        raise HTTPException(status_code=410, detail="Cette invitation téléphone a expiré.")
    html = (STATIC_DIR / "mobile.html").read_text(encoding="utf-8")
    session = _get_mobile_session(token)
    html = html.replace("__VISTARA_TOKEN__", json.dumps(token))
    station_json = json.dumps(session.get("station_name") or "Station non renseignée").replace("<", "\\u003c")
    html = html.replace("__VISTARA_STATION__", station_json)
    return HTMLResponse(html)


@app.websocket("/ws/mobile/phone/{token}")
async def mobile_phone_socket(websocket: WebSocket, token: str):
    session = _get_mobile_session(token)
    host, origin = websocket.headers.get("host", ""), websocket.headers.get("origin", "")
    if (not session or host.casefold() != session["gateway_host"].casefold()
            or origin.casefold() != session["gateway_origin"].casefold()):
        await websocket.close(code=4403, reason="Invitation téléphone invalide")
        return
    await websocket.accept()
    session["phone"] = websocket
    try:
        await websocket.send_json({"type": "ready", "fps": 3})
        while True:
            if not _get_mobile_session(token):
                await websocket.send_json({"type": "expired"})
                await websocket.close(code=4408, reason="Invitation expirée")
                break
            incoming = await websocket.receive()
            if incoming.get("type") == "websocket.disconnect":
                break
            if incoming.get("text") is not None:
                try:
                    message = json.loads(incoming["text"])
                except (TypeError, json.JSONDecodeError):
                    continue
                if message.get("type") == "camera_state":
                    session["camera_connected"] = bool(message.get("connected"))
                    await _mobile_control_send(session, {"type": "camera_status",
                        "connected": session["camera_connected"]})
                continue
            payload = incoming.get("bytes")
            if payload is None:
                continue
            if len(payload) > 2 * 1024 * 1024:
                await websocket.send_json({"type": "frame_ack", "accepted": False, "reason": "jpeg_trop_volumineux"})
                continue
            if not session.get("camera_connected"):
                session["camera_connected"] = True
            session["latest_frame"] = payload
            session["frames"] += 1
            control = session.get("control")
            if control and not session["paused"]:
                try:
                    await _mobile_control_send(session, payload, binary=True)
                except Exception:
                    session["control"] = None
            object_id = session.get("inspection_object")
            if control and object_id and not session["paused"]:
                if not LIVE_INFERENCE_LOCK.acquire(blocking=False):
                    await websocket.send_json({"type": "frame_ack", "accepted": True})
                    await _mobile_control_send(session, {"type": "busy", "message": "Une inférence est déjà en cours."})
                    continue
                try:
                    result = await asyncio.to_thread(
                        object_learning.inspect_object, payload, object_id,
                        str(patchcore.OUTPUT_DIR / "mobile" / object_id))
                    heatmap_png = result.pop("heatmap_png")
                    session["verdicts"] += 1
                    session["defects"] += int(result["verdict"] == "anomaly")
                    await _mobile_control_send(session, {"type": "inspection_result", **result,
                        "verdicts": session["verdicts"], "defects": session["defects"],
                        "heatmap": base64.b64encode(heatmap_png).decode("ascii")})
                    capture_id = session.get("capture_requested_id")
                    if capture_id:
                        session["capture_requested_id"] = None
                        quality = object_learning.image_quality(payload)
                        if not quality["accepted"]:
                            await _mobile_control_send(session, {"type": "capture_rejected", **quality})
                        else:
                            try:
                                saved = await asyncio.to_thread(_persist_line_capture, session, payload, result)
                                await _mobile_control_send(session, {"type": "piece_captured", **saved})
                                await _mobile_control_send(session, payload, binary=True)
                            except Exception as exc:
                                logger.exception("Could not persist a captured line inspection")
                                await _mobile_control_send(session, {"type": "error",
                                    "message": "Capture analysée, mais non enregistrée en base : " + str(exc)[:180]})
                except Exception as exc:
                    session["capture_requested_id"] = None
                    await _mobile_control_send(session, {"type": "error", "message": str(exc)[:250]})
                finally:
                    LIVE_INFERENCE_LOCK.release()
            await websocket.send_json({"type": "frame_ack", "accepted": True})
    except WebSocketDisconnect:
        pass
    finally:
        if session.get("phone") is websocket:
            session["phone"] = None
            session["camera_connected"] = False
            session["capture_requested_id"] = None
            try:
                await _mobile_control_send(session, {"type": "camera_status", "connected": False})
                await _mobile_control_send(session, {"type": "phone_disconnected"})
            except Exception:
                session["control"] = None


@app.websocket("/ws/mobile/control/{token}")
async def mobile_control_socket(websocket: WebSocket, token: str):
    session = _get_mobile_session(token)
    host, origin = websocket.headers.get("host", ""), websocket.headers.get("origin", "")
    scheme = "https" if websocket.url.scheme == "wss" else "http"
    if not session or not _local_host(host) or not _origin_matches(origin, host, scheme):
        await websocket.close(code=4403, reason="Session locale invalide")
        return
    if session.get("control"):
        await websocket.close(code=4409, reason="Écran de contrôle déjà connecté")
        return
    await websocket.accept()
    session["control"] = websocket
    session["control_loop"] = asyncio.get_running_loop()
    session["control_send_lock"] = asyncio.Lock()
    try:
        await _mobile_control_send(session, {"type": "ready", "frames": session["frames"],
            "verdicts": session["verdicts"], "defects": session["defects"]})
        if session.get("phone"):
            await _mobile_control_send(session, {"type": "phone_connected"})
        while True:
            command = await websocket.receive_json()
            kind = command.get("type")
            if kind == "pause":
                session["paused"] = bool(command.get("paused"))
                await _mobile_control_send(session, {"type": "paused", "paused": session["paused"]})
            elif kind == "status":
                await _mobile_control_send(session, {"type": "status", "frames": session["frames"],
                    "verdicts": session["verdicts"], "defects": session["defects"]})
            elif kind == "start_training":
                name = str(command.get("name", "")).strip()[:80]
                if not name:
                    await _mobile_control_send(session, {"type": "error", "message": "Saisissez le nom de la pièce."})
                    continue
                try:
                    object_id = object_learning.object_id_for(name)
                    if (object_learning.OBJECT_ROOT / object_id).exists():
                        raise FileExistsError("Une mémoire avec ce nom existe déjà; elle ne sera pas écrasée.")
                    stage_id = uuid.uuid4().hex
                    stage_dir = object_learning.STAGING_ROOT / stage_id
                    stage_dir.mkdir(parents=True, exist_ok=False)
                    session["training"] = {"name": name, "object_id": object_id,
                        "stage_id": stage_id, "stage_dir": str(stage_dir), "photos": []}
                    session["inspection_object"] = None
                    await _mobile_control_send(session, {"type": "training_started", "name": name,
                        "object_id": object_id, "count": 0, "required": 20})
                except (ValueError, FileExistsError) as exc:
                    await _mobile_control_send(session, {"type": "error", "message": str(exc)})
            elif kind == "keep_training_photo":
                training, frame = session.get("training"), session.get("latest_frame")
                if not training or not frame:
                    await _mobile_control_send(session, {"type": "error", "message": "Aucune photo de téléphone à garder."})
                    continue
                if len(training["photos"]) >= 20:
                    await _mobile_control_send(session, {"type": "error", "message": "Les 20 photos sont déjà prêtes."})
                    continue
                quality = object_learning.image_quality(frame)
                if not quality["accepted"]:
                    await _mobile_control_send(session, {"type": "photo_rejected", **quality})
                    continue
                digest = hashlib.sha256(frame).hexdigest()
                if digest in training.setdefault("photo_hashes", set()):
                    await _mobile_control_send(session, {"type": "photo_rejected",
                        "reason": "Cette photo est déjà présente dans l’échantillon.", **quality})
                    continue
                photo_index = len(training["photos"]) + 1
                photo_path = Path(training["stage_dir"]) / f"photo-{photo_index:02d}.jpg"
                photo_path.write_bytes(frame)
                training["photos"].append(str(photo_path))
                training["photo_hashes"].add(digest)
                await _mobile_control_send(session, {"type": "training_progress", "count": photo_index,
                    "required": 20, "quality": quality})
            elif kind == "finish_training":
                training = session.get("training")
                if not training or not training["photos"]:
                    await _mobile_control_send(session, {"type": "error", "message": "Gardez au moins une photo nette avant de lancer le test."})
                    continue
                if not LIVE_INFERENCE_LOCK.acquire(blocking=False):
                    await _mobile_control_send(session, {"type": "busy", "message": "Une inférence est déjà en cours."})
                    continue
                try:
                    manifest = await asyncio.to_thread(object_learning.train_object,
                        training["name"], training["object_id"], training["photos"], training["stage_dir"])
                    session["training"] = None
                    await _mobile_control_send(session, {"type": "training_complete", "object": manifest})
                except Exception as exc:
                    await _mobile_control_send(session, {"type": "error", "message": "Apprentissage impossible : " + str(exc)[:240]})
                finally:
                    LIVE_INFERENCE_LOCK.release()
            elif kind == "inspect_object":
                object_id = str(command.get("object_id", ""))
                if not any(row["object_id"] == object_id for row in object_learning.list_objects()):
                    await _mobile_control_send(session, {"type": "error", "message": "Mémoire PatchCore introuvable."})
                    continue
                session["inspection_object"] = object_id
                session["training"] = None
                session["capture_requested_id"] = None
                await _mobile_control_send(session, {"type": "inspection_started", "object_id": object_id})
            elif kind == "capture_piece":
                if not session.get("phone"):
                    await _mobile_control_send(session, {"type": "error", "message": "Le téléphone n’est pas connecté."})
                elif session["paused"]:
                    await _mobile_control_send(session, {"type": "error", "message": "Reprenez le flux avant de capturer une pièce."})
                elif not session.get("inspection_object"):
                    await _mobile_control_send(session, {"type": "error", "message": "Sélectionnez une mémoire PatchCore et démarrez l’inspection avant la capture."})
                elif session.get("capture_requested_id"):
                    await _mobile_control_send(session, {"type": "error", "message": "Une capture est déjà en cours."})
                else:
                    session["capture_requested_id"] = uuid.uuid4().hex
                    await _mobile_control_send(session, {"type": "capture_queued",
                        "message": "Capture armée : la prochaine image reçue sera analysée et enregistrée."})
            elif kind == "stop":
                session["inspection_object"] = None
                session["training"] = None
                session["capture_requested_id"] = None
                await _mobile_control_send(session, {"type": "stopped"})
            else:
                await _mobile_control_send(session, {"type": "error", "message": "Commande non disponible."})
    except WebSocketDisconnect:
        pass
    finally:
        if session.get("control") is websocket:
            session["control"] = None
            session["control_loop"] = None


@app.get("/", include_in_schema=False)
def accueil():
    return FileResponse(STATIC_DIR / "welcome.html")


@app.get("/app", include_in_schema=False)
def application():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", include_in_schema=False)
def local_login_screen():
    return RedirectResponse(url="/app", status_code=307)


@app.get("/welcome", include_in_schema=False)
def landing_page():
    return FileResponse(STATIC_DIR / "welcome.html")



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
    description: str | None = Form(None),
    provenance: str = Form("non_verifiee"),
    image_source: str = Form("operateur"),
    dataset_label: str | None = Form(None),
    dataset_split: str | None = Form(None),
    db: Session = Depends(get_db),
):
    if provenance not in {"reelle", "demo", "test", "non_verifiee"}:
        raise HTTPException(status_code=422, detail="Provenance invalide.")
    if description and len(description.strip()) > 2000:
        raise HTTPException(status_code=422, detail="La description ne peut pas depasser 2000 caracteres.")
    if image_source not in {"operateur", "inspection_history", "dataset_demo"}:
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
    pipeline_started = time.perf_counter()
    pipeline_outcome = "error"

    try:
        validation_started = time.perf_counter()
        image_path = _save(image, MAX_IMAGE_BYTES, {".jpg", ".jpeg", ".png", ".webp", ".bmp"})
        _record_stage("image_validation", "success", time.perf_counter() - validation_started)
        event_log.append(("image_received", None, {"bytes": Path(image_path).stat().st_size}))

        start_time = time.perf_counter()
        model = "patchcore" if piece_type == PieceType.metal_nut else "yolo11"
        model_provenance = _model_provenance(piece_type)
        model_version = model_provenance["version"]

        if piece_type == PieceType.metal_nut:
            inference_started = time.perf_counter()
            try:
                patchcore_result = patchcore.detect_anomalies(image_path)
            except Exception:
                duration = time.perf_counter() - inference_started
                _record_inference(model, model_version, "error", duration)
                _record_stage("model_inference", "error", duration)
                raise
            duration = time.perf_counter() - inference_started
            _record_inference(model, model_version, "success", duration)
            _record_stage("model_inference", "success", duration)
            data_quality.validate_patchcore_result(patchcore_result)
            score = patchcore_result.get("image_score")
            if isinstance(score, (int, float)) and np.isfinite(score):
                _record_histogram("vistara_patchcore_anomaly_score",
                                  (model_version,), float(score),
                                  (0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0))

            detections = {
                "detector": "PatchCore",
                **patchcore_result,
            }

        else:
            inference_started = time.perf_counter()
            try:
                yolo_result = vision.detecter(
                    chemin_image=image_path,
                    conf=0.25,
                    imgsz=640,
                )
            except Exception:
                duration = time.perf_counter() - inference_started
                _record_inference(model, model_version, "error", duration)
                _record_stage("model_inference", "error", duration)
                raise
            duration = time.perf_counter() - inference_started
            _record_inference(model, model_version, "success", duration)
            _record_stage("model_inference", "success", duration)
            data_quality.validate_yolo_defects(yolo_result.get("defauts", []))
            with _METRICS_LOCK:
                _DETECTION_TOTALS[model_version] = (
                    _DETECTION_TOTALS.get(model_version, 0) +
                    len(yolo_result.get("defauts", [])))

            detections = {
                "detector": "YOLO11",
                "confidence_threshold": 0.25,
                "results": yolo_result,
            }
        detections["model_provenance"] = model_provenance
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
                voix = _transcrire_mesure(audio_path)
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
                fusion_started = time.perf_counter()
                try:
                    fusion_result = fusion.croiser(
                        transcript,
                        detections,
                        piece_type.value,
                        _taille_image(image_path),
                    )
                except Exception:
                    _record_stage("multimodal_fusion", "error",
                                  time.perf_counter() - fusion_started)
                    raise
                _record_stage("multimodal_fusion", "success",
                              time.perf_counter() - fusion_started)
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
                     **({"description": description.strip()} if description and description.strip() else {}),
                     **({"dataset_label": dataset_label, "dataset_split": dataset_split}
                        if dataset_label else {})},
        ))

        description = description.strip() if description and description.strip() else None
        rag_query = decision.construire_requete(
            detections, transcript, fusion_result, description)
        rag_started = time.perf_counter()
        try:
            with db.begin_nested():
                rag_result = _rechercher_rag_mesure(db, rag_query)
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
            equipment_name.strip() if equipment_name else None, description,
        )
        detections["rag"] = rag_result
        detections["decision"] = decision_result
        detections["telemetry"] = {"vision_inference_ms": processing_time_ms,
                                   "total_pipeline_ms": round((time.perf_counter() - start_time) * 1000, 2)}
        # SQLAlchemy's plain JSON type does not track nested dict mutations.
        insp.detections = dict(detections)
        flag_modified(insp, "detections")

        report_started = time.perf_counter()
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
            "observation_operateur": description,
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
        _record_stage("report_draft", "success", time.perf_counter() - report_started)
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
        pipeline_outcome = "success"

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
        pipeline_duration = time.perf_counter() - pipeline_started
        _record_metric(_PIPELINE_METRICS, pipeline_outcome, pipeline_duration)
        _record_histogram("vistara_inspection_pipeline_duration_seconds",
                          (pipeline_outcome,), pipeline_duration)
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
        "description": ((context.details or {}).get("description") if context else None),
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


@app.get("/monitoring/status")
def monitoring_service_status():
    """Probe configured Prometheus and Grafana readiness endpoints without credentials."""
    import urllib.request

    targets = {
        "prometheus": os.getenv("PROMETHEUS_READY_URL", "http://prometheus:9090/-/ready"),
        "grafana": os.getenv("GRAFANA_HEALTH_URL", "http://grafana:3000/api/health"),
    }
    components = {}
    for name, url in targets.items():
        try:
            with urllib.request.urlopen(url, timeout=0.6) as response:
                components[name] = {"status": "operationnel" if 200 <= response.status < 300
                                    else "degrade", "http_status": response.status}
        except Exception as exc:
            components[name] = {"status": "indisponible", "detail": type(exc).__name__}
    return {"components": components,
            "checked_at": datetime.utcnow().isoformat() + "Z"}


@app.get("/monitoring/summary")
def monitoring_metrics_summary():
    """Query a small allowlist of real Prometheus series; never accept PromQL from clients."""
    import urllib.request

    base = os.getenv("PROMETHEUS_QUERY_URL", "http://prometheus:9090/api/v1/query")
    expressions = {
        "backend_target_up": 'up{job="vistara-backend"}',
        "http_requests_total": "sum(vistara_http_requests_total)",
        "http_5xx_total": 'sum(vistara_http_requests_total{status=~"5.."})',
        "model_inferences_total": "sum(vistara_model_inferences_total)",
        "rag_searches_total": "sum(vistara_rag_searches_total)",
        "yolo_p95_seconds": 'histogram_quantile(0.95, sum by (le) (rate(vistara_model_inference_duration_seconds_bucket{model="yolo11"}[5m])))',
    }
    values = {}
    failure = None
    for name, expression in expressions.items():
        request = urllib.request.Request(base + "?" + urlencode({"query": expression}))
        try:
            with urllib.request.urlopen(request, timeout=0.8) as response:
                payload = json.loads(response.read())
            rows = payload.get("data", {}).get("result", [])
            values[name] = float(rows[0]["value"][1]) if rows else None
        except Exception as exc:
            values[name] = None
            failure = type(exc).__name__
    return {"status": "operationnel" if failure is None else "partiel" if any(
        value is not None for value in values.values()) else "indisponible",
        "values": values, "note": "Une valeur null signifie qu'aucune serie n'a ete collectee ou que Prometheus est inaccessible.",
        "error_type": failure, "checked_at": datetime.utcnow().isoformat() + "Z"}


@app.get("/mlops/registry")
def mlflow_registry_snapshot():
    """Read local MLflow registry metadata without opening its artifact files."""
    path = Path(os.getenv("MLFLOW_DB_PATH", "/mlflow/mlflow.db"))
    if not path.is_file():
        return {"status": "non_configure", "experiments": [], "runs": [],
                "models": [], "note": "Base SQLite MLflow non montee dans le backend."}
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=0.2)
        connection.row_factory = sqlite3.Row
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"experiments", "runs", "registered_models", "model_versions",
                    "registered_model_aliases"}
        if not required.issubset(tables):
            connection.close()
            return {"status": "non_compatible", "experiments": [], "runs": [],
                    "models": [], "note": "Schema MLflow non compatible avec cette vue."}
        experiments = [dict(row) for row in connection.execute(
            "SELECT experiment_id, name, lifecycle_stage FROM experiments ORDER BY experiment_id")]
        run_rows = connection.execute(
            "SELECT run_uuid, name, status, start_time, end_time, experiment_id "
            "FROM runs WHERE lifecycle_stage='active' ORDER BY start_time DESC LIMIT 50").fetchall()
        runs = []
        for row in run_rows:
            run = dict(row)
            run_id = run["run_uuid"]
            run["params"] = {item["key"]: ("[redacted]" if any(term in item["key"].lower()
                              for term in ("secret", "password", "token", "credential"))
                              else item["value"][:250])
                             for item in connection.execute(
                                 "SELECT key,value FROM params WHERE run_uuid=? LIMIT 50", (run_id,))}
            run["metrics"] = {item["key"]: item["value"] for item in connection.execute(
                "SELECT key,value FROM latest_metrics WHERE run_uuid=? LIMIT 50", (run_id,))}
            runs.append(run)
        models_out = []
        for model in connection.execute("SELECT name FROM registered_models ORDER BY name"):
            name = model["name"]
            versions = [dict(row) for row in connection.execute(
                "SELECT version,current_stage,status,run_id FROM model_versions "
                "WHERE name=? ORDER BY CAST(version AS INTEGER) DESC", (name,))]
            for version in versions:
                version["alias"] = [row[0] for row in connection.execute(
                    "SELECT alias FROM registered_model_aliases WHERE name=? AND version=?",
                    (name, version["version"]))]
            models_out.append({"name": name, "versions": versions})
        connection.close()
        return {"status": "operationnel", "experiments": experiments,
                "runs": runs, "models": models_out,
                "note": "Metadata locale en lecture seule; les artefacts de poids ne sont pas servis par cette API."}
    except (sqlite3.Error, OSError) as exc:
        return {"status": "erreur_lecture", "experiments": [], "runs": [],
                "models": [], "note": type(exc).__name__}


@app.get("/analytics/drift")
def evidently_drift_snapshot():
    """Expose aggregate Evidently artifacts only; no source inspection rows are returned."""
    json_path = Path(os.getenv("EVIDENTLY_REPORT_JSON",
                               "/reports/evidently/inspection-drift-2026-12-22.json"))
    manifest_path = Path(os.getenv("EVIDENTLY_MANIFEST_JSON",
                                   "/reports/evidently/inspection-drift-2026-12-22-manifest.json"))
    if not json_path.is_file() or not manifest_path.is_file():
        return {"status": "non_configure", "manifest": None, "metrics": [],
                "note": "Rapport Evidently non monte dans le backend."}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        report = json.loads(json_path.read_text(encoding="utf-8"))
        return {"status": "rapport_historique", "manifest": manifest,
                "metrics": report.get("metrics", []), "tests": report.get("tests", []),
                "note": "Comparaison retrospective sur petites cohortes non verifiees; ce rapport ne mesure pas la precision du modele."}
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "erreur_lecture", "manifest": None, "metrics": [],
                "note": type(exc).__name__}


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
    validation_started = time.perf_counter()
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
    _record_stage("technician_validation", "validated",
                  time.perf_counter() - validation_started)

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
        result = _transcrire_mesure(path)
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
    ingestion_started = time.perf_counter()
    ingestion_outcome = "error"
    payload = file.file.read(MAX_DOCUMENT_BYTES + 1)
    try:
        if len(payload) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="Le document dépasse la limite de 20 Mio.")
        result = rag.importer(db, file.filename or "", payload, version)
        _event(db, _current_correlation_id(), "document_imported",
               details={"document_id": result["document_id"], "name": result["nom"],
                        "version": version})
        db.commit()
        ingestion_outcome = "success"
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
        _record_stage("document_ingestion", ingestion_outcome,
                      time.perf_counter() - ingestion_started)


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
        return _rechercher_rag_mesure(db, request.query, request.top_k)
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
    inspection_context = db.query(models.InspectionContext).filter_by(
        inspection_id=insp.id).first()
    description = (inspection_context.details or {}).get("description") if inspection_context else None
    question = request.question.strip()
    query = " ".join(filter(None, [decision.construire_requete(
        data, insp.transcript, data.get("fusion"), description), question]))
    try:
        retrieval = _rechercher_rag_mesure(db, query, request.top_k)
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
    generation_started = time.perf_counter()
    generation_outcome = "error"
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
        context = [{"ref": f"D{n}", "document": s.get("document"),
                    "document_version": s.get("version"),
                    "source_status": s.get("source_status"),
                    "chunk_id": s.get("chunk_id"), "page": s.get("page"),
                    "section": s.get("section"), "passage": s.get("passage")}
                   for n, s in enumerate(sources, 1)]
        inspection_facts = {
            "I1": {"type": "sorties_modele", "value": data.get("results") or {
                "is_anomaly": data.get("is_anomaly"), "image_score": data.get("image_score"),
                "threshold": data.get("threshold")}},
            "I2": {"type": "transcription", "value": insp.transcript},
            "I6": {"type": "description_operateur", "value": description},
            "I3": {"type": "fusion", "value": data.get("fusion")},
            "I4": {"type": "decision", "value": data.get("decision")},
            "I5": {"type": "conflit_multimodal", "value": insp.conflict_flag},
        }
        inspection_fact_refs = {ref for ref, item in inspection_facts.items()
                                if item.get("value") not in (None, "", {}, [])}
        non_normative = any(s.get("source_status") == "guide_interne_non_normatif"
                            for s in sources)
        prompt = ("Tu aides un technicien en inspection. Réponds en français et reste dans la "
                  "question. Chaque phrase factuelle doit porter au moins une citation en fin de "
                  "phrase. Cite les passages documentaires uniquement avec leurs références [D1], "
                  "[D2], etc. Cite les faits précis de l’inspection avec [I1] à [I5] selon le "
                  "contexte fourni. N’utilise jamais une référence absente du contexte. Tout seuil, "
                  "procédure ou fait documentaire doit être appuyé par un passage D. Les guides "
                  "internes non normatifs sont des notes de contexte, jamais des procédures "
                  "officielles ni des critères d’acceptation. Signale quand les sources ne suffisent "
                  "pas; n’invente ni seuil ni référence. Un score IA n’est pas une gravité et toute "
                  "décision reste à valider par un technicien.\nQUESTION:\n" + question +
                  "\nFAITS_INSPECTION (références I):\n" +
                  json.dumps(inspection_facts, ensure_ascii=False) +
                  "\nPASSAGES_DOCUMENTAIRES (références D):\n" +
                  json.dumps(context, ensure_ascii=False) +
                  ("\nAVERTISSEMENT: un passage est un guide interne non normatif.\n"
                   if non_normative else ""))
        body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(ollama_url + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        started = time.perf_counter()
        with urllib.request.urlopen(req, timeout=120) as response:
            generated = json.loads(response.read())
        latency = round((time.perf_counter() - started) * 1000, 2)
        generation_outcome = "success"
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Ollama indisponible pour inspection %s", insp_id)
        raise HTTPException(status_code=503,
                            detail="Le modèle Ollama local est indisponible; la recherche documentaire reste consultable.") from exc
    finally:
        _record_stage("local_generation", generation_outcome,
                      time.perf_counter() - generation_started)
    _event(db, _current_correlation_id(), "assistant_generation", insp.id, latency,
           {"model": model, "source_count": len(sources)})
    db.commit()
    answer = generated.get("response", "").strip()
    citation_started = time.perf_counter()
    citations_valid, citation_reason = rag.valider_citations(
        answer, sources, inspection_fact_refs
    )
    _record_stage("citation_validation", "success" if citations_valid else "rejected",
                  time.perf_counter() - citation_started)
    if not citations_valid:
        _event(db, _current_correlation_id(), "assistant_output_rejected", insp.id,
               details={"reason": citation_reason, "model": model})
        db.commit()
        return {"status": "citation_validation_failed", "answer": None,
                "message": "Une phrase est sans citation valide, non ancrée dans un passage cité ou cite une référence inconnue; aucune réponse n'est présentée comme documentée.",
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
    host = websocket.headers.get("host", "")
    origin = websocket.headers.get("origin", "")
    websocket_origin_scheme = "https" if websocket.url.scheme == "wss" else "http"
    if (not _local_host(host) or not origin
            or not _origin_matches(origin, host, websocket_origin_scheme)):
        await websocket.close(code=4403, reason="Origine locale requise")
        return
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
