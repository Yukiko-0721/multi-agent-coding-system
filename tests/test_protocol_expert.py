"""Tests for the CAN/LIN protocol expert agent."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.protocol_expert import CanLinProtocolExpertAgent, CONTEXT_MARKER
from core.state import State


def test_can_guidance_is_added():
    state = State(user_requirement="Write a CAN send function with DLC checks.")
    state = CanLinProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### CAN" in state.context
    assert "校验 DLC 和数据长度" in state.context
    assert any(suggestion.startswith("CAN:") for suggestion in state.architect_suggestions)


def test_lin_guidance_is_added():
    state = State(user_requirement="Implement a LIN schedule table and PID checksum helper.")
    state = CanLinProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### LIN" in state.context
    assert "protected identifier 的奇偶校验位" in state.context
    assert any(suggestion.startswith("LIN:") for suggestion in state.architect_suggestions)


def test_guidance_is_idempotent():
    agent = CanLinProtocolExpertAgent()
    state = State(user_requirement="Write CAN and LIN frame validation helpers.")

    first = agent.process(state)
    first_context = first.context
    first_suggestion_count = len(first.architect_suggestions)

    second = agent.process(first)

    assert second.context == first_context
    assert len(second.architect_suggestions) == first_suggestion_count


def main():
    test_can_guidance_is_added()
    test_lin_guidance_is_added()
    test_guidance_is_idempotent()
    print("协议专家测试通过。")


if __name__ == "__main__":
    main()
