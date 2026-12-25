from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ContractParty(StrictModel):
    name: str = Field(max_length=200)
    role: str = Field(default="", max_length=80)
    registration_id: str | None = Field(default=None, max_length=100)


class ContractExtraction(StrictModel):
    document_type: Literal["contract"] = "contract"
    title: str = Field(default="", max_length=240)
    contract_no: str | None = Field(default=None, max_length=120)
    parties: list[ContractParty] = Field(default_factory=list, max_length=20)
    amount: float | None = None
    currency: str = Field(default="", max_length=8)
    signing_date: date | None = None
    effective_date: date | None = None
    expiration_date: date | None = None
    payment_terms: list[str] = Field(default_factory=list, max_length=20)
    termination_clause: str | None = Field(default=None, max_length=2000)
    governing_law: str | None = Field(default=None, max_length=300)
    dispute_resolution: str | None = Field(default=None, max_length=1000)


class Education(StrictModel):
    school: str = Field(default="", max_length=200)
    degree: str = Field(default="", max_length=100)
    major: str = Field(default="", max_length=120)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)


class WorkExperience(StrictModel):
    company: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=160)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    highlights: list[str] = Field(default_factory=list, max_length=30)


class ResumeExtraction(StrictModel):
    document_type: Literal["resume"] = "resume"
    name: str = Field(default="", max_length=100)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    location: str = Field(default="", max_length=120)
    headline: str = Field(default="", max_length=160)
    years_of_experience: float | None = None
    summary: str = Field(default="", max_length=2000)
    skills: list[str] = Field(default_factory=list, max_length=60)
    education: list[Education] = Field(default_factory=list, max_length=20)
    work_experience: list[WorkExperience] = Field(default_factory=list, max_length=40)


class ContractEnvelope(StrictModel):
    data: ContractExtraction
    confidence: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, str] = Field(default_factory=dict)


class ResumeEnvelope(StrictModel):
    data: ResumeExtraction
    confidence: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, str] = Field(default_factory=dict)


ENVELOPES = {
    "contract": ContractEnvelope,
    "resume": ResumeEnvelope,
}

SCHEMAS = {
    "contract": ContractExtraction,
    "resume": ResumeExtraction,
}

DOCUMENT_LABELS = {
    "contract": "合同",
    "resume": "简历",
}

