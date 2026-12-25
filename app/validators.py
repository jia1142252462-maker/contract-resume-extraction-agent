from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import ValidationError

from app.models import ValidationIssue
from app.schemas import ENVELOPES


@dataclass(frozen=True)
class ValidationOutcome:
    format_valid: bool
    business_valid: bool
    issues: list[ValidationIssue]
    data: dict[str, Any]
    confidence: dict[str, float]
    evidence: dict[str, str]


def _structural_issues(exc: ValidationError) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for error in exc.errors(include_url=False):
        path = ".".join(str(part) for part in error["loc"])
        issues.append(
            ValidationIssue(
                code=f"schema.{error['type']}",
                path=path or "$",
                message=f"输出不符合 Schema：{error['msg']}",
                repairable=True,
            )
        )
    return issues


def _issue(code: str, path: str, message: str, *, repairable: bool = True) -> ValidationIssue:
    return ValidationIssue(code=code, path=path, message=message, repairable=repairable)


def _business_contract(data: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not data.get("title"):
        issues.append(_issue("business.missing_title", "title", "合同标题为空"))
    parties = data.get("parties") or []
    if not parties:
        issues.append(_issue("business.missing_parties", "parties", "至少需要识别一个合同主体"))
    elif any(not party.get("name") for party in parties):
        issues.append(_issue("business.empty_party_name", "parties", "合同主体名称不能为空"))
    amount = data.get("amount")
    if amount is None:
        issues.append(_issue("business.missing_amount", "amount", "合同金额未识别"))
    elif float(amount) <= 0:
        issues.append(_issue("business.invalid_amount", "amount", "合同金额必须大于 0"))
    currency = str(data.get("currency") or "").upper()
    if currency not in {"CNY", "USD", "EUR", "GBP", "JPY", "HKD"}:
        issues.append(_issue("business.invalid_currency", "currency", "币种不是支持的 ISO 代码"))
    effective = data.get("effective_date")
    expiration = data.get("expiration_date")
    if effective and expiration and date.fromisoformat(expiration) < date.fromisoformat(effective):
        issues.append(
            _issue(
                "business.date_order",
                "expiration_date",
                "到期日期早于生效日期",
            )
        )
    if not data.get("payment_terms"):
        issues.append(_issue("business.missing_payment_terms", "payment_terms", "付款条款为空"))
    if not data.get("termination_clause"):
        issues.append(
            _issue("business.missing_termination", "termination_clause", "解除或终止条款为空")
        )
    if not data.get("governing_law"):
        issues.append(_issue("business.missing_law", "governing_law", "适用法律为空"))
    return issues


def _business_resume(data: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not data.get("name"):
        issues.append(_issue("business.missing_name", "name", "候选人姓名不能为空"))
    email = str(data.get("email") or "")
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    if not email and not phone:
        issues.append(_issue("business.missing_contact", "email", "邮箱和电话至少需要填写一项"))
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        issues.append(_issue("business.invalid_email", "email", "邮箱格式不正确"))
    if phone and not 7 <= len(phone) <= 15:
        issues.append(_issue("business.invalid_phone", "phone", "电话号码位数不正确"))
    years = data.get("years_of_experience")
    if years is not None and not 0 <= float(years) <= 60:
        issues.append(
            _issue("business.invalid_experience", "years_of_experience", "工作年限应在 0 至 60 年之间")
        )
    if not data.get("skills"):
        issues.append(_issue("business.missing_skills", "skills", "技能列表为空"))
    if not data.get("work_experience") and not data.get("education"):
        issues.append(
            _issue("business.missing_history", "work_experience", "工作与教育经历不能同时为空")
        )
    for index, work in enumerate(data.get("work_experience") or []):
        if not work.get("company"):
            issues.append(
                _issue("business.empty_company", f"work_experience.{index}.company", "公司名称为空")
            )
        start, end = work.get("start_date"), work.get("end_date")
        if start and end and end not in {"至今", "present", "Present"} and end < start:
            issues.append(
                _issue(
                    "business.work_date_order",
                    f"work_experience.{index}.end_date",
                    "工作结束时间早于开始时间",
                )
            )
    for index, education in enumerate(data.get("education") or []):
        if not education.get("school"):
            issues.append(
                _issue("business.empty_school", f"education.{index}.school", "学校名称为空")
            )
    return issues


def validate_output(kind: str, raw_output: str) -> ValidationOutcome:
    if kind not in ENVELOPES:
        raise ValueError(f"不支持的文档类型：{kind}")
    try:
        payload = json.loads(
            raw_output,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
    except (json.JSONDecodeError, ValueError) as exc:
        return ValidationOutcome(
            format_valid=False,
            business_valid=False,
            issues=[
                _issue("format.invalid_json", "$", f"输出不是合法 JSON：{exc}", repairable=True)
            ],
            data={},
            confidence={},
            evidence={},
        )

    try:
        envelope = ENVELOPES[kind].model_validate(payload)
    except ValidationError as exc:
        return ValidationOutcome(
            format_valid=False,
            business_valid=False,
            issues=_structural_issues(exc),
            data={},
            confidence={},
            evidence={},
        )

    data = envelope.data.model_dump(mode="json")
    confidence = {
        key: max(0.0, min(1.0, float(value)))
        for key, value in envelope.confidence.items()
    }
    evidence = {str(key): str(value) for key, value in envelope.evidence.items()}
    business_issues = (
        _business_contract(data) if kind == "contract" else _business_resume(data)
    )
    return ValidationOutcome(
        format_valid=True,
        business_valid=not business_issues,
        issues=business_issues,
        data=data,
        confidence=confidence,
        evidence=evidence,
    )


def required_field_paths(kind: str, data: dict[str, Any]) -> list[str]:
    if kind == "contract":
        paths = ["title", "parties", "amount", "currency", "payment_terms"]
        if data.get("termination_clause") is not None:
            paths.append("termination_clause")
        if data.get("governing_law"):
            paths.append("governing_law")
        return paths
    paths = ["name", "email", "phone", "years_of_experience", "skills"]
    if data.get("work_experience"):
        paths.append("work_experience")
    if data.get("education"):
        paths.append("education")
    return paths


def low_confidence_paths(
    kind: str,
    data: dict[str, Any],
    confidence: dict[str, float],
    threshold: float,
) -> list[str]:
    missing = [
        path
        for path in required_field_paths(kind, data)
        if path not in confidence
    ]
    low = [
        path
        for path in required_field_paths(kind, data)
        if path in confidence and confidence[path] < threshold
    ]
    return sorted(set(missing + low))

