from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.schemas import ENVELOPES


@dataclass(frozen=True)
class ExtractionCandidate:
    raw_output: str
    decoder: str


class Extractor(Protocol):
    decoder_name: str

    def extract(
        self,
        text: str,
        document_type: str,
        *,
        feedback: list[str],
        attempt: int,
    ) -> ExtractionCandidate: ...


def classify_document(text: str) -> str:
    contract_terms = [
        "合同",
        "协议",
        "甲方",
        "乙方",
        "委托方",
        "合同金额",
        "违约责任",
        "适用法律",
    ]
    resume_terms = [
        "简历",
        "候选人",
        "求职意向",
        "教育经历",
        "工作经历",
        "专业技能",
        "核心技能",
        "联系电话",
    ]
    contract_score = sum(text.count(term) for term in contract_terms)
    resume_score = sum(text.count(term) for term in resume_terms)
    return "contract" if contract_score >= resume_score else "resume"


def _normalize_date(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    match = re.search(r"((?:19|20)\d{2})[年./-](\d{1,2})[月./-](\d{1,2})日?", value)
    if not match:
        return None
    year, month, day = map(int, match.groups())
    return f"{year:04d}-{month:02d}-{day:02d}"


def _sentences(text: str) -> list[str]:
    normalized = re.sub(r"[ \t]+", " ", text)
    return [
        item.strip(" \n-•")
        for item in re.split(r"(?<=[。！？!?；;])\s*|\n+", normalized)
        if len(item.strip()) >= 4
    ]


def _labeled_value(text: str, labels: list[str]) -> str | None:
    alternatives = "|".join(re.escape(label) for label in labels)
    pattern = (
        rf"(?:^|\n)\s*#*\s*(?:{alternatives})\s*"
        rf"(?:[：:]\s*([^\n]+)|[ \t]*\n\s*([^\n]+))"
    )
    match = re.search(pattern, text)
    if not match:
        return None
    return (match.group(1) or match.group(2) or "").strip()


class DemoExtractor:
    decoder_name = "规则模板 + 字段自检（演示）"

    def extract(
        self,
        text: str,
        document_type: str,
        *,
        feedback: list[str],
        attempt: int,
    ) -> ExtractionCandidate:
        if document_type == "contract":
            data, confidence, evidence = self._contract(text, attempt, feedback)
        else:
            data, confidence, evidence = self._resume(text, attempt, feedback)
        envelope = {
            "data": data,
            "confidence": confidence,
            "evidence": evidence,
        }
        return ExtractionCandidate(
            raw_output=json.dumps(envelope, ensure_ascii=False),
            decoder=self.decoder_name,
        )

    def _contract(
        self, text: str, attempt: int, feedback: list[str]
    ) -> tuple[dict, dict[str, float], dict[str, str]]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        quoted_title = re.search(r"《([^》]{2,80}(?:合同|协议)[^》]*)》", text)
        if quoted_title:
            title = quoted_title.group(1)
            title_confidence = 0.95
        else:
            title_line = next(
                (line.lstrip("# ").strip() for line in lines if re.search(r"(合同|协议)", line)),
                "",
            )
            title = re.sub(r"^.*[:：]\s*", "", title_line)
            title_confidence = 0.78 if title else 0.1

        contract_no_match = re.search(
            r"(?:合同编号|协议编号|编号)\s*[：:]\s*([A-Za-z0-9][A-Za-z0-9._/-]{2,})",
            text,
        )
        contract_no = contract_no_match.group(1) if contract_no_match else None

        parties: list[dict] = []
        party_pattern = re.compile(
            r"(?:^|\n)\s*(甲方|乙方|买方|卖方|委托方|受托方)\s*[：:]\s*"
            r"([^\n（(]+)(?:[（(](?:统一社会信用代码|信用代码)?[：:]?\s*([A-Za-z0-9]{10,24})[）)])?"
        )
        seen_parties: set[str] = set()
        for role, name, registration_id in party_pattern.findall(text):
            clean_name = name.strip(" ，,。")
            if clean_name and clean_name not in seen_parties:
                parties.append(
                    {
                        "name": clean_name,
                        "role": role,
                        "registration_id": registration_id or None,
                    }
                )
                seen_parties.add(clean_name)

        amount: float | None = None
        currency = ""
        amount_line = next(
            (
                sentence
                for sentence in _sentences(text)
                if re.search(r"(合同|协议)?(?:总金额|金额|价款|总价|报酬)", sentence)
                and re.search(r"\d", sentence)
            ),
            "",
        )
        amount_match = re.search(
            r"(?:(人民币|美元|欧元|港币|RMB|CNY|USD|EUR|HKD)\s*)?"
            r"([0-9][0-9,]*(?:\.\d+)?)\s*(万)?\s*(?:元|美元|欧元|港元|港币|RMB|CNY|USD|EUR)?",
            amount_line,
        )
        if amount_match:
            marker = (amount_match.group(1) or amount_match.group(4) or "").upper()
            value = float(amount_match.group(2).replace(",", ""))
            amount = value * 10000 if amount_match.group(3) else value
            currency_map = {
                "人民币": "CNY",
                "元": "CNY",
                "RMB": "CNY",
                "CNY": "CNY",
                "美元": "USD",
                "USD": "USD",
                "欧元": "EUR",
                "EUR": "EUR",
                "港币": "HKD",
                "港元": "HKD",
                "HKD": "HKD",
            }
            currency = currency_map.get(marker, "CNY" if marker == "" else marker)

        def date_after(pattern: str) -> str | None:
            match = re.search(pattern, text)
            return _normalize_date(match.group(1)) if match else None

        signing_date = date_after(r"签订日期\s*[：:]?\s*([^\n，。]{8,20})")
        effective_date = date_after(r"(?:生效日期|自)\s*[：:]?\s*([^\n，。]{8,20})")
        expiration_date = date_after(
            r"(?:有效期至|到期日期|终止日期)\s*[：:]?\s*([^\n，。]{8,20})"
        )

        sentences = _sentences(text)
        payment_terms = [
            sentence
            for sentence in sentences
            if re.search(r"(付款|支付|结算|发票|预付款|尾款)", sentence)
            and not re.search(r"合同(?:总)?金额\s*[：:]", sentence)
        ][:6]
        termination_sentences = [
            sentence
            for sentence in sentences
            if re.search(r"(解除|终止)", sentence)
            and re.search(r"(通知|违约|提前|届满)", sentence)
        ]
        governing_law = next(
            (
                sentence
                for sentence in sentences
                if re.search(r"适用.{0,12}法律|准据法", sentence)
            ),
            None,
        )
        dispute_resolution = next(
            (
                sentence
                for sentence in sentences
                if re.search(r"(仲裁|诉讼|管辖法院|争议解决)", sentence)
            ),
            None,
        )

        termination_confidence = 0.80 if attempt == 0 else 0.92
        if "termination_clause" not in feedback:
            termination_confidence = min(0.96, termination_confidence)

        data = {
            "document_type": "contract",
            "title": title,
            "contract_no": contract_no,
            "parties": parties,
            "amount": amount,
            "currency": currency,
            "signing_date": signing_date,
            "effective_date": effective_date,
            "expiration_date": expiration_date,
            "payment_terms": payment_terms,
            "termination_clause": termination_sentences[0] if termination_sentences else None,
            "governing_law": governing_law,
            "dispute_resolution": dispute_resolution,
        }
        confidence = {
            "title": title_confidence,
            "parties": 0.95 if parties else 0.1,
            "amount": 0.96 if amount is not None else 0.1,
            "currency": 0.96 if currency else 0.1,
            "payment_terms": 0.89 if payment_terms else 0.1,
            "termination_clause": termination_confidence if termination_sentences else 0.1,
            "governing_law": 0.91 if governing_law else 0.1,
        }
        evidence = {
            "title": quoted_title.group(0) if quoted_title else title,
            "parties": "；".join(f"{party['role']}：{party['name']}" for party in parties),
            "amount": amount_line[:240],
            "payment_terms": payment_terms[0][:240] if payment_terms else "",
            "termination_clause": termination_sentences[0][:240] if termination_sentences else "",
            "governing_law": (governing_law or "")[:240],
        }
        return data, confidence, evidence

    def _resume(
        self, text: str, attempt: int, feedback: list[str]
    ) -> tuple[dict, dict[str, float], dict[str, str]]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        name = _labeled_value(text, ["姓名", "候选人", "求职者"])
        if not name:
            name = next(
                (
                    line.lstrip("# ").strip()
                    for line in lines[:4]
                    if 2 <= len(line.lstrip("# ").strip()) <= 8
                    and not re.search(r"(简历|求职|应聘)", line)
                ),
                "",
            )
        headline = _labeled_value(text, ["求职意向", "目标岗位", "应聘职位", "期望职位"]) or ""
        email_match = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)
        email = email_match.group(0) if email_match else ""
        phone_match = re.search(
            r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)",
            text,
        )
        phone = re.sub(r"\D", "", phone_match.group(0)) if phone_match else ""
        if phone.startswith("86") and len(phone) == 13:
            phone = phone[2:]
        location = _labeled_value(text, ["现居", "所在地", "所在城市", "居住地"]) or ""
        years = None
        years_match = re.search(
            r"(?:工作年限|工作经验)\s*[：:]?\s*(\d+(?:\.\d+)?)\s*年|(\d+(?:\.\d+)?)\s*年(?:以上)?(?:工作)?经验",
            text,
        )
        if years_match:
            years = float(years_match.group(1) or years_match.group(2))
        summary = _labeled_value(text, ["个人简介", "职业概述", "自我评价", "个人总结"]) or ""
        skills_value = _labeled_value(text, ["核心技能", "专业技能", "技能标签", "技能"])
        skills = []
        if skills_value:
            skills = [
                item.strip()
                for item in re.split(r"[/|、，,;；]", skills_value)
                if 1 <= len(item.strip()) <= 40
            ]

        work_experience = self._work_history(text)
        education = self._education_history(text)
        skill_confidence = 0.78 if attempt == 0 else 0.91

        data = {
            "document_type": "resume",
            "name": name,
            "email": email,
            "phone": phone,
            "location": location,
            "headline": headline,
            "years_of_experience": years,
            "summary": summary,
            "skills": skills,
            "education": education,
            "work_experience": work_experience,
        }
        confidence = {
            "name": 0.94 if name else 0.1,
            "email": 0.97 if email else 0.1,
            "phone": 0.96 if phone else 0.1,
            "years_of_experience": 0.93 if years is not None else 0.1,
            "skills": skill_confidence if skills else 0.1,
            "work_experience": 0.88 if work_experience else 0.1,
            "education": 0.91 if education else 0.1,
        }
        evidence = {
            "name": name,
            "email": email,
            "phone": phone,
            "headline": headline,
            "skills": skills_value or "",
            "work_experience": work_experience[0]["company"] if work_experience else "",
            "education": education[0]["school"] if education else "",
        }
        return data, confidence, evidence

    def _section(self, text: str, heading_pattern: str, next_headings: list[str]) -> str:
        start = re.search(rf"(?m)^\s*#*\s*(?:{heading_pattern})\s*$", text)
        if not start:
            start = re.search(rf"(?:{heading_pattern})\s*\n", text)
        if not start:
            return ""
        remainder = text[start.end() :]
        end_positions = []
        for heading in next_headings:
            found = re.search(rf"(?m)^\s*#*\s*(?:{heading})\s*$", remainder)
            if found:
                end_positions.append(found.start())
        return remainder[: min(end_positions)] if end_positions else remainder

    def _date_range(self, line: str) -> tuple[str | None, str | None, str]:
        pattern = re.compile(
            r"((?:19|20)\d{2}[./年]\d{1,2}月?)\s*[-—–~至]\s*"
            r"((?:19|20)\d{2}[./年]\d{1,2}月?|至今|今|present)",
            re.IGNORECASE,
        )
        match = pattern.search(line)
        if not match:
            return None, None, line
        start = re.sub(r"[年.]", "-", match.group(1)).rstrip("月-")
        end_raw = match.group(2)
        end = "至今" if end_raw.lower() in {"至今", "今", "present"} else re.sub(
            r"[年.]", "-", end_raw
        ).rstrip("月-")
        remainder = (line[: match.start()] + line[match.end() :]).strip(" |：:—-")
        return start, end, remainder

    def _work_history(self, text: str) -> list[dict]:
        section = self._section(
            text,
            "工作经历|工作经验|职业经历",
            ["教育经历|教育背景|项目经历", "技能|核心技能|证书"],
        )
        if not section:
            return []
        entries: list[dict] = []
        current: dict | None = None
        for raw_line in section.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            start, end, remainder = self._date_range(line)
            if start:
                pieces = [piece.strip() for piece in re.split(r"\s*[|｜]\s*", remainder)]
                current = {
                    "company": pieces[0] if pieces else "",
                    "title": pieces[1] if len(pieces) > 1 else "",
                    "start_date": start,
                    "end_date": end,
                    "highlights": [],
                }
                entries.append(current)
            elif current is not None and raw_line.lstrip().startswith(("-", "•", "·")):
                current["highlights"].append(line.lstrip("-•· "))
        return entries

    def _education_history(self, text: str) -> list[dict]:
        section = self._section(
            text,
            "教育经历|教育背景",
            ["工作经历|工作经验|项目经历", "技能|核心技能|证书"],
        )
        if not section:
            return []
        entries: list[dict] = []
        for raw_line in section.splitlines():
            start, end, remainder = self._date_range(raw_line.strip())
            if not start:
                continue
            pieces = [piece.strip() for piece in re.split(r"\s*[|｜]\s*", remainder)]
            entries.append(
                {
                    "school": pieces[0] if pieces else "",
                    "degree": pieces[1] if len(pieces) > 1 else "",
                    "major": pieces[2] if len(pieces) > 2 else "",
                    "start_date": start,
                    "end_date": end,
                }
            )
        return entries


