"""Tests for the CAN/LIN protocol expert agent."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.protocol_expert import CanLinProtocolExpertAgent, CONTEXT_MARKER
from core.state import ReviewSeverity, State


def test_can_guidance_is_added():
    state = State(user_requirement="Write a CAN send function with DLC checks.")
    state = CanLinProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### CAN" in state.context
    assert "校验 DLC 和数据长度" in state.context
    assert "CAN-DLC-BOUNDS" in state.context
    assert any(suggestion.startswith("CAN:") for suggestion in state.architect_suggestions)
    assert any(finding.check_id == "CAN-DLC-BOUNDS" for finding in state.protocol_findings)


def test_lin_guidance_is_added():
    state = State(user_requirement="Implement a LIN schedule table and PID checksum helper.")
    state = CanLinProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### LIN" in state.context
    assert "protected identifier 的奇偶校验位" in state.context
    assert "LIN-PID-PARITY" in state.context
    assert any(suggestion.startswith("LIN:") for suggestion in state.architect_suggestions)
    assert any(finding.check_id == "LIN-PID-PARITY" for finding in state.protocol_findings)


def test_guidance_is_idempotent():
    agent = CanLinProtocolExpertAgent()
    state = State(user_requirement="Write CAN and LIN frame validation helpers.")

    first = agent.process(state)
    first_context = first.context
    first_suggestion_count = len(first.architect_suggestions)
    first_finding_count = len(first.protocol_findings)

    second = agent.process(first)

    assert second.context == first_context
    assert len(second.architect_suggestions) == first_suggestion_count
    assert len(second.protocol_findings) == first_finding_count


def test_protocol_finding_summary():
    state = State(user_requirement="Implement LIN PID validation.")
    state = CanLinProtocolExpertAgent().process(state)
    summary = state.get_protocol_findings_summary()

    assert "协议专家检查项" in summary
    assert "LIN-PID-PARITY" in summary
    assert any(finding.severity == ReviewSeverity.ERROR for finding in state.protocol_findings)


def main():
    test_can_guidance_is_added()
    test_lin_guidance_is_added()
    test_guidance_is_idempotent()
    test_protocol_finding_summary()
    print("协议专家测试通过。")


if __name__ == "__main__":
    main()
