"""接口测试：复判接口返回 L1 草稿、写入 pending、可读回。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import create_app
from app.config import Settings
from app.model_client import MockModelClient
from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS


def _client() -> TestClient:
    app = create_app(
        Settings(batch_size=30, context_size=1, min_model_confidence=0.5),
        client=MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS),
    )
    return TestClient(app)


def test_healthz_reports_prompt_version_and_no_secret_flags() -> None:
    payload = _client().get("/healthz").json()
    assert payload["status"] == "ok"
    assert payload["prompt_version"] == "ip.sensitive.v1"
    config = payload["config"]
    assert config["batch_size"] == 30
    assert config["context_size"] == 1
    assert "model_api_key" not in config
    assert config["model_api_key_configured"] is False


def test_recheck_returns_pending_draft_flags() -> None:
    client = _client()
    body = {
        "document_id": "doc-api-1",
        "text": "本周走访了澄川智造。\n\n对接人陈默留了手机号 13900001234。\n\n保密条款不得外传。",
    }
    response = client.post("/api/ip-sensitive/recheck", json=body)
    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == "doc-api-1"
    assert data["records_written"] == len(data["flags"])
    assert data["flags"]
    assert {flag["disposition"] for flag in data["flags"]} == {"pending"}
    quotes = {flag["quote"] for flag in data["flags"]}
    assert "13900001234" in quotes


def test_recheck_writes_rows_readable_via_list_endpoint() -> None:
    client = _client()
    body = {"document_id": "doc-api-2", "text": "保密条款需要单独保管，手机号 13900001234。"}
    written = client.post("/api/ip-sensitive/recheck", json=body).json()
    listed = client.get("/api/ip-sensitive/flags", params={"document_id": "doc-api-2"}).json()
    assert len(listed) == len(written["flags"])
    assert [row["quote"] for row in listed] == [flag["quote"] for flag in written["flags"]]


def test_recheck_twice_does_not_duplicate_rows() -> None:
    client = _client()
    body = {"document_id": "doc-api-3", "text": "保密条款需要单独保管，手机号 13900001234。"}
    first = client.post("/api/ip-sensitive/recheck", json=body).json()
    second = client.post("/api/ip-sensitive/recheck", json=body).json()
    assert first["records_written"] == len(first["flags"])
    assert second["records_written"] == 0
    listed = client.get("/api/ip-sensitive/flags", params={"document_id": "doc-api-3"}).json()
    assert len(listed) == len(first["flags"])


def test_recheck_rejects_empty_text() -> None:
    client = _client()
    response = client.post("/api/ip-sensitive/recheck", json={"document_id": "doc-api-4", "text": ""})
    assert response.status_code == 422


def test_flags_endpoint_filters_by_disposition() -> None:
    client = _client()
    body = {"document_id": "doc-api-5", "text": "保密条款需要单独保管。"}
    client.post("/api/ip-sensitive/recheck", json=body)
    pending = client.get(
        "/api/ip-sensitive/flags", params={"document_id": "doc-api-5", "disposition": "pending"}
    ).json()
    confirmed = client.get(
        "/api/ip-sensitive/flags", params={"document_id": "doc-api-5", "disposition": "confirmed"}
    ).json()
    assert pending and confirmed == []
