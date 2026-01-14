"""
V-Pilot 后端服务入口
Sprint 0: 基础 HTTP 服务，实现简单的代码建议功能
Sprint 1: 集成多智能体系统
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import uvicorn
import sys
import os

# 添加当前目录到路径，以便导入 core 和 agents 模块
sys.path.insert(0, os.path.dirname(__file__))

app = FastAPI(title="V-Pilot API", version="0.1.0")

# 配置 CORS，允许 VS Code 插件跨域访问
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CodeRequest(BaseModel):
    """代码请求数据模型"""
    code: str
    language: Optional[str] = "c"
    context: Optional[str] = ""


class CodeResponse(BaseModel):
    """代码响应数据模型"""
    suggestion: str
    status: str = "success"


@app.get("/")
async def root():
    """健康检查端点"""
    return {"message": "V-Pilot API is running", "version": "0.1.0"}


@app.post("/api/suggest", response_model=CodeResponse)
async def suggest_code(request: CodeRequest):
    """
    代码建议端点
    
    Sprint 0: 返回固定内容
    Sprint 1: 集成多智能体系统（可选）
    """
    try:
        if not request.code.strip():
            return CodeResponse(
                suggestion="// 请输入代码以获取建议",
                status="empty"
            )
        
        # Sprint 0: 简单的 echo 逻辑
        suggestion = f"// V-Pilot 建议:\n{request.code}\n// (Sprint 1 多智能体系统已就绪，可通过 /api/generate 端点使用)"
        
        return CodeResponse(
            suggestion=suggestion,
            status="success"
        )
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/generate")
async def generate_code(request: CodeRequest):
    """
    代码生成端点（Sprint 1：使用多智能体系统）
    
    这个端点会运行完整的多智能体协作流程
    """
    try:
        # 动态导入（避免在没有安装依赖时报错）
        from core.orchestrator import Orchestrator
        from core.state import WorkflowStatus
        
        requirement = request.code or request.context
        if not requirement:
            return {
                "code": "",
                "status": "error",
                "message": "请提供需求描述"
            }
        
        # 运行多智能体系统
        orchestrator = Orchestrator()
        state = orchestrator.run(
            requirement=requirement,
            language=request.language or "c",
            context=request.context or ""
        )
        
        # 返回结果
        return {
            "code": state.source_code,
            "status": state.status.value,
            "iterations": state.iteration_count,
            "reviews": [
                {
                    "agent": r.agent,
                    "severity": r.severity.value,
                    "message": r.message,
                    "line_number": r.line_number
                }
                for r in state.reviews
            ]
        }
    
    except ImportError as e:
        raise HTTPException(
            status_code=500,
            detail=f"多智能体系统未就绪: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """服务健康检查"""
    return {"status": "healthy", "service": "v-pilot-backend"}


if __name__ == "__main__":
    print("🚀 启动 V-Pilot 后端服务...")
    print("📍 访问地址: http://localhost:8000")
    print("📄 API 文档: http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
