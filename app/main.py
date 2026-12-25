from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.models import (
    ExtractionRequest,
    ExtractionResponse,
    HealthResponse,
    ReviewRequest,
    ReviewResponse,
    SampleResponse,
    StatsResponse,
    UploadExtractResponse,
)
from app.schemas import ENVELOPES, SCHEMAS
from app.service import ExtractionService, parse_document_bytes

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.service = ExtractionService(get_settings())
    yield


app = FastAPI(
    title="文析 · Schema 约束信息抽取 Agent API",
    description="面向合同与简历的受约束抽取、业务校验和定向自修复服务。",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def service(request: Request) -> ExtractionService:
    return request.app.state.service


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.svg", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/health", response_model=HealthResponse, tags=["系统"])
def health(request: Request) -> HealthResponse:
    return service(request).health()


@app.get("/api/stats", response_model=StatsResponse, tags=["系统"])
def stats(request: Request) -> StatsResponse:
    return service(request).stats()


@app.get("/api/samples", response_model=list[SampleResponse], tags=["抽取"])
def samples(request: Request) -> list[SampleResponse]:
    return service(request).samples()


@app.get("/api/schemas/{document_type}", tags=["抽取"])
def schema(document_type: str, request: Request) -> dict:
    if document_type not in SCHEMAS:
        raise HTTPException(status_code=404, detail="Schema 不存在")
    return {
        "document_type": document_type,
        "business_schema": SCHEMAS[document_type].model_json_schema(),
        "constrained_envelope": ENVELOPES[document_type].model_json_schema(),
        "decoder": service(request).extractor.decoder_name,
    }


@app.post("/api/extract", response_model=ExtractionResponse, tags=["抽取"])
def extract(payload: ExtractionRequest, request: Request) -> ExtractionResponse:
    try:
        return service(request).extract(
            payload.text,
            document_type=payload.document_type,
            max_repairs=payload.max_repairs,
            confidence_threshold=payload.confidence_threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"抽取服务暂时不可用：{exc}") from exc


@app.post(
    "/api/extract/file",
    response_model=UploadExtractResponse,
    tags=["抽取"],
)
async def extract_file(
    request: Request,
    file: Annotated[UploadFile, File(description="TXT、Markdown、PDF 或 DOCX")],
    document_type: str = "auto",
    max_repairs: int | None = None,
    confidence_threshold: float | None = None,
) -> UploadExtractResponse:
    if document_type not in {"auto", "contract", "resume"}:
        raise HTTPException(status_code=422, detail="document_type 无效")
    if max_repairs is not None and not 0 <= max_repairs <= 5:
        raise HTTPException(status_code=422, detail="max_repairs 应在 0 至 5 之间")
    if confidence_threshold is not None and not 0.5 <= confidence_threshold <= 0.99:
        raise HTTPException(status_code=422, detail="confidence_threshold 应在 0.50 至 0.99 之间")
    payload = await file.read()
    if len(payload) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件不能超过 10 MB")
    filename = Path(file.filename or "document.txt").name
    try:
        text = parse_document_bytes(filename, payload)
        result = service(request).extract(
            text,
            document_type=document_type,
            max_repairs=max_repairs,
            confidence_threshold=confidence_threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"文档抽取失败：{exc}") from exc
    return UploadExtractResponse(
        filename=filename,
        characters=len(text),
        result=result,
    )


@app.post("/api/review", response_model=ReviewResponse, tags=["抽取"])
def review(
    payload: ReviewRequest,
    request: Request,
) -> ReviewResponse:
    return service(request).review(
        document_type=payload.document_type,
        data=payload.data,
        confidence=payload.confidence,
        evidence=payload.evidence,
    )

