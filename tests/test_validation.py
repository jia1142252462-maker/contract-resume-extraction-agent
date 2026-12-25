from __future__ import annotations

import json
import unittest

from app.validators import low_confidence_paths, validate_output

CONTRACT = {
    "data": {
        "document_type": "contract",
        "title": "测试合同",
        "contract_no": "T-001",
        "parties": [{"name": "甲公司", "role": "甲方", "registration_id": None}],
        "amount": 1000,
        "currency": "CNY",
        "signing_date": None,
        "effective_date": "2026-01-01",
        "expiration_date": "2026-12-31",
        "payment_terms": ["验收后 10 日内付款"],
        "termination_clause": "任何一方可提前 30 日通知终止",
        "governing_law": "适用中华人民共和国法律",
        "dispute_resolution": None,
    },
    "confidence": {
        "title": 0.95,
        "parties": 0.95,
        "amount": 0.96,
        "currency": 0.96,
        "payment_terms": 0.9,
        "termination_clause": 0.9,
        "governing_law": 0.9,
    },
    "evidence": {},
}


class ValidationTests(unittest.TestCase):
    def test_valid_contract_passes_both_layers(self) -> None:
        outcome = validate_output("contract", json.dumps(CONTRACT))
        self.assertTrue(outcome.format_valid)
        self.assertTrue(outcome.business_valid)
        self.assertEqual(outcome.issues, [])

    def test_invalid_json_is_format_failure(self) -> None:
        outcome = validate_output("contract", '{"data": ')
        self.assertFalse(outcome.format_valid)
        self.assertEqual(outcome.issues[0].code, "format.invalid_json")

    def test_wrong_type_is_schema_failure(self) -> None:
        payload = json.loads(json.dumps(CONTRACT))
        payload["data"]["amount"] = {"value": 1000}
        outcome = validate_output("contract", json.dumps(payload))
        self.assertFalse(outcome.format_valid)
        self.assertTrue(any(issue.code.startswith("schema.") for issue in outcome.issues))

    def test_missing_business_field_keeps_format_valid(self) -> None:
        payload = json.loads(json.dumps(CONTRACT))
        payload["data"]["amount"] = None
        outcome = validate_output("contract", json.dumps(payload))
        self.assertTrue(outcome.format_valid)
        self.assertFalse(outcome.business_valid)
        self.assertIn("business.missing_amount", {issue.code for issue in outcome.issues})

    def test_date_order_is_business_failure(self) -> None:
        payload = json.loads(json.dumps(CONTRACT))
        payload["data"]["expiration_date"] = "2025-12-31"
        outcome = validate_output("contract", json.dumps(payload))
        self.assertTrue(outcome.format_valid)
        self.assertFalse(outcome.business_valid)
        self.assertIn("business.date_order", {issue.code for issue in outcome.issues})

    def test_extra_field_is_rejected_by_schema(self) -> None:
        payload = json.loads(json.dumps(CONTRACT))
        payload["data"]["invented_field"] = "not allowed"
        outcome = validate_output("contract", json.dumps(payload))
        self.assertFalse(outcome.format_valid)

    def test_low_confidence_paths_are_detected(self) -> None:
        payload = json.loads(json.dumps(CONTRACT))
        payload["confidence"]["termination_clause"] = 0.6
        outcome = validate_output("contract", json.dumps(payload))
        low = low_confidence_paths("contract", outcome.data, outcome.confidence, 0.82)
        self.assertEqual(low, ["termination_clause"])


if __name__ == "__main__":
    unittest.main()

