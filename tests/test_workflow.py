"""使用离线 Mock LLM 的工作流冒烟测试。"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from core.orchestrator import Orchestrator
from core.state import State, WorkflowStatus


def test_can_message_workflow():
    orchestrator = Orchestrator(use_llm=False)
    state = orchestrator.run(
        requirement="Write a MISRA C compliant CAN message send helper.",
        language="c",
    )

    assert state.status == WorkflowStatus.FINISHED
    assert state.source_code
    assert "malloc" not in state.source_code
    assert state.iteration_count > 0
    return state


def test_python_workflow():
    orchestrator = Orchestrator(use_llm=False)
    state = orchestrator.run(
        requirement="Write a Pydantic model for user data.",
        language="python",
    )

    assert state.status == WorkflowStatus.FINISHED
    assert "BaseModel" in state.source_code
    return state


def test_max_iterations():
    state = State(user_requirement="iteration limit test", max_iterations=2)
    assert not state.is_max_iterations_reached()
    state.increment_iteration()
    assert not state.is_max_iterations_reached()
    state.increment_iteration()
    assert state.is_max_iterations_reached()


def main():
    test_can_message_workflow()
    test_python_workflow()
    test_max_iterations()
    print("工作流测试通过。")


if __name__ == "__main__":
    main()
