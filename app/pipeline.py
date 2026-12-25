from __future__ import annotations

import operator
import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.extractors import Extractor, classify_document
from app.validators import low_confidence_paths, required_field_paths, validate_output


class ExtractionState(TypedDict, total=False):
    source_text: str
    requested_type: str
    document_type: str
    max_repairs: int
    confidence_threshold: float
    attempt: int
    repair_attempts: int
    feedback: list[str]
    candidate_raw: str
    decoder: str
    format_valid: bool
    business_valid: bool
    data: dict[str, Any]
    confidence: dict[str, float]
    evidence: dict[str, str]
    issues: list[dict[str, Any]]
    low_confidence_fields: list[str]
    fields: list[dict[str, Any]]
    overall_confidence: float
    repaired: bool
    stages: Annotated[list[dict[str, Any]], operator.add]


FIELD_LABELS = {
    "contract": {
        "title": "合同标题",
        "contract_no": "合同编号",
        "parties": "合同主体",
        "amount": "合同金额",
        "currency": "币种",
        "signing_date": "签订日期",
        "effective_date": "生效日期",
        "expiration_date": "到期日期",
        "payment_terms": "付款条款",
        "termination_clause": "解除/终止条款",
        "governing_law": "适用法律",
        "dispute_resolution": "争议解决",
    },
    "resume": {
        "name": "姓名",
        "email": "邮箱",
        "phone": "电话",
        "location": "所在地",
        "headline": "求职意向",
        "years_of_experience": "工作年限",
        "summary": "个人简介",
        "skills": "核心技能",
        "work_experience": "工作经历",
        "education": "教育经历",
    },
}


