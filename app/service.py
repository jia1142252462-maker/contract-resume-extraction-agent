from __future__ import annotations

import io
import json
import threading
import time
import uuid
from pathlib import Path

from app import __version__
from app.config import PROJECT_ROOT, Settings
from app.extractors import create_extractor
from app.models import (
    ExtractionResponse,
    HealthResponse,
    ReviewResponse,
    SampleResponse,
    StatsResponse,
)
from app.pipeline import ExtractionPipeline
from app.schemas import DOCUMENT_LABELS
from app.validators import validate_output


def parse_document_bytes(filename: str, payload: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if not payload:
        raise ValueError("文件内容为空")
    if extension in {".txt", ".md", ".markdown"}:
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                text = payload.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("文本文件必须使用 UTF-8 或 GB18030 编码")
    elif extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("解析 PDF 需要安装 requirements-outlines.txt 中的文档依赖") from exc
        try:
            reader = PdfReader(io.BytesIO(payload))
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as exc:
            raise ValueError("PDF 解析失败，请确认文件未损坏或加密") from exc
    elif extension == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise ValueError("解析 DOCX 需要安装 requirements-outlines.txt 中的文档依赖") from exc
        try:
            document = Document(io.BytesIO(payload))
            text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        except Exception as exc:
            raise ValueError("DOCX 解析失败，请确认文件未损坏") from exc
    else:
        raise ValueError("仅支持 TXT、Markdown、PDF 与 DOCX 文件")
    result = text.replace("\x00", "").strip()
    if not result:
        raise ValueError("文档中没有可提取的文本")
    return result


class ExtractionService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.extractor = create_extractor(settings)
        self.pipeline = ExtractionPipeline(
            self.extractor,
            confidence_threshold=settings.confidence_threshold,
            max_repair_attempts=settings.max_repair_attempts,
        )
        self._metrics_lock = threading.Lock()
        self._extractions = 0
        self._format_passes = 0
        self._business_passes = 0
        self._repair_total = 0.0
        self._latency_total_ms = 0.0

    def extract(
        self,
        text: str,
        *,
        document_type: str = "auto",
        max_repairs: int | None = None,
        confidence_threshold: float | None = None,
    ) -> ExtractionResponse:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("请输入待抽取文本")
        if len(clean_text) > self.settings.max_document_chars:
            raise ValueError(
                f"文本不能超过 {self.settings.max_document_chars} 个字符，请先分段处理"
            )
        started = time.perf_counter()
        state = self.pipeline.invoke(
            clean_text,
            requested_type=document_type,
            max_repairs=max_repairs,
            confidence_threshold=confidence_threshold,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        try:
            raw_json = json.dumps(json.loads(state["candidate_raw"]), ensure_ascii=False, indent=2)
        except (json.JSONDecodeError, KeyError):
            raw_json = state.get("candidate_raw", "")

        with self._metrics_lock:
            self._extractions += 1
            self._format_passes += int(bool(state.get("format_valid")))
            self._business_passes += int(bool(state.get("business_valid")))
            self._repair_total += float(state.get("repair_attempts", 0))
            self._latency_total_ms += latency_ms

        return ExtractionResponse(
            extraction_id=f"ext_{uuid.uuid4().hex[:16]}",
            document_type=state["document_type"],
            schema_name=f"{state['document_type'].title()}Extraction",
            data=state.get("data", {}),
            fields=state.get("fields", []),
            issues=state.get("issues", []),
            format_valid=bool(state.get("format_valid")),
            business_valid=bool(state.get("business_valid")),
            repaired=bool(state.get("repaired")),
            repair_attempts=int(state.get("repair_attempts", 0)),
            max_repairs=int(state.get("max_repairs", self.settings.max_repair_attempts)),
            overall_confidence=float(state.get("overall_confidence", 0.0)),
            confidence_threshold=(
                self.settings.confidence_threshold
                if confidence_threshold is None
                else confidence_threshold
            ),
            stages=state.get("stages", []),
            latency_ms=latency_ms,
            mode=self.settings.mode,
            decoder=state.get("decoder", self.extractor.decoder_name),
            raw_json=raw_json,
        )

    def review(
        self,
        *,
        document_type: str,
        data: dict,
        confidence: dict[str, float],
        evidence: dict[str, str],
    ) -> ReviewResponse:
        envelope = {
            "data": data,
            "confidence": confidence,
            "evidence": evidence,
        }
        outcome = validate_output(document_type, json.dumps(envelope, ensure_ascii=False))
        return ReviewResponse(
            format_valid=outcome.format_valid,
            business_valid=outcome.business_valid,
            issues=outcome.issues,
            data=outcome.data,
        )

    def samples(self) -> list[SampleResponse]:
        folder = PROJECT_ROOT / "sample_documents"
        entries = [
            ("contract", "合同 · 数据服务采购合同", "contract", "contract.txt"),
            ("resume", "简历 · 高级后端工程师", "resume", "resume.txt"),
        ]
        output: list[SampleResponse] = []
        for sample_id, label, kind, filename in entries:
            path = folder / filename
            if path.exists():
                output.append(
                    SampleResponse(
                        id=sample_id,
                        label=label,
                        document_type=kind,
                        text=path.read_text(encoding="utf-8"),
                    )
                )
        return output

    def stats(self) -> StatsResponse:
        with self._metrics_lock:
            total = self._extractions
            return StatsResponse(
                extractions=total,
                format_pass_rate=(
                    round(self._format_passes / total, 4) if total else 0.0
                ),
                business_pass_rate=(
                    round(self._business_passes / total, 4) if total else 0.0
                ),
                avg_latency_ms=(
                    round(self._latency_total_ms / total, 2) if total else 0.0
                ),
                avg_repairs=(
                    round(self._repair_total / total, 2) if total else 0.0
                ),
                mode=self.settings.mode,
            )

    def health(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            mode=self.settings.mode,
            decoder=self.extractor.decoder_name,
            schema_count=len(DOCUMENT_LABELS),
            max_repair_attempts=self.settings.max_repair_attempts,
            confidence_threshold=self.settings.confidence_threshold,
            version=__version__,
        )

