"""V-Pilot CARLA 集成接口测试。"""
import os
import shutil
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from app import app

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
client = TestClient(app)

VALID_CARLA_SCRIPT = '''"""测试用合规控制器。"""


def create_controller(config: dict):
    class Controller:
        def step(self, obs: dict) -> dict:
            return {"throttle": 0.2, "steer": 0.0, "brake": 0.0}

    return Controller()
'''

INVALID_CARLA_SCRIPT = '''def create_controller(config):
    return object()
'''


def _write_output_file(name: str, content: str) -> str:
    output_dir = os.path.join(REPO_ROOT, "output")
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, name)
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)
    return path


def test_list_carla_scenarios():
    response = client.get("/api/carla/scenarios")
    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    names = {item["name"] for item in scenarios}
    expected = {
        "baseline",
        "gnss_spoof",
        "can_override",
        "can_dos",
        "someip_uds_vulnerable",
        "someip_uds_hardened",
        "scenario_ghost_vehicle",
        "tls_downgrade",
        "app_replay",
        "ota_firmware_replace",
    }
    assert expected <= names
    for item in scenarios:
        assert set(item) == {"name", "description", "attack_types", "duration"}
    baseline = next(item for item in scenarios if item["name"] == "baseline")
    assert baseline["attack_types"] == []
    assert baseline["duration"] == pytest.approx(20.0)
    gnss = next(item for item in scenarios if item["name"] == "gnss_spoof")
    assert gnss["attack_types"] == ["gnss_spoof"]
    for name in ("tls_downgrade", "app_replay", "ota_firmware_replace"):
        item = next(item for item in scenarios if item["name"] == name)
        assert item["attack_types"] == [name]


def test_run_baseline_mock():
    response = client.post("/api/carla/run", json={"scenario": "baseline", "backend": "mock"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "ok"
    run_id = data["run_id"]
    assert run_id.startswith("baseline_")
    assert data["summary"]["backend"] == "mock"
    assert data["summary"]["run_id"] == run_id
    run_dir = os.path.join(REPO_ROOT, "carla_sim", "runs", run_id)
    try:
        assert os.path.isfile(os.path.join(run_dir, "summary.json"))
        assert os.path.isfile(os.path.join(run_dir, "samples.jsonl"))
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


@pytest.mark.parametrize(
    "scenario,metric",
    [
        ("tls_downgrade", "tls_downgraded"),
        ("app_replay", "replay_accepted"),
        ("ota_firmware_replace", "ota_firmware_accepted"),
    ],
)
def test_run_cloud_attack_scenario_mock(scenario, metric):
    response = client.post("/api/carla/run", json={"scenario": scenario, "backend": "mock"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "ok"
    run_id = data["run_id"]
    assert data["summary"]["backend"] == "mock"
    assert data["summary"]["metrics"][metric] >= 1
    run_dir = os.path.join(REPO_ROOT, "carla_sim", "runs", run_id)
    try:
        assert os.path.isfile(os.path.join(run_dir, "summary.json"))
        assert os.path.isfile(os.path.join(run_dir, "samples.jsonl"))
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


@pytest.mark.parametrize(
    "payload",
    [
        {"scenario": "../x", "backend": "mock"},
        {"scenario": "does_not_exist", "backend": "mock"},
        {"scenario": "baseline", "backend": "bad"},
        {"scenario": "baseline", "backend": "carla", "host": ""},
    ],
)
def test_run_rejects_invalid_requests(payload):
    response = client.post("/api/carla/run", json=payload)
    assert response.status_code == 400


def test_run_with_controller_file():
    filename = "test_carla_controller_valid_20261217.py"
    path = _write_output_file(filename, VALID_CARLA_SCRIPT)
    run_dir = None
    try:
        response = client.post(
            "/api/carla/run",
            json={"scenario": "baseline", "backend": "mock", "controller_file": filename},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        controller = data["summary"]["controller"].replace("\\", "/")
        assert controller.endswith(filename)
        run_dir = os.path.join(REPO_ROOT, "carla_sim", "runs", data["run_id"])
    finally:
        if os.path.isfile(path):
            os.remove(path)
        if run_dir and os.path.isdir(run_dir):
            shutil.rmtree(run_dir, ignore_errors=True)


def test_run_rejects_invalid_controller_file():
    filename = "test_carla_controller_invalid_20261217.py"
    path = _write_output_file(filename, INVALID_CARLA_SCRIPT)
    try:
        response = client.post(
            "/api/carla/run",
            json={"scenario": "baseline", "backend": "mock", "controller_file": filename},
        )
        assert response.status_code == 400
    finally:
        if os.path.isfile(path):
            os.remove(path)


def test_run_rejects_controller_file_traversal():
    response = client.post(
        "/api/carla/run",
        json={
            "scenario": "baseline",
            "backend": "mock",
            "controller_file": "../server/app.py",
        },
    )
    assert response.status_code == 400
