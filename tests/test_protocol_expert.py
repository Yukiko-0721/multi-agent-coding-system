"""Tests for the vehicle protocol expert agent."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.protocol_expert import CONTEXT_MARKER, VehicleProtocolExpertAgent
from core.state import ProtocolFinding, ReviewSeverity, State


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


def test_service_id_does_not_match_someip():
    """回归：单独 'service id / service identifier' 不应误命中 SOME/IP。"""

    cases = [
        "Design a service id table for an ECU.",
        "Use service identifier to look up diagnostic routines.",
    ]
    agent = VehicleProtocolExpertAgent()
    for requirement in cases:
        detected = agent.detect_protocols(requirement, "")
        assert [p.name for p in detected] == [], (
            f"误命中 SOME/IP: requirement={requirement!r}"
        )


def test_someip_requires_strong_keyword():
    """'eventgroup' / 'service discovery' 单独不应触发 SOME/IP。"""

    cases = [
        "Implement an eventgroup broadcast for telemetry.",
        "Add service discovery support for fleet management.",
    ]
    agent = VehicleProtocolExpertAgent()
    for requirement in cases:
        detected = agent.detect_protocols(requirement, "")
        names = [p.name for p in detected]
        assert "SOME/IP" not in names, (
            f"弱判别词不应单独触发 SOME/IP: requirement={requirement!r}, got={names}"
        )


def test_someip_negative_keywords_suppress_detection():
    """uds 关键词抑制 SOME/IP。"""

    agent = VehicleProtocolExpertAgent()
    detected = agent.detect_protocols(
        "Implement UDS diagnostic session and security access over SOME/IP transport.",
        "",
    )
    names = [p.name for p in detected]
    # uds 负向词命中时抑制 some/ip，只剩 uds。
    assert "SOME/IP" not in names, names
    assert "UDS" in names, names


def test_keyword_variants_match_with_separator_normalization():
    """关键词变体（空格 / 下划线 / 连字符）应能互相匹配。"""

    agent = VehicleProtocolExpertAgent()
    cases = [
        ("can-fd message parser", ["CAN"]),       # 连字符变体
        ("controller area network stack", ["CAN"]),  # 空格变体
        ("lin_checksum helper", ["LIN"]),
    ]
    for requirement, expected_any in cases:
        detected = [p.name for p in agent.detect_protocols(requirement, "")]
        for expected in expected_any:
            assert expected in detected, (
                f"expected {expected} in {detected} for requirement={requirement!r}"
            )


def test_weak_keyword_alone_does_not_trigger_protocol():
    """弱判别词单独不应触发协议识别。"""

    agent = VehicleProtocolExpertAgent()
    cases = [
        "Implement an eventgroup broadcast for telemetry.",
        "Add service discovery support for fleet management.",
        "Add sub_function handler for legacy code.",
        "Configure VLAN tags for the lab network.",
    ]
    for requirement in cases:
        detected = [p.name for p in agent.detect_protocols(requirement, "")]
        assert detected == [], (
            f"弱判别词单独不应触发: requirement={requirement!r}, got={detected}"
        )


def test_llm_structured_findings_become_protocol_findings():
    """P0 回归：LLM 返回的 structured_findings 应进入 state.protocol_findings。"""

    class _FakeLLM:
        def chat(self, messages, **kwargs):
            import json
            return json.dumps({
                "CAN": {
                    "generation_constraints": ["check payload before send"],
                    "review_checklist": ["validate length"],
                    "structured_findings": [
                        {
                            "check_id": "CUSTOM-CAN-1",
                            "severity": "critical",
                            "category": "custom",
                            "message": "Coder must add CAN FD payload validation",
                            "recommendation": "Use canfd_max constant",
                        },
                        {
                            "check_id": "CUSTOM-CAN-2",
                            "severity": "warning",
                            "category": "custom",
                            "message": "Consider bus-off handling",
                            "recommendation": "Add error code",
                        },
                    ],
                },
            }, ensure_ascii=False)

    class _FakeAgent(VehicleProtocolExpertAgent):
        @property
        def llm_client(self):
            return _FakeLLM()

    agent = _FakeAgent(use_llm=True)
    state = State(user_requirement="CAN FD send helper")
    state = agent.process(state)

    check_ids = [f.check_id for f in state.protocol_findings]
    assert "CUSTOM-CAN-1" in check_ids
    assert "CUSTOM-CAN-2" in check_ids

    crit = next(f for f in state.protocol_findings if f.check_id == "CUSTOM-CAN-1")
    assert crit.severity == ReviewSeverity.CRITICAL
    assert crit.source == "LLM Protocol Expert"
    assert "CUSTOM-CAN-1" in state.context


def test_llm_structured_findings_dedup_by_check_id():
    """同一 LLM 响应里 check_id 重复应去重。"""

    class _FakeLLM:
        def chat(self, messages, **kwargs):
            import json
            return json.dumps({
                "CAN": {
                    "generation_constraints": ["x"],
                    "review_checklist": ["y"],
                    "structured_findings": [
                        {"check_id": "DUP-1", "severity": "error", "category": "c",
                         "message": "first", "recommendation": "r"},
                        {"check_id": "DUP-1", "severity": "error", "category": "c",
                         "message": "second", "recommendation": "r"},
                    ],
                }
            })

    class _FakeAgent(VehicleProtocolExpertAgent):
        @property
        def llm_client(self):
            return _FakeLLM()

    agent = _FakeAgent(use_llm=True)
    state = State(user_requirement="CAN message")
    state = agent.process(state)

    dup_count = sum(1 for f in state.protocol_findings if f.check_id == "DUP-1")
    assert dup_count == 1


def test_llm_invalid_json_falls_back_to_local():
    """LLM 返回非法 JSON 时回退到本地模板。"""

    class _FakeLLM:
        def chat(self, messages, **kwargs):
            return "this is not json at all"

    class _FakeAgent(VehicleProtocolExpertAgent):
        @property
        def llm_client(self):
            return _FakeLLM()

    agent = _FakeAgent(use_llm=True)
    state = State(user_requirement="CAN message")
    state = agent.process(state)

    # 回退到本地模板，应有 CAN-ID-RANGE 等本地 finding
    local_ids = {"CAN-ID-RANGE", "CAN-DLC-BOUNDS", "CAN-ERROR-STATE", "CAN-SIGNAL-ENDIAN"}
    found = {f.check_id for f in state.protocol_findings}
    assert local_ids & found, f"本地模板应生效, got {found}"


def test_safety_strips_comments_before_protocol_check():
    """P1 回归：注释里出现的 token 不应让协议判定误判已实现。"""

    from agents.safety import SafetyAgent

    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="""
