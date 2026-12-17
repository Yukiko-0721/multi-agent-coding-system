"""Sprint 3 compliance rule tests."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.safety import SafetyAgent
from core.state import ProtocolFinding, Review, ReviewSeverity, State, WorkflowStatus
from rules import run_compliance_checks


def test_misra_c_static_rules():
    code = """
int factorial(int value)
{
    char dst[8];
    char src[16];
    void *buffer = malloc(16);
    strcpy(dst, src);
    return value <= 1 ? 1 : value * factorial(value - 1);
}
"""

    issues = run_compliance_checks(code, "c")
    rule_ids = {issue.rule_id for issue in issues}

    assert "MISRA-C:21.3" in rule_ids
    assert "MISRA-C:21.6" in rule_ids
    assert "MISRA-C:17.2" in rule_ids


def test_misra_recursion_check_does_not_false_positive_on_nested_calls():
    code = """
uint8_t foo(uint8_t value)
{
    if (value > 0U) {
        return 1U;
    }
    return 0U;
}

uint8_t bar(uint8_t input)
{
    return foo(input);
}
"""

    issues = run_compliance_checks(code, "c")
    recursion_issues = [issue for issue in issues if issue.rule_id == "MISRA-C:17.2"]

    assert recursion_issues == []


def test_misra_recursion_check_does_not_treat_else_if_as_function():
    code = """
uint8_t process_message(uint8_t len)
{
    if (len > 10U) {
        return 1U;
    } else if (len < 3U) {
        return 0U;
    }
    return 2U;
}
"""

    issues = run_compliance_checks(code, "c")
    recursion_issues = [issue for issue in issues if issue.rule_id == "MISRA-C:17.2"]

    assert recursion_issues == []


def test_autosar_cpp_static_rules():
    code = """
#define LIMIT 4

int main()
{
    int values[4];
    int *owned = new int(1);
    int narrowed = (int)3.14;
    if (owned == NULL) {
        return 1;
    }
    delete owned;
    return narrowed + values[0];
}
"""

    issues = run_compliance_checks(code, "cpp")
    rule_ids = {issue.rule_id for issue in issues}

    assert "AUTOSAR-M18-4-1" in rule_ids
    assert "AUTOSAR-A5-2-2" in rule_ids
    assert "AUTOSAR-A18-1-1" in rule_ids
    assert "AUTOSAR-A4-10-2" in rule_ids
    assert "AUTOSAR-A7-1-1" in rule_ids


def test_safety_agent_blocks_static_rule_errors():
    state = State(
        user_requirement="Test MISRA rule library",
        language="c",
        source_code="""
void copy(char *dst, const char *src)
{
    strcpy(dst, src);
}
""",
        status=WorkflowStatus.REVIEWING,
    )

    state = SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("MISRA-C:21.6" in review.message for review in state.reviews)
    assert len(state.review_history) == len(state.reviews)


def test_automotive_safety_and_security_rules():
    code = """
const char *api_key = "vehicle-secret-token";

void can_send_frame(uint8_t *payload, uint8_t length)
{
    while (1) {
        transmit(payload, length);
    }
}

void ota_update(const uint8_t *image, uint32_t size)
{
    flash_write(image, size);
}

uint32_t make_nonce(void)
{
    return (uint32_t)rand();
}
"""

    issues = run_compliance_checks(code, "c")
    rule_ids = {issue.rule_id for issue in issues}

    assert "ISO21434:SEC-CREDENTIAL-01" in rule_ids
    assert "ISO26262-SW:CONTROL-FLOW-01" in rule_ids
    assert "ISO26262-CAN:PAYLOAD-BOUNDS-01" in rule_ids
    assert "UNECE-R156:SOFTWARE-INTEGRITY-01" in rule_ids
    assert "ISO21434:CRYPTO-01" in rule_ids


def test_cpp_automotive_security_rules():
    code = """
bool debug_unlock_enabled = true;

void firmware_install(const std::vector<unsigned char>& image)
{
    write_flash(image.data(), image.size());
}

