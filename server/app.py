"""V-Pilot 后端 FastAPI 入口。"""
import os
import sys
import unicodedata
from contextlib import contextmanager
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core.settings import get_masked_settings, load_settings, save_settings

sys.path.insert(0, os.path.dirname(__file__))

app = FastAPI(title="V-Pilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CodeRequest(BaseModel):
    code: str
    language: Optional[str] = "c"
    context: Optional[str] = ""
    llm_api_key: Optional[str] = ""
    llm_base_url: Optional[str] = ""
    llm_model: Optional[str] = ""


class CodeResponse(BaseModel):
    suggestion: str
    status: str = "success"


class SettingsRequest(BaseModel):
    llm_api_key: Optional[str] = ""
    llm_base_url: Optional[str] = "https://api.openai.com/v1"
    llm_model: Optional[str] = "gpt-4"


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
    """尽量以稳妥方式读取文本文件，减少 BOM/本地编码导致的误判。"""

    with open(path, "rb") as file:
        raw = file.read()

    last_error: Optional[UnicodeDecodeError] = None
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = raw.decode(encoding)
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            return unicodedata.normalize("NFC", text.lstrip("\ufeff"))
        except UnicodeDecodeError as exc:
            last_error = exc

    detail = "文件无法按支持的文本编码读取。"
    if last_error is not None:
        detail = f"{detail} 最后一次解码错误: {last_error}"
    raise HTTPException(status_code=500, detail=detail)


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


@contextmanager
def _request_llm_env(request: CodeRequest):
    previous = {
        "LLM_API_KEY": os.environ.get("LLM_API_KEY"),
        "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),
        "LLM_BASE_URL": os.environ.get("LLM_BASE_URL"),
        "LLM_MODEL": os.environ.get("LLM_MODEL"),
    }

    settings = load_settings()
    api_key = (request.llm_api_key or "").strip() or settings.get("llm_api_key", "")
    base_url = (request.llm_base_url or "").strip() or settings.get("llm_base_url", "")
    model = (request.llm_model or "").strip() or settings.get("llm_model", "")

    if api_key:
        os.environ["LLM_API_KEY"] = api_key
        os.environ["OPENAI_API_KEY"] = api_key
    if base_url:
        os.environ["LLM_BASE_URL"] = base_url
    if model:
        os.environ["LLM_MODEL"] = model

    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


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

        with _request_llm_env(request):
            orchestrator = Orchestrator()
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
    save_settings(request.model_dump())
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
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
