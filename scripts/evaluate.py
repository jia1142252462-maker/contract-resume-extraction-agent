from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import PROJECT_ROOT, get_settings
from app.service import ExtractionService


def actual_value(data: dict, key: str):
    if key == "party_count":
        return len(data.get("parties", []))
    if key == "skills_count":
        return len(data.get("skills", []))
    if key == "work_count":
        return len(data.get("work_experience", []))
    if key == "education_count":
        return len(data.get("education", []))
    return data.get(key)


def main() -> None:
    parser = argparse.ArgumentParser(description="在小规模金标集上评估字段抽取")
    parser.add_argument(
        "--cases",
        type=Path,
        default=PROJECT_ROOT / "evaluation" / "cases.json",
    )
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    service = ExtractionService(get_settings())

    correct = 0
    total = 0
    format_passes = 0
    business_passes = 0
    for case in cases:
        source = (PROJECT_ROOT / case["text_path"]).read_text(encoding="utf-8")
        result = service.extract(source, document_type=case["document_type"])
        format_passes += int(result.format_valid)
        business_passes += int(result.business_valid)
        mismatches = []
        for key, expected in case["expected"].items():
            actual = actual_value(result.data, key)
            total += 1
            if actual == expected:
                correct += 1
            else:
                mismatches.append(f"{key}: expected={expected!r}, actual={actual!r}")
        marker = "PASS" if not mismatches else "FAIL"
        print(
            f"[{marker}] {case['id']} · repairs={result.repair_attempts} "
            f"· {result.latency_ms:.1f}ms"
        )
        for mismatch in mismatches:
            print("   -", mismatch)

    count = max(1, len(cases))
    print()
    print(f"样例数：{len(cases)}")
    print(f"格式合规率：{format_passes / count:.1%}")
    print(f"业务校验通过率：{business_passes / count:.1%}")
    print(f"字段级准确率：{correct / max(1, total):.1%}（{correct}/{total}）")
    print("说明：这是仓库内小样本回归结果，不等同于生产测试集或真实业务准确率。")


if __name__ == "__main__":
    main()

