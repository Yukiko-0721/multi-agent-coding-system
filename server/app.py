"""V-Pilot 后端 FastAPI 入口。"""
import os
import sys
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


def _serialize_review(review) -> dict:
    return {
        "review_id": getattr(review, "review_id", None),
        "agent": review.agent,
        "severity": review.severity.value,
        "message": review.message,
        "line_number": review.line_number,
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


if __name__ == "__main__":
    print("正在启动 V-Pilot 后端：http://localhost:8000")
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
