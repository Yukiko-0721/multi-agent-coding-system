"""Tests for the vehicle protocol expert agent."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.protocol_expert import CONTEXT_MARKER, VehicleProtocolExpertAgent
from core.state import ReviewSeverity, State


def test_can_guidance_is_added():
    state = State(user_requirement="Write a CAN send function with DLC checks.")
    state = VehicleProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### CAN" in state.context
    assert "CAN-DLC-BOUNDS" in state.context
    assert any(suggestion.startswith("CAN:") for suggestion in state.architect_suggestions)
    assert any(finding.check_id == "CAN-DLC-BOUNDS" for finding in state.protocol_findings)


def test_lin_guidance_is_added():
    state = State(user_requirement="Implement a LIN schedule table and PID checksum helper.")
    state = VehicleProtocolExpertAgent().process(state)

    assert CONTEXT_MARKER in state.context
    assert "### LIN" in state.context
    assert "LIN-PID-PARITY" in state.context
    assert any(suggestion.startswith("LIN:") for suggestion in state.architect_suggestions)
    assert any(finding.check_id == "LIN-PID-PARITY" for finding in state.protocol_findings)


def test_ethernet_guidance_is_added():
    state = State(user_requirement="Design an automotive ethernet frame parser with VLAN validation.")
    state = VehicleProtocolExpertAgent().process(state)

    assert "### Automotive Ethernet" in state.context
    assert any(finding.check_id == "ETH-FRAME-BOUNDS" for finding in state.protocol_findings)


def test_someip_guidance_is_added():
    state = State(user_requirement="Implement SOME/IP request parser with eventgroup and service discovery support.")
    state = VehicleProtocolExpertAgent().process(state)

    assert "### SOME/IP" in state.context
    assert any(finding.check_id == "SOMEIP-LENGTH-BOUNDS" for finding in state.protocol_findings)


def test_uds_guidance_is_added():
    state = State(user_requirement="Implement UDS security access and diagnostic session handler.")
    state = VehicleProtocolExpertAgent().process(state)

    assert "### UDS" in state.context
    assert any(finding.check_id == "UDS-SERVICE-VALIDATION" for finding in state.protocol_findings)


def test_guidance_is_idempotent():
    agent = VehicleProtocolExpertAgent()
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
    state = State(user_requirement="Implement UDS service validation.")
    state = VehicleProtocolExpertAgent().process(state)
    summary = state.get_protocol_findings_summary()

    assert "协议检查项：" in summary
    assert "UDS-SERVICE-VALIDATION" in summary
    assert any(finding.severity == ReviewSeverity.ERROR for finding in state.protocol_findings)


def test_protocol_expert_uses_llm_prompt_when_enabled():
    state = State(user_requirement="Write a SOME/IP request parser with eventgroup handling.")
    agent = VehicleProtocolExpertAgent(use_llm=True)

    updated = agent.process(state)

    assert CONTEXT_MARKER in updated.context
    assert "生成约束：" in updated.context
    assert "审查清单：" in updated.context
    assert "结构化检查项：" in updated.context


def test_uds_does_not_accidentally_match_someip():
    state = State(user_requirement="实现 UDS 安全访问和诊断会话处理，包含 SID、sub-function、seed/key 校验和失败锁定机制。")
    updated = VehicleProtocolExpertAgent().process(state)

    assert "### UDS" in updated.context
    assert "### SOME/IP" not in updated.context


def main():
    test_can_guidance_is_added()
    test_lin_guidance_is_added()
    test_ethernet_guidance_is_added()
    test_someip_guidance_is_added()
    test_uds_guidance_is_added()
    test_guidance_is_idempotent()
    test_protocol_finding_summary()
    test_protocol_expert_uses_llm_prompt_when_enabled()
    test_uds_does_not_accidentally_match_someip()
    print("Protocol expert tests passed.")


if __name__ == "__main__":
    main()
