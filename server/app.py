"""V-Pilot 后端 FastAPI 入口。"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core.settings import AGENT_KEYS, get_masked_settings, load_settings, save_settings
from llm.client import LLMConfig

sys.path.insert(0, os.path.dirname(__file__))

app = FastAPI(title="V-Pilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AgentConfigRequest(BaseModel):
    api_key: Optional[str] = ""
    base_url: Optional[str] = "https://api.siliconflow.cn/v1"
    model: Optional[str] = "Qwen/Qwen3-Coder-30B-A3B-Instruct"


class CodeRequest(BaseModel):
    code: str
    language: Optional[str] = "c"
    context: Optional[str] = ""
    default_api_key: Optional[str] = ""
    default_base_url: Optional[str] = ""
    default_model: Optional[str] = ""
    agents: Optional[dict[str, AgentConfigRequest]] = None


class CodeResponse(BaseModel):
    suggestion: str
    status: str = "success"


class SettingsRequest(BaseModel):
    default: Optional[AgentConfigRequest] = None
    agents: Optional[dict[str, AgentConfigRequest]] = None


class CarlaRunRequest(BaseModel):
    scenario: str
    controller_file: Optional[str] = ""
    backend: Optional[str] = "mock"
    host: Optional[str] = ""
    port: Optional[int] = 2000
    timeout_s: Optional[float] = None


def _serialize_review(review) -> dict:
    return {
        "review_id": getattr(review, "review_id", None),
        "agent": review.agent,
        "severity": review.severity.value,
        "message": review.message,
        "line_number": review.line_number,
        "source_type": getattr(review, "source_type", "general"),
        "first_seen_iteration": getattr(review, "first_seen_iteration", 0),
        "archived_at_iteration": getattr(review, "archived_at_iteration", None),
        "archive_reason": getattr(review, "archive_reason", None),
        "active": getattr(review, "active", True),
        "timestamp": getattr(review, "timestamp", None),
    }


def _serialize_protocol_finding(finding) -> dict:
    return {
        "protocol": finding.protocol,
        "check_id": finding.check_id,
        "category": finding.category,
        "severity": finding.severity.value,
        "message": finding.message,
        "recommendation": finding.recommendation,
        "source": finding.source,
        "line_number": finding.line_number,
        "timestamp": finding.timestamp,
    }


def _get_repo_root() -> str:
    return os.path.dirname(os.path.dirname(__file__))


def _list_artifact_files(directory: str) -> list[dict]:
    if not os.path.isdir(directory):
        return []

    items = []
    for name in sorted(os.listdir(directory), reverse=True):
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        stat = os.stat(path)
        items.append(
            {
                "name": name,
                "path": path,
                "size": stat.st_size,
                "updated_at": stat.st_mtime,
            }
        )
    return items


def _read_text_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def _get_safe_artifact_path(kind: str, filename: str) -> str:
    if kind not in {"log", "output"}:
        raise HTTPException(status_code=400, detail="不支持的文件类型。")

    repo_root = _get_repo_root()
    base_dir = os.path.join(repo_root, kind)
    path = os.path.abspath(os.path.join(base_dir, filename))
    if not path.startswith(os.path.abspath(base_dir) + os.sep):
        raise HTTPException(status_code=400, detail="非法文件路径。")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="文件不存在。")
    return path


def _merge_runtime_settings(request: CodeRequest) -> dict:
    settings = load_settings()

    if request.default_api_key.strip():
        settings["default"]["api_key"] = request.default_api_key.strip()
    if request.default_base_url.strip():
        settings["default"]["base_url"] = request.default_base_url.strip()
    if request.default_model.strip():
        settings["default"]["model"] = request.default_model.strip()

    for agent_key, agent_request in (request.agents or {}).items():
        if agent_key not in AGENT_KEYS:
            continue
        if agent_request.api_key and agent_request.api_key.strip():
            settings["agents"][agent_key]["api_key"] = agent_request.api_key.strip()
        if agent_request.base_url and agent_request.base_url.strip():
            settings["agents"][agent_key]["base_url"] = agent_request.base_url.strip()
        if agent_request.model and agent_request.model.strip():
            settings["agents"][agent_key]["model"] = agent_request.model.strip()

    return settings


def _build_agent_llm_configs(settings: dict) -> tuple[bool, dict[str, LLMConfig]]:
    default_settings = settings["default"]
    use_llm = bool(default_settings.get("api_key"))
    agent_configs: dict[str, LLMConfig] = {}

    for agent_key in AGENT_KEYS:
        merged = dict(default_settings)
        merged.update(settings["agents"].get(agent_key, {}))
        if merged.get("api_key"):
            agent_configs[agent_key] = LLMConfig(
                api_key=merged["api_key"],
                base_url=merged.get("base_url", default_settings["base_url"]),
                model=merged.get("model", default_settings["model"]),
            )

    return use_llm, agent_configs


@app.get("/")
async def root():
    return {"message": "V-Pilot API 正在运行", "version": "0.1.0"}


@app.get("/ui", response_class=HTMLResponse)
async def ui_page():
    ui_path = os.path.join(os.path.dirname(__file__), "ui", "index.html")
    return FileResponse(ui_path)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "v-pilot-backend"}


@app.post("/api/suggest", response_model=CodeResponse)
async def suggest_code(request: CodeRequest):
    try:
        if not request.code.strip():
            return CodeResponse(
                suggestion="// 请输入代码内容以获取建议。",
                status="empty",
            )

        suggestion = (
            "// V-Pilot 建议：\n"
            f"{request.code}\n"
            "// 如需完整多智能体流程，请使用 /api/generate。"
        )
        return CodeResponse(suggestion=suggestion, status="success")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/generate")
async def generate_code(request: CodeRequest):
    try:
        from core.orchestrator import Orchestrator

        requirement = request.code or request.context
        if not requirement:
            return {
                "code": "",
                "status": "error",
                "message": "请提供需求描述。",
            }

        runtime_settings = _merge_runtime_settings(request)
        use_llm, agent_llm_configs = _build_agent_llm_configs(runtime_settings)

        orchestrator = Orchestrator(
            use_llm=use_llm,
            agent_llm_configs=agent_llm_configs,
        )
        state = orchestrator.run(
            requirement=requirement,
            language=request.language or "c",
            context=request.context or "",
        )

        session_id = None
        if state.log_file:
            filename = os.path.basename(state.log_file)
            if filename.startswith("workflow_") and filename.endswith(".md"):
                session_id = filename[len("workflow_"):-len(".md")]

        return {
            "code": state.source_code,
            "status": state.status.value,
            "iterations": state.iteration_count,
            "session_id": session_id,
            "log_file": state.log_file,
            "output_file": state.output_file,
            "reviews": [_serialize_review(review) for review in state.reviews],
            "protocol_reviews": [_serialize_review(review) for review in state.protocol_reviews],
            "static_reviews": [_serialize_review(review) for review in state.static_reviews],
            "llm_reviews": [_serialize_review(review) for review in state.llm_reviews],
            "review_history": [
                _serialize_review(review) for review in state.review_history
            ],
            "protocol_findings": [
                _serialize_protocol_finding(finding)
                for finding in state.protocol_findings
            ],
        }
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"多智能体系统不可用：{exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/settings")
async def get_settings():
    return get_masked_settings()


@app.post("/api/settings")
async def save_ui_settings(request: SettingsRequest):
    payload = {
        "default": (request.default.model_dump() if request.default else {}),
        "agents": {
            key: value.model_dump()
            for key, value in (request.agents or {}).items()
            if key in AGENT_KEYS
        },
    }
    save_settings(payload)
    return get_masked_settings()


@app.get("/api/artifacts")
async def list_artifacts():
    repo_root = _get_repo_root()
    return {
        "logs": _list_artifact_files(os.path.join(repo_root, "log")),
        "outputs": _list_artifact_files(os.path.join(repo_root, "output")),
    }


@app.get("/api/artifacts/{kind}/{filename}")
async def read_artifact(kind: str, filename: str):
    path = _get_safe_artifact_path(kind, filename)
    return {"name": filename, "path": path, "content": _read_text_file(path)}


_CARLA_SCENARIO_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def _carla_scenarios_dir() -> str:
    return os.path.join(_get_repo_root(), "carla_sim", "scenarios")


@app.get("/api/carla/scenarios")
async def list_carla_scenarios():
    scenarios_dir = _carla_scenarios_dir()
    scenarios = []
    if os.path.isdir(scenarios_dir):
        for filename in sorted(os.listdir(scenarios_dir)):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(scenarios_dir, filename)
            try:
                with open(path, "r", encoding="utf-8") as file:
                    data = json.load(file)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            simulation = data.get("simulation") or {}
            attacks = data.get("attacks") or []
            duration = simulation.get("duration", 20.0) if isinstance(simulation, dict) else 20.0
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                duration = 20.0
            scenarios.append(
                {
                    "name": data.get("name") or os.path.splitext(filename)[0],
                    "description": data.get("description", ""),
                    "attack_types": [
                        attack.get("type")
                        for attack in attacks
                        if isinstance(attack, dict) and attack.get("type")
                    ],
                    "duration": duration,
                }
            )
    return {"scenarios": scenarios}


@app.post("/api/carla/run")
def run_carla_scenario(request: CarlaRunRequest):
    scenario_name = (request.scenario or "").strip()
    if not _CARLA_SCENARIO_NAME.match(scenario_name):
        raise HTTPException(status_code=400, detail="非法场景名。")
    scenario_path = os.path.join(_carla_scenarios_dir(), f"{scenario_name}.json")
    if not os.path.isfile(scenario_path):
        raise HTTPException(status_code=400, detail="场景不存在。")
    backend = (request.backend or "mock").strip().lower()
    if backend not in {"mock", "carla"}:
        raise HTTPException(status_code=400, detail="非法后端。")
    host = (request.host or "").strip()
    if backend == "carla" and not host:
        raise HTTPException(status_code=400, detail="backend=carla 时必须提供 host。")
    controller_file = (request.controller_file or "").strip()
    controller_path = ""
    if controller_file:
        controller_path = _get_safe_artifact_path("output", controller_file)
    port = int(request.port if request.port is not None else 2000)
    run_id = f"{scenario_name}_{datetime.now():%Y%m%d_%H%M%S_%f}"
    timeout_s = request.timeout_s
    if timeout_s is None:
        timeout_s = 120.0 if backend == "carla" else 60.0
    repo_root = _get_repo_root()
    output_dir = os.path.join(repo_root, "carla_sim", "runs")
    cmd = [
        sys.executable,
        "-m",
        "carla_sim.runner",
        "--scenario",
        os.path.abspath(scenario_path),
        "--backend",
        backend,
        "--run-id",
        run_id,
        "--output-dir",
        output_dir,
    ]
    if controller_path:
        cmd.extend(["--controller", controller_path])
    if host:
        cmd.extend(["--host", host])
    cmd.extend(["--port", str(port)])
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            cmd,
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=float(timeout_s),
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504, detail=f"CARLA 仿真运行超时（{timeout_s} s）。"
        ) from exc
    if completed.returncode != 0:
        stderr_tail = (completed.stderr or "")[-2000:]
        if completed.returncode == 2:
            raise HTTPException(
                status_code=400, detail=f"场景或控制器配置错误。\n{stderr_tail}"
            )
        if completed.returncode == 3:
            raise HTTPException(
                status_code=503, detail=f"CARLA 后端不可用。\n{stderr_tail}"
            )
        raise HTTPException(
            status_code=500,
            detail=f"CARLA 仿真运行失败（退出码 {completed.returncode}）。\n{stderr_tail}",
        )
    summary_path = os.path.join(output_dir, run_id, "summary.json")
    try:
        with open(summary_path, "r", encoding="utf-8") as file:
            summary = json.load(file)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="无法读取仿真结果 summary.json。") from exc
    return {"status": "ok", "run_id": run_id, "summary": summary}


if __name__ == "__main__":
    print("正在启动 V-Pilot 后端：http://localhost:8000")
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
