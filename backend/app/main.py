import shutil, uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session
from .db import Base, engine, get_db
from . import models

app = FastAPI(title="Copilote d'inspection industrielle")
UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@app.on_event("startup")
def init_db():
    Base.metadata.create_all(bind=engine)

@app.get("/health")
def health():
    return {"status": "ok"}

def _save(f: UploadFile) -> str:
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}_{f.filename}"
    with path.open("wb") as out:
        shutil.copyfileobj(f.file, out)
    return str(path)

@app.post("/inspections")
def create_inspection(image: UploadFile = File(...), audio: UploadFile | None = File(None),
                      db: Session = Depends(get_db)):
    insp = models.Inspection(image_path=_save(image), audio_path=_save(audio) if audio else None)
    db.add(insp); db.commit(); db.refresh(insp)
    # TODO semaine 2-3 : lancer vision + transcription (Celery)
    return {"id": insp.id, "status": insp.status}

@app.get("/inspections/{insp_id}")
def get_inspection(insp_id: int, db: Session = Depends(get_db)):
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(404, "Inspection introuvable")
    return {"id": insp.id, "status": insp.status, "transcript": insp.transcript,
            "detections": insp.detections, "conflict": insp.conflict_flag}

@app.post("/inspections/{insp_id}/validate")
def validate(insp_id: int, technicien: str, db: Session = Depends(get_db)):
    """Point de validation humaine : rien n'est créé sans cet appel."""
    insp = db.get(models.Inspection, insp_id)
    if not insp:
        raise HTTPException(404, "Inspection introuvable")
    insp.status = "validated"
    db.commit()
    return {"id": insp.id, "status": insp.status, "validated_by": technicien}
