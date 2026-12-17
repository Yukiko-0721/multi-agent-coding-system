"""API tests for the FastAPI backend."""
import os
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from app import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_ui_page_is_available():
    response = client.get("/ui")

    assert response.status_code == 200
    assert "V-Pilot 控制台" in response.text
    assert "Coder" in response.text
    assert "Protocol Expert" in response.text


def test_settings_endpoints_round_trip():
    response = client.post(
        "/api/settings",
        json={
            "default": {
                "api_key": "sk-default-12345678",
                "base_url": "https://default.example.com/v1",
                "model": "default-model",
            },
            "agents": {
                "coder": {
                    "api_key": "sk-coder-12345678",
                    "base_url": "https://coder.example.com/v1",
                    "model": "coder-model",
                }
            },
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["default"]["api_key_set"] is True
    assert data["default"]["base_url"] == "https://default.example.com/v1"
    assert data["default"]["model"] == "default-model"
    assert data["agents"]["coder"]["api_key_set"] is True
    assert data["agents"]["coder"]["base_url"] == "https://coder.example.com/v1"
    assert data["agents"]["coder"]["model"] == "coder-model"

    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["default"]["api_key_set"] is True
    assert data["agents"]["coder"]["api_key_set"] is True


def test_generate_endpoint_accepts_agent_specific_configs():
    response = client.post(
        "/api/generate",
        json={
            "code": "Write a MISRA C compliant CAN message send helper.",
            "language": "c",
            "context": "",
            "default_api_key": "sk-default-12345678",
            "default_base_url": "https://default.example.com/v1",
            "default_model": "default-model",
            "agents": {
                "coder": {
                    "api_key": "sk-coder-12345678",
                    "base_url": "https://coder.example.com/v1",
                    "model": "coder-model",
                },
                "safety": {
                    "api_key": "sk-safety-12345678",
                    "base_url": "https://safety.example.com/v1",
                    "model": "safety-model",
                },
            },
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "finished"
    assert data["code"]
    assert isinstance(data["protocol_findings"], list)
    assert isinstance(data["protocol_reviews"], list)
    assert isinstance(data["static_reviews"], list)
    assert isinstance(data["llm_reviews"], list)


def main():
    test_health_endpoint()
    test_ui_page_is_available()
    test_settings_endpoints_round_trip()
    test_generate_endpoint_accepts_agent_specific_configs()
    print("API tests passed.")


if __name__ == "__main__":
    main()