int sample()
{
    assert(debug_unlock_enabled);
    return rand();
}
"""

    issues = run_compliance_checks(code, "cpp")
    rule_ids = {issue.rule_id for issue in issues}

    assert "ISO21434:SEC-BYPASS-01" in rule_ids
    assert "UNECE-R156:SOFTWARE-INTEGRITY-01" in rule_ids
    assert "ISO26262-SW:DEFENSIVE-01" in rule_ids
    assert "ISO21434:CRYPTO-01" in rule_ids


def test_safety_agent_marks_invalid_llm_review_as_blocking_issue():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="int main(void) { return 0; }",
        status=WorkflowStatus.REVIEWING,
    )
    agent = SafetyAgent(use_llm=False)

    agent._parse_review_response("not-json-response", state)

    assert state.has_critical_issues()
    assert any(
        review.message == "LLM 审查响应不是合法的 JSON。"
        for review in state.reviews
    )


def test_safety_agent_deduplicates_llm_issue_against_static_rules():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="void copy(char *dst, const char *src) { strcpy(dst, src); }",
        status=WorkflowStatus.REVIEWING,
    )
    agent = SafetyAgent(use_llm=False)
    agent._review_with_static_rules(state)
    response = '{"issues":[{"severity":"ERROR","line":1,"message":"[MISRA-C:21.6] strcpy: 应使用带显式长度检查的有界拷贝"}],"summary":"found"}'

    agent._parse_review_response(response, state)

    matching = [review for review in state.reviews if "MISRA-C:21.6" in review.message]
    assert len(matching) == 1
    assert len(state.static_reviews) == 1
    assert len(state.llm_reviews) == 0


def test_safety_agent_filters_initialized_variable_false_positive():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="""
int sample(void)
{
    uint8_t seed_length = 0U;
    seed_length = 4U;
    return seed_length;
}
""",
        status=WorkflowStatus.REVIEWING,
    )
    agent = SafetyAgent(use_llm=False)
    response = '{"issues":[{"severity":"CRITICAL","line":5,"message":"变量 seed_length 可能未初始化。"}],"summary":"found"}'

    agent._parse_review_response(response, state)

    assert state.reviews == []


def test_safety_agent_filters_guarded_buffer_false_positive():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="""
uint8_t sample(uint8_t *response, uint8_t *response_len, uint8_t seed_length)
{
    if ((response == NULL) || (response_len == NULL)) {
        return 0U;
    }
    if ((*response_len) >= (seed_length + 1U)) {
        response[0] = 0x01U;
    }
    return 1U;
}
""",
        status=WorkflowStatus.REVIEWING,
    )
    agent = SafetyAgent(use_llm=False)
    response = '{"issues":[{"severity":"ERROR","line":7,"message":"response 可能缓冲区越界。"}],"summary":"found"}'

    agent._parse_review_response(response, state)

    assert state.reviews == []


def test_safety_agent_filters_guarded_memcpy_false_positive():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="""
uint8_t sample(uint8_t *response, uint8_t *response_len, const uint8_t *seed, uint8_t seed_length)
{
    if ((response == NULL) || (response_len == NULL) || (seed == NULL)) {
        return 0U;
    }
    if ((*response_len) >= (seed_length + 1U)) {
        response[0] = 0x01U;
        (void)memcpy(response + 1U, seed, seed_length);
        return 1U;
    }
    return 0U;
}
""",
        status=WorkflowStatus.REVIEWING,
    )
    agent = SafetyAgent(use_llm=False)
    response = '{"issues":[{"severity":"ERROR","line":8,"message":"memcpy 调用可能造成缓冲区溢出。"}],"summary":"found"}'

    agent._parse_review_response(response, state)

    assert state.reviews == []


def test_safety_agent_marks_disappeared_issue_as_resolved():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="int main(void) { return 0; }",
        status=WorkflowStatus.REVIEWING,
        iteration_count=2,
    )
    state.add_review(
        Review(
            agent="Safety Officer",
            severity=ReviewSeverity.ERROR,
            message="[RULE-1] Old issue",
            line_number=1,
        )
    )
    state.archive_reviews(reason="new_revision_submitted")
    state.increment_iteration()

    SafetyAgent(use_llm=False).process(state)

    assert len(state.reviews) == 0
    assert state.review_history[0].resolved_at_iteration == 3
    assert state.review_history[0].resolution_reason == "fixed_in_revision"


def test_safety_agent_turns_protocol_findings_into_blocking_reviews():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="int main(void) { return 0; }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="CAN",
            check_id="CAN-DLC-BOUNDS",
            category="payload bounds",
            severity=ReviewSeverity.ERROR,
            message="Protocol check failed.",
            recommendation="Validate payload length.",
        )
    )

    SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("[CAN-DLC-BOUNDS] Protocol check failed." == review.message for review in state.reviews)
    assert len(state.protocol_reviews) == 1


def test_safety_agent_blocks_ethernet_protocol_findings():
    state = State(
        user_requirement="Review ethernet parser.",
        language="c",
        source_code="int parse_frame(const unsigned char *data) { return 0; }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="Automotive Ethernet",
            check_id="ETH-FRAME-BOUNDS",
            category="frame bounds",
            severity=ReviewSeverity.ERROR,
            message="车载以太网帧长度和缓冲区边界应在访问前校验。",
            recommendation="校验 frame_length 和 buffer_length。",
        )
    )

    SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("ETH-FRAME-BOUNDS" in review.message for review in state.reviews)


def test_safety_agent_blocks_someip_protocol_findings():
    state = State(
        user_requirement="Review SOME/IP parser.",
        language="c",
        source_code="int parse_someip(const unsigned char *buffer) { return 0; }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="SOME/IP",
            check_id="SOMEIP-LENGTH-BOUNDS",
            category="length bounds",
            severity=ReviewSeverity.ERROR,
            message="SOME/IP 报文长度和头部边界应在解析前校验。",
            recommendation="校验 message_length 和 buffer 长度。",
        )
    )

    SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("SOMEIP-LENGTH-BOUNDS" in review.message for review in state.reviews)


def test_safety_agent_blocks_uds_protocol_findings():
    state = State(
        user_requirement="Review UDS handler.",
        language="c",
        source_code="int uds_handle(unsigned char sid) { return 0; }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="UDS",
            check_id="UDS-SECURITY-ACCESS",
            category="security access",
            severity=ReviewSeverity.ERROR,
            message="UDS SecurityAccess 应包含种子/密钥校验、失败计数和锁定机制。",
            recommendation="增加 seed/key 校验和锁定处理。",
        )
    )

    SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("UDS-SECURITY-ACCESS" in review.message for review in state.reviews)


def test_safety_agent_separates_review_sources():
    state = State(
        user_requirement="Review mixed findings.",
        language="c",
        source_code="void copy(char *dst, const char *src) { strcpy(dst, src); }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="CAN",
            check_id="CAN-DLC-BOUNDS",
            category="payload bounds",
            severity=ReviewSeverity.ERROR,
            message="Protocol check failed.",
            recommendation="Validate payload length.",
        )
    )

    agent = SafetyAgent(use_llm=False)
    agent._review_protocol_findings(state)
    agent._review_with_static_rules(state)
    agent._parse_review_response(
        '{"issues":[{"severity":"WARNING","line":1,"message":"额外的低置信提示。"}],"summary":"found"}',
        state,
        only_non_blocking=True,
    )

    assert len(state.protocol_reviews) == 1
    assert len(state.static_reviews) >= 1
    assert len(state.llm_reviews) == 1
    assert len(state.reviews) == len(state.protocol_reviews) + len(state.static_reviews) + len(state.llm_reviews)


def test_safety_agent_suppresses_blocking_llm_findings_when_high_confidence_issues_exist():
    state = State(
        user_requirement="Review generated code.",
        language="c",
        source_code="void copy(char *dst, const char *src) { strcpy(dst, src); }",
        status=WorkflowStatus.REVIEWING,
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="UDS",
            check_id="UDS-SECURITY-ACCESS",
            category="security access",
            severity=ReviewSeverity.ERROR,
            message="UDS SecurityAccess 应包含种子/密钥校验、失败计数和锁定机制。",
            recommendation="增加 seed/key 校验和锁定处理。",
        )
    )
    agent = SafetyAgent(use_llm=False)
    agent._review_protocol_findings(state)

    agent._parse_review_response(
        '{"issues":[{"severity":"ERROR","line":10,"message":"低可信阻塞问题。"},{"severity":"WARNING","line":12,"message":"低可信提示。"}],"summary":"found"}',
        state,
        only_non_blocking=True,
    )

    assert all(review.message != "低可信阻塞问题。" for review in state.llm_reviews)
    assert any(review.message == "低可信提示。" for review in state.llm_reviews)


def main():
    test_misra_c_static_rules()
    test_misra_recursion_check_does_not_false_positive_on_nested_calls()
    test_autosar_cpp_static_rules()
    test_safety_agent_blocks_static_rule_errors()
    test_automotive_safety_and_security_rules()
    test_cpp_automotive_security_rules()
    test_safety_agent_marks_invalid_llm_review_as_blocking_issue()
    test_safety_agent_deduplicates_llm_issue_against_static_rules()
    test_safety_agent_filters_initialized_variable_false_positive()
    test_safety_agent_filters_guarded_buffer_false_positive()
    test_safety_agent_filters_guarded_memcpy_false_positive()
    test_safety_agent_marks_disappeared_issue_as_resolved()
    test_safety_agent_turns_protocol_findings_into_blocking_reviews()
    test_safety_agent_blocks_ethernet_protocol_findings()
    test_safety_agent_blocks_someip_protocol_findings()
    test_safety_agent_blocks_uds_protocol_findings()
    test_safety_agent_separates_review_sources()
    test_safety_agent_suppresses_blocking_llm_findings_when_high_confidence_issues_exist()
    print("Sprint 3 rule tests passed.")


if __name__ == "__main__":
    main()
