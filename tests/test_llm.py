"""真实 LLM 集成的可选测试。"""
import os
import sys

import pytest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
except ImportError:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from core.orchestrator import Orchestrator
from core.state import WorkflowStatus


def require_llm_config() -> None:
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        pytest.skip("未配置 LLM_API_KEY 或 OPENAI_API_KEY，跳过真实 LLM 测试。")


def test_llm_client() -> None:
    require_llm_config()
    from llm.client import create_llm_client

    client = create_llm_client(use_mock=False)
    response = client.chat([{"role": "user", "content": "Reply with: test ok"}])
    assert response
    print(f"LLM 响应: {response[:80]}")


def test_llm_workflow() -> None:
    require_llm_config()
    orchestrator = Orchestrator(use_llm=True)
    state = orchestrator.run(
        requirement="Write a safe checked integer addition function in MISRA C style.",
        language="c",
    )
    assert state.source_code
    assert state.status in {WorkflowStatus.FINISHED, WorkflowStatus.FAILED}
    print(f"工作流状态: {state.status.value}")


def main():
    try:
        require_llm_config()
    except pytest.skip.Exception as exc:
        print(exc.msg)
        return

    print("已检测到 LLM 配置。")
    print(f"Base URL: {os.getenv('LLM_BASE_URL', 'https://api.openai.com/v1')}")
    print(f"模型: {os.getenv('LLM_MODEL', 'gpt-4')}")
    test_llm_client()
    test_llm_workflow()
    print("真实 LLM 测试完成。")


if __name__ == "__main__":
    main()
