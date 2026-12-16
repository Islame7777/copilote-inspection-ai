
from enum import Enum

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PieceType(str, Enum):
    surface_acier = "surface_acier"
    metal_nut = "metal_nut"


class InspectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    piece_type: PieceType = PieceType.surface_acier


class DocumentSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)


class AssistantRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=4, ge=1, le=10)


class ReportReviewRequest(BaseModel):
    statut: Literal["validated", "rejected"]
    technicien: str = Field(min_length=1, max_length=100)
    commentaire: str | None = Field(default=None, max_length=4000)


class WorkOrderCreateRequest(BaseModel):
    description: str | None = Field(default=None, max_length=4000)
    priority: Literal["low", "normal", "high"] = "normal"


class CorrectedBox(BaseModel):
    classe: str = Field(min_length=1, max_length=100)
    boite: list[float] = Field(min_length=4, max_length=4)


class InspectionCorrectionRequest(BaseModel):
    technicien: str = Field(min_length=1, max_length=100)
    boites_ajoutees_ou_corrigees: list[CorrectedBox] = Field(default_factory=list, max_length=100)
    detections_supprimees: list[int] = Field(default_factory=list, max_length=100)


class VoiceCommandExecutionRequest(BaseModel):
    transcription: str = Field(min_length=1, max_length=10000)
    confirmer: bool = False


class VoiceCommandParseRequest(BaseModel):
    transcription: str = Field(min_length=1, max_length=10000)


class ArchiveInspectionsRequest(BaseModel):
    inspection_ids: list[int] = Field(min_length=1, max_length=100)
    archive: bool = True