PROMPT_TEMPLATE = """你是企业文档结构化抽取引擎。请从原文抽取字段，严格输出符合给定 JSON Schema 的对象。

规则：
1. 只记录原文明确出现或可直接规范化的事实，不得猜测；
2. 日期尽量转换为 ISO 8601，未知字段使用 null 或空数组；
3. confidence 为字段路径到 0~1 的置信度；evidence 为简短原文依据；
4. 输出结构固定为 {{"data": ..., "confidence": ..., "evidence": ...}}；
5. 必须使用 {schema_name} 对应的业务字段，不要增加 Schema 外的字段。

目标类型：{document_label}
{feedback_block}
原文：
{source_text}
"""


def _prompt(
    text: str,
    document_type: str,
    feedback: list[str],
    schema_name: str,
    document_label: str,
) -> str:
    feedback_block = ""
    if feedback:
        feedback_block = (
            "\n上一轮问题（必须针对修正）：\n"
            + "\n".join(f"- {item}" for item in feedback)
            + "\n"
        )
    return PROMPT_TEMPLATE.format(
        schema_name=schema_name,
        document_label=document_label,
        feedback_block=feedback_block,
        source_text=text,
    )


class OllamaConstrainedExtractor:
    decoder_name = "Ollama Structured Outputs（JSON Schema 语法约束）"

    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def extract(
        self,
        text: str,
        document_type: str,
        *,
        feedback: list[str],
        attempt: int,
    ) -> ExtractionCandidate:
        envelope = ENVELOPES[document_type]
        schema_name = envelope.__name__
        prompt = _prompt(
            text,
            document_type,
            feedback,
            f"{schema_name}（data 为实际业务 Schema）",
            "合同" if document_type == "contract" else "简历",
        )
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": envelope.model_json_schema(),
                    "options": {"temperature": 0, "seed": 42},
                },
            )
            response.raise_for_status()
            raw = response.json().get("message", {}).get("content", "").strip()
        if not raw:
            raise RuntimeError("Ollama 未返回结构化内容")
        return ExtractionCandidate(raw_output=raw, decoder=self.decoder_name)


