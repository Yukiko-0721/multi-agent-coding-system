"""后台管理台接口测试。"""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from carla_admin import app as admin_app

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_SCENARIO = REPO_ROOT / "carla_sim" / "scenarios" / "baseline.json"


@pytest.fixture()
def client():
    return TestClient(admin_app.app)


@pytest.fixture()
def isolated_dirs(tmp_path, monkeypatch):
    scenarios = tmp_path / "scenarios"
    runs = tmp_path / "runs"
    scenarios.mkdir()
    runs.mkdir()
    monkeypatch.setattr(admin_app, "SCENARIOS_DIR", scenarios)
    monkeypatch.setattr(admin_app, "RUNS_DIR", runs)
    return scenarios, runs


def _write_scenario(directory: Path, name: str, **overrides):
    raw = json.loads(BASELINE_SCENARIO.read_text(encoding="utf-8"))
    raw["name"] = name
    raw.update(overrides)
    path = directory / f"{name}.json"
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_run(directory: Path, run_id: str, summary: dict, samples=None):
    run_dir = directory / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if samples is not None:
        lines = [json.dumps(row, ensure_ascii=False) for row in samples]
        (run_dir / "samples.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return run_dir


def test_health_and_index(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    index = client.get("/")
    assert index.status_code == 200
    assert "CARLA 安全仿真管理台" in index.text


def test_scenarios_list_and_validation(client, isolated_dirs):
    scenarios, _ = isolated_dirs
    _write_scenario(scenarios, "demo_ok")
    (scenarios / "demo_bad.json").write_text('{"name": "demo_bad", "attacks": "bad"}', encoding="utf-8")

    res = client.get("/api/scenarios")
    assert res.status_code == 200
    items = {item["name"]: item for item in res.json()["scenarios"]}
    assert items["demo_ok"]["valid"] is True
    assert items["demo_ok"]["duration"] == pytest.approx(20.0)
    assert items["demo_bad"]["valid"] is False
    assert items["demo_bad"]["error"]

    detail = client.get("/api/scenarios/demo_ok")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["valid"] is True
    assert payload["data"]["name"] == "demo_ok"


def test_scenario_update_rejects_invalid_and_accepts_valid(client, isolated_dirs):
    scenarios, _ = isolated_dirs
    _write_scenario(scenarios, "demo_edit")

    bad = client.put("/api/scenarios/demo_edit", json={"data": {"name": "demo_edit", "simulation": "oops"}})
    assert bad.status_code == 400
    assert "校验失败" in bad.json()["detail"]

    detail = client.get("/api/scenarios/demo_edit").json()
    data = detail["data"]
    data["description"] = "更新后的描述"
    ok = client.put("/api/scenarios/demo_edit", json={"data": data})
    assert ok.status_code == 200
    body = ok.json()
    assert body["ok"] is True
    assert body["scenario"]["description"] == "更新后的描述"

    renamed = client.put("/api/scenarios/demo_edit", json={"data": {**data, "name": "other"}})
    assert renamed.status_code == 400

    missing = client.put("/api/scenarios/no_such", json={"data": data})
    assert missing.status_code == 404
    illegal = client.get("/api/scenarios/bad..name")
    assert illegal.status_code in (400, 404)


def test_runs_scan_and_detail(client, isolated_dirs):
    _, runs = isolated_dirs
    summary = {
        "run_id": "tls_demo",
        "scenario": "tls_downgrade",
        "backend": "carla",
        "started_at": "2026-12-19T16:10:18+09:00",
        "simulation": {"ticks": 3},
        "metrics": {
            "max_cross_track_error_m": 1.641,
            "off_road": False,
            "collision": False,
            "tls_downgraded": 8,
            "replay_accepted": 0,
            "ota_firmware_accepted": 0,
        },
        "attacks": [{"type": "tls_downgrade", "success": True, "reason": "tls_downgraded"}],
        "cloud": {"hardened": False, "active_firmware": "1.0.0"},
    }
    samples = [
        {"t": 0.0, "speed": 1.0, "cross_track_error": 0.1, "attack_active": []},
        {"t": 0.05, "speed": 1.5, "cross_track_error": 1.7, "attack_active": ["tls_downgrade"]},
    ]
    _write_run(runs, "tls_demo", summary, samples)

    res = client.get("/api/runs")
    assert res.status_code == 200
    items = res.json()["runs"]
    assert len(items) == 1
    item = items[0]
    assert item["run_id"] == "tls_demo"
    assert item["has_cloud"] is True
    assert item["success_count"] == 1
    assert item["attack_count"] == 1
    assert item["tls_downgraded"] == 8

    detail = client.get("/api/runs/tls_demo")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["summary"]["scenario"] == "tls_downgrade"
    assert payload["samples"][1]["attack_active"] == ["tls_downgrade"]

    assert client.get("/api/runs/missing").status_code == 404
    assert client.get("/api/runs/bad$id").status_code == 400


def test_overview_counts(client, isolated_dirs):
    scenarios, runs = isolated_dirs
    _write_scenario(scenarios, "demo_ok")
    summary = {
        "run_id": "r1",
        "scenario": "baseline",
        "backend": "mock",
        "started_at": "2026-12-19T16:10:18+09:00",
        "simulation": {"ticks": 1},
        "metrics": {"max_cross_track_error_m": 0.5, "off_road": False, "collision": False},
        "attacks": [],
    }
    _write_run(runs, "r1", summary)
    # 避免 overview 触发真实 CARLA 探测
    import carla_admin.app as mod

    orig = mod._get_carla_status
    mod._get_carla_status = lambda force_probe=False: {"running": False, "host": "127.0.0.1", "rpc_port": 2000, "streaming_port": 2001, "checked_at": "2026-01-01T00:00:00+08:00", "probe": None}
    try:
        res = client.get("/api/overview")
    finally:
        mod._get_carla_status = orig
    assert res.status_code == 200
    body = res.json()
    assert body["scenario_count"] == 1
    assert body["run_count"] == 1
    assert body["latest_run"]["run_id"] == "r1"
    assert body["server"]["running"] is False


def test_run_validation_errors(client, isolated_dirs):
    scenarios, _ = isolated_dirs
    _write_scenario(scenarios, "demo_ok")

    bad_backend = client.post("/api/runs", json={"scenario": "demo_ok", "backend": "docker"})
    assert bad_backend.status_code == 400

    missing = client.post("/api/runs", json={"scenario": "nope", "backend": "mock"})
    assert missing.status_code == 404

    bad_run_id = client.post("/api/runs", json={"scenario": "demo_ok", "backend": "mock", "run_id": "a b"})
    assert bad_run_id.status_code == 400

    existing = isolated_dirs[1] / "dup"
    existing.mkdir()
    conflict = client.post("/api/runs", json={"scenario": "demo_ok", "backend": "mock", "run_id": "dup"})
    assert conflict.status_code == 409

    batch_empty = client.post("/api/runs/batch", json={"scenarios": [], "backend": "mock"})
    assert batch_empty.status_code == 400

    batch_bad_prefix = client.post("/api/runs/batch", json={"scenarios": ["demo_ok"], "backend": "mock", "prefix": "bad prefix"})
    assert batch_bad_prefix.status_code == 400


def test_mock_run_job_end_to_end(client, isolated_dirs):
    scenarios, runs = isolated_dirs
    source = json.loads(BASELINE_SCENARIO.read_text(encoding="utf-8"))
    source["name"] = "demo_fast"
    source["simulation"]["duration"] = 0.5
    source["simulation"]["dt"] = 0.05
    (scenarios / "demo_fast.json").write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")

    created = client.post("/api/runs", json={"scenario": "demo_fast", "backend": "mock", "run_id": "job_demo"})
    assert created.status_code == 200
    job = created.json()["job"]
    job_id = job["job_id"]

    final = None
    deadline = time.time() + 40
    while time.time() < deadline:
        detail = client.get(f"/api/jobs/{job_id}")
        assert detail.status_code == 200
        final = detail.json()["job"]
        if final["status"] in {"succeeded", "failed", "canceled"}:
            break
        time.sleep(0.25)

    assert final is not None
    assert final["status"] == "succeeded", final
    assert final["progress"] == pytest.approx(1.0)
    assert final["exit_code"] == 0
    assert (runs / "job_demo" / "summary.json").is_file()
    assert (runs / "job_demo" / "samples.jsonl").is_file()
    assert any("carla_sim.runner" in line for line in final["logs"])

    runs_res = client.get("/api/runs")
    assert any(item["run_id"] == "job_demo" for item in runs_res.json()["runs"])

    jobs = client.get("/api/jobs").json()["jobs"]
    assert any(item["job_id"] == job_id for item in jobs)