class ExtractionPipeline:
    def __init__(
        self,
        extractor: Extractor,
        *,
        confidence_threshold: float = 0.82,
        max_repair_attempts: int = 2,
    ) -> None:
        self.extractor = extractor
        self.confidence_threshold = confidence_threshold
        self.max_repair_attempts = max_repair_attempts
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(ExtractionState)
        graph.add_node("understand", self._understand)
        graph.add_node("extract", self._extract)
        graph.add_node("validate", self._validate)
        graph.add_node("repair", self._repair)
        graph.add_node("finalize", self._finalize)
        graph.add_edge(START, "understand")
        graph.add_edge("understand", "extract")
        graph.add_edge("extract", "validate")
        graph.add_conditional_edges(
            "validate",
            self._next_after_validation,
            {"repair": "repair", "finalize": "finalize"},
        )
        graph.add_edge("repair", "extract")
        graph.add_edge("finalize", END)
        return graph.compile()

    def _trace(
        self,
        node: str,
        label: str,
        status: str,
        started: float,
        detail: str,
    ) -> list[dict[str, Any]]:
        return [
            {
                "node": node,
                "label": label,
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                "detail": detail,
            }
        ]

    def _understand(self, state: ExtractionState) -> dict[str, Any]:
        started = time.perf_counter()
        requested = state.get("requested_type", "auto")
        resolved = (
            classify_document(state["source_text"]) if requested == "auto" else requested
        )
        detail = (
            f"自动识别为{'合同' if resolved == 'contract' else '简历'}"
            if requested == "auto"
            else f"使用指定类型：{'合同' if resolved == 'contract' else '简历'}"
        )
        return {
            "document_type": resolved,
            "attempt": 0,
            "repair_attempts": 0,
            "feedback": [],
            "repaired": False,
            "stages": self._trace("understand", "理解意图", "completed", started, detail),
        }

    def _extract(self, state: ExtractionState) -> dict[str, Any]:
        started = time.perf_counter()
        attempt = state.get("attempt", 0)
        feedback = state.get("feedback", [])
        candidate = self.extractor.extract(
            state["source_text"],
            state["document_type"],
            feedback=feedback,
            attempt=attempt,
        )
        detail = (
            f"第 {attempt + 1} 次抽取 · {candidate.decoder}"
            if attempt
            else f"首次抽取 · {candidate.decoder}"
        )
        return {
            "candidate_raw": candidate.raw_output,
            "decoder": candidate.decoder,
            "stages": self._trace("extract", "字段抽取", "completed", started, detail),
        }

    def _validate(self, state: ExtractionState) -> dict[str, Any]:
        started = time.perf_counter()
        outcome = validate_output(state["document_type"], state["candidate_raw"])
        issues = [issue.model_dump() for issue in outcome.issues]
        low_fields = (
            low_confidence_paths(
                state["document_type"],
                outcome.data,
                outcome.confidence,
                state["confidence_threshold"],
            )
            if outcome.format_valid
            else []
        )
        if outcome.format_valid and outcome.business_valid:
            status = "warning" if low_fields else "completed"
            detail = (
                f"Schema 与业务校验通过；{len(low_fields)} 个字段低于置信阈值"
                if low_fields
                else "Schema 与业务校验全部通过"
            )
        else:
            status = "warning"
            detail = (
                f"发现 {len(issues)} 个 Schema/业务问题，等待定向修复"
                if issues
                else "校验未通过"
            )
        return {
            "format_valid": outcome.format_valid,
            "business_valid": outcome.business_valid,
            "data": outcome.data,
            "confidence": outcome.confidence,
            "evidence": outcome.evidence,
            "issues": issues,
            "low_confidence_fields": low_fields,
            "stages": self._trace(
                "validate", "Schema 校验", status, started, detail
            ),
        }

    def _next_after_validation(self, state: ExtractionState) -> str:
        needs_repair = (
            not state.get("format_valid", False)
            or not state.get("business_valid", False)
            or bool(state.get("low_confidence_fields"))
        )
        can_retry = state.get("repair_attempts", 0) < state.get("max_repairs", 0)
        return "repair" if needs_repair and can_retry else "finalize"

    def _repair(self, state: ExtractionState) -> dict[str, Any]:
        started = time.perf_counter()
        feedback = [
            f"{issue['path']}: {issue['message']}"
            for issue in state.get("issues", [])
            if issue.get("repairable", True)
        ]
        feedback.extend(
            f"{path}: 字段置信度低于 {state['confidence_threshold']:.2f}，请基于原文复核"
            for path in state.get("low_confidence_fields", [])
        )
        feedback = list(dict.fromkeys(feedback))[:12]
        attempts = state.get("repair_attempts", 0) + 1
        detail = (
            f"第 {attempts} 次回环，定向重抽 "
            + "、".join(feedback[:3])
            + (" 等字段" if len(feedback) > 3 else "")
        )
        return {
            "attempt": state.get("attempt", 0) + 1,
            "repair_attempts": attempts,
            "feedback": feedback,
            "repaired": True,
            "stages": self._trace(
                "repair", "自修复", "retry", started, detail
            ),
        }

    def _finalize(self, state: ExtractionState) -> dict[str, Any]:
        started = time.perf_counter()
        kind = state["document_type"]
        data = state.get("data", {})
        confidence = state.get("confidence", {})
        evidence = state.get("evidence", {})
        issues = state.get("issues", [])
        invalid_paths = {issue["path"] for issue in issues}
        fields: list[dict[str, Any]] = []
        if state.get("format_valid"):
            for path, label in FIELD_LABELS[kind].items():
                value = data.get(path)
                field_confidence = float(
                    confidence.get(
                        path,
                        0.75
                        if value is not None and value != "" and value != []
                        else 0.0,
                    )
                )
                has_issue = any(
                    issue_path == path or issue_path.startswith(f"{path}.")
                    for issue_path in invalid_paths
                )
                if has_issue:
                    status = "invalid"
                elif field_confidence < state["confidence_threshold"]:
                    status = "low_confidence"
                else:
                    status = "accepted"
                fields.append(
                    {
                        "path": path,
                        "label": label,
                        "value": value,
                        "confidence": field_confidence,
                        "evidence": evidence.get(path, ""),
                        "status": status,
                    }
                )

        required = required_field_paths(kind, data) if state.get("format_valid") else []
        required_confidences = [
            float(confidence[path])
            for path in required
            if path in confidence
        ]
        overall = (
            sum(required_confidences) / len(required_confidences)
            if required_confidences
            else 0.0
        )
        blocking = not state.get("format_valid") or not state.get("business_valid")
        if blocking and state.get("repair_attempts", 0) >= state.get("max_repairs", 0):
            detail = f"已达到最大重试次数 {state['max_repairs']}，返回当前最佳结果"
            status = "warning"
        elif blocking:
            detail = "保留问题清单，等待人工复核"
            status = "warning"
        else:
            detail = "格式与业务校验通过，结果可进入下游系统"
            status = "completed"
        return {
            "fields": fields,
            "overall_confidence": round(overall, 4),
            "stages": self._trace(
                "finalize", "结果封装", status, started, detail
            ),
        }

    def invoke(
        self,
        source_text: str,
        *,
        requested_type: str = "auto",
        max_repairs: int | None = None,
        confidence_threshold: float | None = None,
    ) -> dict[str, Any]:
        return self.graph.invoke(
            {
                "source_text": source_text,
                "requested_type": requested_type,
                "max_repairs": (
                    self.max_repair_attempts
                    if max_repairs is None
                    else max_repairs
                ),
                "confidence_threshold": (
                    self.confidence_threshold
                    if confidence_threshold is None
                    else confidence_threshold
                ),
                "stages": [],
            }
        )