class OutlinesConstrainedExtractor:
    decoder_name = "Outlines Logits Processor（Schema 自动机）"

    def __init__(
        self,
        model_name: str,
        *,
        device: str = "auto",
        max_new_tokens: int = 1400,
    ) -> None:
        try:
            import outlines
            import torch
        except ImportError as exc:
            raise RuntimeError(
                "Outlines 模式需要安装 requirements-outlines.txt"
            ) from exc

        resolved_device = (
            "cuda" if device == "auto" and torch.cuda.is_available() else device
        )
        if resolved_device == "auto":
            resolved_device = "cpu"
        self.outlines = outlines
        self.model = outlines.models.transformers(model_name, device=resolved_device)
        self.generators = {
            kind: outlines.generate.json(self.model, envelope)
            for kind, envelope in ENVELOPES.items()
        }
        self.max_new_tokens = max_new_tokens
        self._lock = threading.Lock()

    def extract(
        self,
        text: str,
        document_type: str,
        *,
        feedback: list[str],
        attempt: int,
    ) -> ExtractionCandidate:
        prompt = _prompt(
            text,
            document_type,
            feedback,
            ENVELOPES[document_type].__name__,
            "合同" if document_type == "contract" else "简历",
        )
        with self._lock:
            raw = self.generators[document_type](
                prompt,
                max_tokens=self.max_new_tokens,
            )
        if not isinstance(raw, str):
            raw = json.dumps(raw, ensure_ascii=False)
        return ExtractionCandidate(raw_output=raw, decoder=self.decoder_name)


def create_extractor(settings) -> Extractor:
    if settings.mode == "ollama":
        return OllamaConstrainedExtractor(
            settings.ollama_base_url,
            settings.ollama_model,
        )
    if settings.mode == "outlines":
        return OutlinesConstrainedExtractor(
            settings.outlines_model,
            device=settings.outlines_device,
            max_new_tokens=settings.model_max_new_tokens,
        )
    return DemoExtractor()

