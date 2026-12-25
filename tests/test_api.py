from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT, Settings
from app.main import app
from app.service import ExtractionService


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        app.state.service = ExtractionService(Settings())
        cls.client = TestClient(app)
        cls.contract = (PROJECT_ROOT / "sample_documents" / "contract.txt").read_text(
            encoding="utf-8"
        )

    def test_home_health_and_schemas(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("文析", home.text)
        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["schema_count"], 2)
        schema = self.client.get("/api/schemas/contract")
        self.assertEqual(schema.status_code, 200)
        self.assertIn("business_schema", schema.json())

    def test_extract_endpoint(self) -> None:
        response = self.client.post(
            "/api/extract",
            json={"text": self.contract, "document_type": "auto"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["document_type"], "contract")
        self.assertTrue(payload["format_valid"])
        self.assertTrue(payload["business_valid"])
        self.assertEqual(payload["repair_attempts"], 1)

    def test_file_extract_endpoint(self) -> None:
        response = self.client.post(
            "/api/extract/file?document_type=contract&max_repairs=1",
            files={
                "file": (
                    "contract.txt",
                    self.contract.encode("utf-8"),
                    "text/plain",
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"]["data"]["amount"], 286000)

    def test_empty_text_is_rejected(self) -> None:
        response = self.client.post("/api/extract", json={"text": ""})
        self.assertEqual(response.status_code, 422)

    def test_review_endpoint_revalidates_manual_changes(self) -> None:
        extracted = self.client.post(
            "/api/extract",
            json={"text": self.contract, "document_type": "contract"},
        ).json()
        data = extracted["data"]
        data["amount"] = 300000
        response = self.client.post(
            "/api/review",
            json={
                "document_type": "contract",
                "data": data,
                "confidence": {"amount": 1.0},
                "evidence": {"amount": "人工复核修改"},
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["format_valid"])
        self.assertTrue(response.json()["business_valid"])
        self.assertEqual(response.json()["data"]["amount"], 300000)

        data["amount"] = -1
        invalid = self.client.post(
            "/api/review",
            json={"document_type": "contract", "data": data},
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(invalid.json()["business_valid"])
        self.assertIn(
            "business.invalid_amount",
            {issue["code"] for issue in invalid.json()["issues"]},
        )

    def test_unsupported_upload_is_rejected(self) -> None:
        response = self.client.post(
            "/api/extract/file",
            files={"file": ("payload.exe", b"not a document", "application/octet-stream")},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()

