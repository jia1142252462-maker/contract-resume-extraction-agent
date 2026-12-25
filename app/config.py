from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    mode: str = "demo"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    outlines_model: str = "Qwen/Qwen2.5-7B-Instruct"
    outlines_device: str = "auto"
    model_max_new_tokens: int = 1400
    confidence_threshold: float = 0.82
    max_repair_attempts: int = 2
    max_document_chars: int = 30000

    @classmethod
    def from_env(cls) -> Settings:
        mode = os.getenv("APP_MODE", "demo").strip().lower()
        if mode not in {"demo", "ollama", "outlines"}:
            raise ValueError("APP_MODE 仅支持 demo、ollama 或 outlines")
        return cls(
            mode=mode,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
            outlines_model=os.getenv("OUTLINES_MODEL", "Qwen/Qwen2.5-7B-Instruct"),
            outlines_device=os.getenv("OUTLINES_DEVICE", "auto"),
            model_max_new_tokens=int(os.getenv("MODEL_MAX_NEW_TOKENS", "1400")),
            confidence_threshold=float(os.getenv("FIELD_CONFIDENCE_THRESHOLD", "0.82")),
            max_repair_attempts=int(os.getenv("MAX_REPAIR_ATTEMPTS", "2")),
            max_document_chars=int(os.getenv("MAX_DOCUMENT_CHARS", "30000")),
        )


def get_settings() -> Settings:
    return Settings.from_env()