/* TODO: add lin_make_pid and parity check */
uint8_t pid_for_id(uint8_t id) { return id; }
""",
        status="reviewing",
    )
    state.add_protocol_finding(ProtocolFinding(
        protocol="LIN",
        check_id="LIN-PID-PARITY",
        category="pid",
        severity=ReviewSeverity.ERROR,
        message="LIN PID parity must be implemented.",
        recommendation="Use lin_make_pid.",
    ))

    agent = SafetyAgent(use_llm=False)
    agent._review_protocol_findings(state)

    # 注释里有 lin_make_pid / parity，但实际代码没有实现，应触发阻塞
    assert any("LIN-PID-PARITY" in r.message for r in state.reviews), \
        f"注释里的 token 不应通过协议判定, reviews={state.reviews}"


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
    test_service_id_does_not_match_someip()
    test_someip_requires_strong_keyword()
    test_someip_negative_keywords_suppress_detection()
    test_keyword_variants_match_with_separator_normalization()
    test_weak_keyword_alone_does_not_trigger_protocol()
    test_llm_structured_findings_become_protocol_findings()
    test_llm_structured_findings_dedup_by_check_id()
    test_llm_invalid_json_falls_back_to_local()
    test_safety_strips_comments_before_protocol_check()
    print("Protocol expert tests passed.")


if __name__ == "__main__":
    main()
