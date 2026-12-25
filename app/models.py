from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ExtractionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=100000)
    document_type: Literal["auto", "contract", "resume"] = "auto"
    max_repairs: int | None = Field(default=None, ge=0, le=5)
    confidence_threshold: float | None = Field(default=None, ge=0.5, le=0.99)


class ValidationIssue(BaseModel):
    code: str
    path: str
    message: str
    severity: Literal["error", "warning"] = "error"
    repairable: bool = True


class FieldResult(BaseModel):
    path: str
    label: str
    value: Any
    confidence: float = Field(ge=0, le=1)
    evidence: str = ""
    status: Literal["accepted", "low_confidence", "invalid"] = "accepted"


class StageTrace(BaseModel):
    node: str
    label: str
    status: Literal["completed", "retry", "warning"]
    duration_ms: float
    detail: str


class ExtractionResponse(BaseModel):
    extraction_id: str
    document_type: Literal["contract", "resume"]
    schema_name: str
    data: dict[str, Any]
    fields: list[FieldResult]
    issues: list[ValidationIssue]
    format_valid: bool
    business_valid: bool
    repaired: bool
    repair_attempts: int
    max_repairs: int
    overall_confidence: float
    confidence_threshold: float
    stages: list[StageTrace]
    latency_ms: float
    mode: str
    decoder: str
    raw_json: str


class HealthResponse(BaseModel):
    status: str
    mode: str
    decoder: str
    schema_count: int
    max_repair_attempts: int
    confidence_threshold: float
    version: str


class StatsResponse(BaseModel):
    extractions: int
    format_pass_rate: float
    business_pass_rate: float
    avg_latency_ms: float
    avg_repairs: float
    mode: str


class SampleResponse(BaseModel):
    id: str
    label: str
    document_type: Literal["contract", "resume"]
    text: str


class UploadExtractResponse(BaseModel):
    filename: str
    characters: int
    result: ExtractionResponse


class ReviewRequest(BaseModel):
    document_type: Literal["contract", "resume"]
    data: dict[str, Any]
    confidence: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, str] = Field(default_factory=dict)


class ReviewResponse(BaseModel):
    format_valid: bool
    business_valid: bool
    issues: list[ValidationIssue]
    data: dict[str, Any]

