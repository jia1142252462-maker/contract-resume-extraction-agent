from __future__ import annotations

import json
import unittest

from app.config import PROJECT_ROOT, Settings
from app.extractors import ExtractionCandidate, classify_document
from app.pipeline import ExtractionPipeline
from app.service import ExtractionService


class BrokenExtractor:
    decoder_name = "broken-test-extractor"

    def extract(self, text, document_type, *, feedback, attempt):
        return ExtractionCandidate(
            raw_output=json.dumps({"data": {"amount": "wrong-type"}}),
            decoder=self.decoder_name,
        )


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.service = ExtractionService(Settings())
        cls.contract = (PROJECT_ROOT / "sample_documents" / "contract.txt").read_text(
            encoding="utf-8"
        )
        cls.resume = (PROJECT_ROOT / "sample_documents" / "resume.txt").read_text(
            encoding="utf-8"
        )

    def test_classifies_documents(self) -> None:
        self.assertEqual(classify_document(self.contract), "contract")
        self.assertEqual(classify_document(self.resume), "resume")

    def test_contract_runs_targeted_repair_and_passes(self) -> None:
        result = self.service.extract(self.contract)
        self.assertEqual(result.document_type, "contract")
        self.assertTrue(result.format_valid)
        self.assertTrue(result.business_valid)
        self.assertEqual(result.repair_attempts, 1)
        self.assertEqual(result.data["amount"], 286000)
        self.assertEqual(result.data["currency"], "CNY")
        self.assertEqual(len(result.data["parties"]), 2)
        self.assertIn("repair", [stage.node for stage in result.stages])

    def test_resume_extracts_nested_history(self) -> None:
        result = self.service.extract(self.resume)
        self.assertTrue(result.format_valid)
        self.assertTrue(result.business_valid)
        self.assertEqual(result.repair_attempts, 1)
        self.assertEqual(result.data["name"], "林晓舟")
        self.assertEqual(result.data["phone"], "13800138000")
        self.assertEqual(len(result.data["skills"]), 8)
        self.assertEqual(len(result.data["work_experience"]), 2)
        self.assertEqual(len(result.data["education"]), 1)

    def test_repair_can_be_disabled_while_low_confidence_is_reported(self) -> None:
        result = self.service.extract(self.contract, max_repairs=0)
        self.assertTrue(result.format_valid)
        self.assertTrue(result.business_valid)
        self.assertEqual(result.repair_attempts, 0)
        termination = next(field for field in result.fields if field.path == "termination_clause")
        self.assertEqual(termination.status, "low_confidence")

    def test_request_can_override_confidence_threshold(self) -> None:
        result = self.service.extract(
            self.contract,
            confidence_threshold=0.70,
        )
        self.assertEqual(result.confidence_threshold, 0.70)
        self.assertEqual(result.repair_attempts, 0)

    def test_max_attempt_bound_prevents_infinite_loop(self) -> None:
        pipeline = ExtractionPipeline(BrokenExtractor(), max_repair_attempts=2)
        state = pipeline.invoke("任意合同文本", requested_type="contract")
        self.assertFalse(state["format_valid"])
        self.assertEqual(state["repair_attempts"], 2)
        repair_stages = [stage for stage in state["stages"] if stage["node"] == "repair"]
        self.assertEqual(len(repair_stages), 2)
        self.assertEqual(state["stages"][-1]["node"], "finalize")


if __name__ == "__main__":
    unittest.main()

