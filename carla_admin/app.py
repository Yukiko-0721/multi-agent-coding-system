"""CARLA 安全仿真管理台后端（FastAPI）。

提供场景管理、异步运行任务队列、CARLA 服务端启停/探测、运行记录与
样本数据查询，并托管静态管理页面与已有数据报告。
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from queue import Queue
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
HOST_ROOT = REPO_ROOT.parent
SCENARIOS_DIR = REPO_ROOT / "carla_sim" / "scenarios"
RUNS_DIR = REPO_ROOT / "carla_sim" / "runs"
STATIC_DIR = PACKAGE_DIR / "static"
DATA_REPORT_DIR = HOST_ROOT / "data_report"
SCREENSHOTS_DIR = HOST_ROOT / "screenshots"
START_CARLA_SCRIPT = HOST_ROOT / "start_carla_server.ps1"
PROBE_SCRIPT = HOST_ROOT / "tools" / "probe_carla.py"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from carla_sim.config import ConfigError, validate_scenario  # noqa: E402

SCENARIO_RE = re.compile(r"^[A-Za-z0-9_-]+$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
BATCH_PREFIX_RE = re.compile(r"^[A-Za-z0-9_-]+$")

app = FastAPI(title="CARLA 安全仿真管理台", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ScenarioUpdateRequest(BaseModel):
    data: Dict[str, Any]


class RunRequest(BaseModel):
    scenario: str
    backend: str = "mock"
    host: str = "127.0.0.1"
    port: int = 2000
    run_id: Optional[str] = ""


class BatchRunRequest(BaseModel):
    scenarios: List[str]
    backend: str = "mock"
    host: str = "127.0.0.1"
    port: int = 2000
    prefix: Optional[str] = ""


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _scenario_path(name: str) -> Path:
    if not isinstance(name, str) or not SCENARIO_RE.match(name):
        raise HTTPException(status_code=400, detail="非法场景名。")
    path = SCENARIOS_DIR / f"{name}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="场景不存在。")
    return path


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def _scenario_item(path: Path) -> dict:
    raw = {}
    valid = True
    error = ""
    try:
        raw = _read_json(path)
        if not isinstance(raw, dict):
            raise ValueError("场景文件顶层必须是 JSON 对象")
        validate_scenario(raw)
    except Exception as exc:  # noqa: BLE001
        valid = False
        error = str(exc)
        if not isinstance(raw, dict):
            raw = {}
    simulation = raw.get("simulation") if isinstance(raw.get("simulation"), dict) else {}
    bus = raw.get("bus") if isinstance(raw.get("bus"), dict) else {}
    service_layer = raw.get("service_layer") if isinstance(raw.get("service_layer"), dict) else {}
    cloud_layer = raw.get("cloud_layer") if isinstance(raw.get("cloud_layer"), dict) else {}
    attacks = raw.get("attacks") if isinstance(raw.get("attacks"), list) else []
    name = raw.get("name") or path.stem
    return {
        "name": name,
        "file": path.name,
        "description": raw.get("description", ""),
        "duration": float(simulation.get("duration", 20.0) or 20.0),
        "dt": float(simulation.get("dt", 0.05) or 0.05),
        "attack_types": [
            item.get("type") for item in attacks if isinstance(item, dict) and item.get("type")
        ],
        "attack_count": len(attacks),
        "bus_enabled": bool(bus.get("enabled", False)),
        "bus_kind": bus.get("kind", "can"),
        "service_layer_enabled": bool(service_layer.get("enabled", False)),
        "service_layer_hardened": bool(service_layer.get("hardened", False)),
        "cloud_layer_enabled": bool(cloud_layer.get("enabled", False)),
        "cloud_layer_hardened": bool(cloud_layer.get("hardened", False)),
        "valid": valid,
        "error": error,
        "mtime": path.stat().st_mtime,
    }


def _list_scenarios() -> List[dict]:
    if not SCENARIOS_DIR.is_dir():
        return []
    items = []
    for path in sorted(SCENARIOS_DIR.glob("*.json")):
        try:
            items.append(_scenario_item(path))
        except Exception:  # noqa: BLE001
            continue
    return items


# ---------------------------------------------------------------------------
# CARLA 服务端状态与控制
# ---------------------------------------------------------------------------
_carla_probe_cache: Dict[str, Any] = {"at": 0.0, "data": None}
_carla_start_proc = None


def _tcp_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            return sock.connect_ex((host, int(port))) == 0
    except OSError:
        return False


def _probe_carla() -> dict:
    if not PROBE_SCRIPT.is_file():
        return {"ok": False, "error": "未找到 tools/probe_carla.py"}
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            [sys.executable, str(PROBE_SCRIPT), "127.0.0.1", "2000"],
            cwd=str(HOST_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "探测超时"}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    if completed.returncode != 0:
        tail = (completed.stderr or completed.stdout or "").strip().splitlines()[-3:]
        return {"ok": False, "error": " / ".join(tail) or f"探测失败（退出码 {completed.returncode}）"}
    info: Dict[str, Any] = {"ok": True}
    for line in (completed.stdout or "").splitlines():
        text = line.strip()
        if text.startswith("server_version:"):
            info["server_version"] = text.split(":", 1)[1].strip()
        elif text.startswith("client_version:"):
            info["client_version"] = text.split(":", 1)[1].strip()
        elif text.startswith("map:"):
            rest = text.split(":", 1)[1].strip()
            if "spawn points:" in rest:
                map_name, spawn = rest.split("spawn points:", 1)
                info["map"] = map_name.strip()
                try:
                    info["spawn_points"] = int(spawn.strip())
                except ValueError:
                    pass
            else:
                info["map"] = rest
        elif text.startswith("settings:"):
            info["settings"] = text.split(":", 1)[1].strip()
        elif text.startswith("available maps:"):
            info["available_maps"] = text.split(":", 1)[1].strip()
    return info


def _get_carla_status(force_probe: bool = False) -> dict:
    running = _tcp_open("127.0.0.1", 2000, 0.4)
    status: Dict[str, Any] = {
        "running": running,
        "host": "127.0.0.1",
        "rpc_port": 2000,
        "streaming_port": 2001,
        "checked_at": _now_iso(),
        "probe": None,
    }
    if not running:
        status["starting"] = bool(_carla_start_proc is not None and _carla_start_proc.poll() is None)
        return status
    now = time.time()
    if force_probe or _carla_probe_cache["data"] is None or now - _carla_probe_cache["at"] > 15:
        data = _probe_carla()
        _carla_probe_cache["at"] = now
        _carla_probe_cache["data"] = data
    status["probe"] = _carla_probe_cache["data"]
    return status


def _creationflags() -> int:
    return 0x08000000 if os.name == "nt" else 0


# ---------------------------------------------------------------------------
# 异步运行任务队列
# ---------------------------------------------------------------------------
_jobs: Dict[str, dict] = {}
_jobs_lock = threading.Lock()
_job_queue: "Queue[str]" = Queue()
_worker_thread: Optional[threading.Thread] = None


def _ensure_worker() -> None:
    global _worker_thread
    if _worker_thread is not None and _worker_thread.is_alive():
        return
    _worker_thread = threading.Thread(target=_worker_loop, name="carla-admin-worker", daemon=True)
    _worker_thread.start()


def _job_public(job: dict, include_logs: bool = False) -> dict:
    data = {
        "job_id": job["job_id"],
        "scenario": job["scenario"],
        "backend": job["backend"],
        "host": job["host"],
        "port": job["port"],
        "run_id": job["run_id"],
        "status": job["status"],
        "progress": round(float(job.get("progress", 0.0)), 4),
        "created_at": job["created_at"],
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
        "exit_code": job.get("exit_code"),
        "error": job.get("error"),
        "expected_ticks": job.get("expected_ticks"),
    }
    if include_logs:
        data["logs"] = list(job.get("logs", []))
    else:
        data["log_tail"] = list(job.get("logs", []))[-6:]
    return data


def _append_log(job: dict, line: str) -> None:
    logs = job.setdefault("logs", [])
    logs.append(line)
    if len(logs) > 500:
        del logs[: len(logs) - 500]


def _count_samples(path: Path) -> int:
    try:
        with open(path, "rb") as file:
            return file.read().count(b"\n")
    except OSError:
        return 0


def _expected_ticks(scenario_name: str) -> int:
    try:
        path = SCENARIOS_DIR / f"{scenario_name}.json"
        raw = _read_json(path)
        simulation = raw.get("simulation") or {}
        duration = float(simulation.get("duration", 20.0))
        dt = float(simulation.get("dt", 0.05))
        if dt > 0 and duration > 0:
            return int(round(duration / dt))
    except Exception:  # noqa: BLE001
        pass
    return 400


def _unique_run_id(base: str) -> str:
    base = (base or "run").strip()
    if not RUN_ID_RE.match(base):
        base = re.sub(r"[^A-Za-z0-9_.-]+", "_", base).strip("._-") or "run"
    candidate = base
    index = 2
    while (RUNS_DIR / candidate).exists():
        candidate = f"{base}_{index}"
        index += 1
    return candidate


def _auto_run_id(scenario: str) -> str:
    base = f"{scenario}_{datetime.now():%Y%m%d_%H%M%S}"
    return _unique_run_id(base)


def _validate_run_request(backend: str, host: str, port: int) -> tuple:
    backend = (backend or "mock").strip().lower()
    if backend not in {"mock", "carla"}:
        raise HTTPException(status_code=400, detail="backend 必须是 mock 或 carla。")
    host = (host or "").strip()
    if backend == "carla" and not host:
        raise HTTPException(status_code=400, detail="backend=carla 时必须填写 host。")
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="port 必须是整数。")
    if not (1 <= port <= 65535):
        raise HTTPException(status_code=400, detail="port 超出范围。")
    if backend == "carla" and host in {"127.0.0.1", "localhost"} and not _tcp_open(host, port, 0.4):
        raise HTTPException(status_code=400, detail="CARLA 服务端未运行，请先启动服务端。")
    return backend, host, port


def _create_job(
    scenario: str,
    backend: str,
    host: str,
    port: int,
    run_id: str = "",
) -> dict:
    scenario_path = _scenario_path(scenario)
    backend, host, port = _validate_run_request(backend, host, port)
    requested = (run_id or "").strip()
    if requested:
        if not RUN_ID_RE.match(requested):
            raise HTTPException(status_code=400, detail="run_id 只能包含字母、数字、下划线、点和短横线。")
        if (RUNS_DIR / requested).exists():
            raise HTTPException(status_code=409, detail=f"run_id 已存在: {requested}")
        final_run_id = requested
    else:
        final_run_id = _auto_run_id(scenario)
    job_id = uuid.uuid4().hex[:12]
    job = {
        "job_id": job_id,
        "scenario": scenario,
        "backend": backend,
        "host": host,
        "port": port,
        "run_id": final_run_id,
        "status": "queued",
        "progress": 0.0,
        "created_at": _now_iso(),
        "started_at": None,
        "finished_at": None,
        "exit_code": None,
        "error": None,
        "logs": [],
        "cancel_requested": False,
        "expected_ticks": _expected_ticks(scenario),
        "scenario_path": str(scenario_path),
    }
    with _jobs_lock:
        _jobs[job_id] = job
        # 限制内存中的历史任务数量
        if len(_jobs) > 120:
            finished = [item for item in _jobs.values() if item["status"] in {"succeeded", "failed", "canceled"}]
            finished.sort(key=lambda item: item.get("finished_at") or item["created_at"])
            for old in finished[: len(_jobs) - 100]:
                _jobs.pop(old["job_id"], None)
    _ensure_worker()
    _job_queue.put(job_id)
    return job


def _run_job(job: dict) -> None:
    job["status"] = "running"
    job["started_at"] = _now_iso()
    scenario_path = Path(job["scenario_path"])
    cmd = [
        sys.executable,
        "-m",
        "carla_sim.runner",
        "--scenario",
        str(scenario_path),
        "--backend",
        job["backend"],
        "--run-id",
        job["run_id"],
        "--output-dir",
        str(RUNS_DIR),
    ]
    if job["backend"] == "carla":
        cmd.extend(["--host", job["host"], "--port", str(job["port"])])
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    samples_path = RUNS_DIR / job["run_id"] / "samples.jsonl"
    _append_log(job, "$ " + " ".join(cmd))
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            bufsize=1,
        )
    except OSError as exc:
        job["status"] = "failed"
        job["error"] = f"启动仿真进程失败: {exc}"
        job["finished_at"] = _now_iso()
        return

    def _reader() -> None:
        try:
            if proc.stdout is None:
                return
            for line in proc.stdout:
                _append_log(job, line.rstrip())
        except Exception:  # noqa: BLE001
            pass

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()
    terminated = False
    expected = max(int(job.get("expected_ticks") or 400), 1)
    while proc.poll() is None:
        if job.get("cancel_requested") and not terminated:
            terminated = True
            _append_log(job, "[admin] 收到取消请求，正在终止仿真进程...")
            try:
                proc.terminate()
            except OSError:
                pass
        if samples_path.is_file():
            count = _count_samples(samples_path)
            job["progress"] = min(0.99, count / expected)
        time.sleep(0.2)
    proc.wait()
    reader.join(timeout=1.0)
    job["exit_code"] = proc.returncode
    job["finished_at"] = _now_iso()
    if job.get("cancel_requested"):
        job["status"] = "canceled"
        job["error"] = "任务已取消"
        return
    summary_path = RUNS_DIR / job["run_id"] / "summary.json"
    if proc.returncode == 0 and summary_path.is_file():
        job["status"] = "succeeded"
        job["progress"] = 1.0
    else:
        job["status"] = "failed"
        job["error"] = "仿真未生成 summary.json 或进程异常退出"
        if proc.returncode not in (0, None):
            job["error"] += f"（退出码 {proc.returncode}）"


def _worker_loop() -> None:
    while True:
        job_id = _job_queue.get()
        try:
            with _jobs_lock:
                job = _jobs.get(job_id)
            if job is None:
                continue
            if job.get("cancel_requested"):
                job["status"] = "canceled"
                job["finished_at"] = _now_iso()
                job["error"] = "任务已取消"
                continue
            try:
                _run_job(job)
            except Exception as exc:  # noqa: BLE001
                job["status"] = "failed"
                job["finished_at"] = _now_iso()
                job["error"] = f"后台任务异常: {exc}"
        finally:
            _job_queue.task_done()


# ---------------------------------------------------------------------------
# 运行记录
# ---------------------------------------------------------------------------
def _run_public(item: dict) -> dict:
    summary = item["summary"]
    metrics = summary.get("metrics") or {}
    attacks = summary.get("attacks") or []
    attack_items = []
    for attack in attacks:
        if isinstance(attack, dict):
            attack_items.append(
                {
                    "type": attack.get("type"),
                    "success": bool(attack.get("success")),
                    "reason": attack.get("reason"),
                }
            )
    return {
        "run_id": item["run_id"],
        "scenario": summary.get("scenario", ""),
        "backend": summary.get("backend", ""),
        "started_at": summary.get("started_at", ""),
        "mtime": item["mtime"],
        "ticks": (summary.get("simulation") or {}).get("ticks"),
        "attacks": attack_items,
        "attack_count": len(attack_items),
        "success_count": sum(1 for attack in attack_items if attack["success"]),
        "max_cross_track_error_m": metrics.get("max_cross_track_error_m"),
        "off_road": metrics.get("off_road"),
        "collision": metrics.get("collision"),
        "tls_downgraded": metrics.get("tls_downgraded", 0),
        "replay_accepted": metrics.get("replay_accepted", 0),
        "ota_firmware_accepted": metrics.get("ota_firmware_accepted", 0),
        "has_cloud": "cloud" in summary,
        "has_samples": item["has_samples"],
    }


def _scan_runs() -> List[dict]:
    if not RUNS_DIR.is_dir():
        return []
    dirs = []
    for child in RUNS_DIR.iterdir():
        if child.is_dir() and (child / "summary.json").is_file():
            try:
                dirs.append((child.stat().st_mtime, child))
            except OSError:
                continue
    dirs.sort(key=lambda pair: pair[0], reverse=True)
    results = []
    for mtime, directory in dirs[:300]:
        try:
            summary = _read_json(directory / "summary.json")
            if not isinstance(summary, dict):
                continue
        except Exception:  # noqa: BLE001
            continue
        results.append(
            {
                "run_id": directory.name,
                "summary": summary,
                "mtime": mtime,
                "has_samples": (directory / "samples.jsonl").is_file(),
                "dir": directory,
            }
        )
    return results


@app.get("/api/health")
def api_health():
    return {"status": "ok", "time": _now_iso()}


@app.get("/api/overview")
def api_overview():
    scenarios = _list_scenarios()
    runs = _scan_runs()
    with _jobs_lock:
        job_values = list(_jobs.values())
    queued = sum(1 for job in job_values if job["status"] == "queued")
    running = sum(1 for job in job_values if job["status"] == "running")
    return {
        "scenario_count": len(scenarios),
        "run_count": len(runs),
        "queued_jobs": queued,
        "running_jobs": running,
        "latest_run": _run_public(runs[0]) if runs else None,
        "cloud_scenarios": sum(1 for item in scenarios if item.get("cloud_layer_enabled")),
        "server": _get_carla_status(),
    }


@app.get("/api/scenarios")
def api_scenarios():
    return {"scenarios": _list_scenarios()}


@app.get("/api/scenarios/{name}")
def api_scenario_detail(name: str):
    path = _scenario_path(name)
    raw = _read_json(path)
    item = _scenario_item(path)
    return {"name": name, "data": raw, "raw": json.dumps(raw, ensure_ascii=False, indent=2), "valid": item["valid"], "error": item["error"]}


@app.put("/api/scenarios/{name}")
def api_scenario_update(name: str, payload: ScenarioUpdateRequest):
    path = _scenario_path(name)
    data = payload.data if isinstance(payload.data, dict) else {}
    if not data:
        raise HTTPException(status_code=400, detail="场景数据不能为空。")
    data = dict(data)
    if data.get("name") and data.get("name") != name:
        raise HTTPException(status_code=400, detail="场景 name 不允许修改。")
    data["name"] = name
    try:
        validate_scenario(data)
    except ConfigError as exc:
        raise HTTPException(status_code=400, detail=f"场景校验失败: {exc}")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"场景校验失败: {exc}")
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"保存场景失败: {exc}")
    item = _scenario_item(path)
    return {"ok": True, "scenario": item}


@app.get("/api/carla/status")
def api_carla_status(probe: bool = Query(default=False)):
    return _get_carla_status(force_probe=probe)


@app.post("/api/carla/start")
def api_carla_start():
    global _carla_start_proc
    if _tcp_open("127.0.0.1", 2000, 0.4):
        return {"status": "already_running", "message": "CARLA 服务端已在运行。"}
    if not START_CARLA_SCRIPT.is_file():
        raise HTTPException(status_code=500, detail=f"未找到启动脚本: {START_CARLA_SCRIPT}")
    if _carla_start_proc is not None and _carla_start_proc.poll() is None:
        return {"status": "starting", "message": "CARLA 服务端正在启动中。"}
    try:
        _carla_start_proc = subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(START_CARLA_SCRIPT),
            ],
            cwd=str(HOST_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_creationflags(),
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"启动 CARLA 失败: {exc}")
    return {"status": "starting", "message": "已发起启动，服务端可能需要 30~120 秒就绪。"}


@app.post("/api/carla/stop")
def api_carla_stop():
    if not _tcp_open("127.0.0.1", 2000, 0.4):
        return {"status": "not_running", "message": "CARLA 服务端当前未运行。"}
    command = (
        "Get-Process | Where-Object { $_.Path -like '*Carla-1.0-Win64-Shipping*' } "
        "| Stop-Process -Force -ErrorAction SilentlyContinue"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            cwd=str(HOST_ROOT),
            capture_output=True,
            timeout=15,
            creationflags=_creationflags(),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"停止 CARLA 失败: {exc}")
    deadline = time.time() + 6
    while time.time() < deadline and _tcp_open("127.0.0.1", 2000, 0.3):
        time.sleep(0.4)
    return {"status": "stopped", "running": _tcp_open("127.0.0.1", 2000, 0.3)}


@app.get("/api/jobs")
def api_jobs():
    with _jobs_lock:
        values = list(_jobs.values())
    values.sort(key=lambda item: item["created_at"], reverse=True)
    return {"jobs": [_job_public(job) for job in values[:60]]}


@app.get("/api/jobs/{job_id}")
def api_job_detail(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在。")
    return {"job": _job_public(job, include_logs=True)}


@app.post("/api/jobs/{job_id}/cancel")
def api_job_cancel(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if job["status"] in {"succeeded", "failed", "canceled"}:
        return {"ok": False, "message": "任务已结束。", "job": _job_public(job)}
    job["cancel_requested"] = True
    if job["status"] == "queued":
        job["status"] = "canceled"
        job["finished_at"] = _now_iso()
        job["error"] = "任务已取消"
    return {"ok": True, "job": _job_public(job)}


@app.post("/api/runs")
def api_run_create(request: RunRequest):
    job = _create_job(
        scenario=request.scenario.strip(),
        backend=request.backend,
        host=request.host,
        port=request.port,
        run_id=request.run_id or "",
    )
    return {"job": _job_public(job)}


@app.post("/api/runs/batch")
def api_run_batch(request: BatchRunRequest):
    scenarios = [item.strip() for item in request.scenarios if item and item.strip()]
    if not scenarios:
        raise HTTPException(status_code=400, detail="请至少选择一个场景。")
    prefix = (request.prefix or "").strip()
    if prefix and not BATCH_PREFIX_RE.match(prefix):
        raise HTTPException(status_code=400, detail="批量运行前缀只能包含字母、数字、下划线和短横线。")
    backend, host, port = _validate_run_request(request.backend, request.host, request.port)
    jobs = []
    for scenario in scenarios:
        _scenario_path(scenario)
    for scenario in scenarios:
        base = f"{prefix}_{scenario}" if prefix else f"{scenario}_{datetime.now():%Y%m%d_%H%M%S}"
        run_id = _unique_run_id(base)
        job = _create_job(scenario, backend, host, port, run_id=run_id)
        jobs.append(_job_public(job))
    return {"jobs": jobs}


@app.get("/api/runs")
def api_runs():
    return {"runs": [_run_public(item) for item in _scan_runs()]}


@app.get("/api/runs/{run_id}")
def api_run_detail(run_id: str):
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=400, detail="非法 run_id。")
    directory = RUNS_DIR / run_id
    if not directory.is_dir():
        raise HTTPException(status_code=404, detail="运行记录不存在。")
    summary_path = directory / "summary.json"
    if not summary_path.is_file():
        raise HTTPException(status_code=404, detail="该运行没有 summary.json。")
    try:
        summary = _read_json(summary_path)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"读取 summary.json 失败: {exc}")
    samples = []
    samples_path = directory / "samples.jsonl"
    if samples_path.is_file():
        try:
            with open(samples_path, "r", encoding="utf-8") as file:
                for line in file:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    samples.append(
                        {
                            "t": row.get("t"),
                            "speed": row.get("speed"),
                            "cross_track_error": row.get("cross_track_error"),
                            "attack_active": row.get("attack_active", []),
                        }
                    )
        except Exception:  # noqa: BLE001
            samples = []
    return {"run_id": run_id, "summary": summary, "samples": samples}


@app.get("/")
def index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=500, detail="管理页面文件缺失。")
    return FileResponse(str(index_path))


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
if DATA_REPORT_DIR.is_dir():
    app.mount("/data-report", StaticFiles(directory=str(DATA_REPORT_DIR), html=True), name="data-report")
if SCREENSHOTS_DIR.is_dir():
    app.mount("/screenshots", StaticFiles(directory=str(SCREENSHOTS_DIR), html=True), name="screenshots")
