"""V-Pilot 后端 FastAPI 入口。"""
import os
import sys
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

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


class CodeResponse(BaseModel):
    suggestion: str
    status: str = "success"


@app.get("/")
async def root():
    return {"message": "V-Pilot API 正在运行", "version": "0.1.0"}


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "v-pilot-backend"}


@app.post("/api/suggest", response_model=CodeResponse)
async def suggest_code(request: CodeRequest):
    try:
        if not request.code.strip():
            return CodeResponse(suggestion="// 请输入代码以获取建议。", status="empty")

        suggestion = (
            "// V-Pilot 建议:\n"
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
            return {"code": "", "status": "error", "message": "请提供需求描述。"}

        orchestrator = Orchestrator()
        state = orchestrator.run(
            requirement=requirement,
            language=request.language or "c",
            context=request.context or "",
        )

        return {
            "code": state.source_code,
            "status": state.status.value,
            "iterations": state.iteration_count,
            "reviews": [
                {
                    "agent": review.agent,
                    "severity": review.severity.value,
                    "message": review.message,
                    "line_number": review.line_number,
                }
                for review in state.reviews
            ],
        }
    except ImportError as exc:
        raise HTTPException(status_code=500, detail=f"多智能体系统不可用: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


if __name__ == "__main__":
    print("正在启动 V-Pilot 后端：http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
