"""API tests for the FastAPI backend."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from app import app
from app import _read_text_file


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_ui_page_is_available():
    response = client.get("/ui")

    assert response.status_code == 200
    assert "V-Pilot 控制台" in response.text
    assert "复制代码" in response.text
    assert "文件搜索" in response.text


def test_settings_endpoints_round_trip():
    response = client.post(
        "/api/settings",
        json={
            "llm_api_key": "sk-test-12345678",
            "llm_base_url": "https://example.com/v1",
            "llm_model": "demo-model",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["llm_api_key_set"] is True
    assert data["llm_base_url"] == "https://example.com/v1"
    assert data["llm_model"] == "demo-model"

    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["llm_api_key_set"] is True
    assert data["llm_base_url"] == "https://example.com/v1"
    assert data["llm_model"] == "demo-model"


def test_artifact_list_and_read_endpoint():
    response = client.get("/api/artifacts")
    assert response.status_code == 200
    data = response.json()
    assert "logs" in data
    assert "outputs" in data

    if data["logs"]:
        filename = data["logs"][0]["name"]
        file_response = client.get(f"/api/artifacts/log/{filename}")
        assert file_response.status_code == 200
        assert file_response.json()["name"] == filename


def test_read_text_file_supports_utf8_bom(tmp_path: Path):
    path = tmp_path / "bom.txt"
    path.write_bytes(b"\xef\xbb\xbf\xe4\xb8\xad\xe6\x96\x87\n")

    content = _read_text_file(str(path))

    assert content == "中文\n"


def test_read_text_file_supports_gbk_fallback(tmp_path: Path):
    path = tmp_path / "gbk.txt"
    path.write_bytes("中文内容".encode("gbk"))

    content = _read_text_file(str(path))

    assert content == "中文内容"


def test_generate_endpoint_returns_workflow_metadata():
    response = client.post(
        "/api/generate",
        json={
            "code": "Write a MISRA C compliant CAN message send helper.",
            "language": "c",
            "context": "",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "finished"
    assert data["code"]
    assert data["iterations"] > 0
    assert data["session_id"]
    assert data["log_file"]
    assert data["output_file"]
    assert isinstance(data["reviews"], list)
    assert isinstance(data["review_history"], list)
    assert isinstance(data["protocol_findings"], list)
    assert any(finding["protocol"] == "CAN" for finding in data["protocol_findings"])


def main():
    test_health_endpoint()
    test_ui_page_is_available()
    test_settings_endpoints_round_trip()
    test_artifact_list_and_read_endpoint()
    test_generate_endpoint_returns_workflow_metadata()
    print("API tests passed.")


if __name__ == "__main__":
    main()
