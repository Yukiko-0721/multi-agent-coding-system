"""Sprint 3 compliance rule tests."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.safety import SafetyAgent
from core.state import State, WorkflowStatus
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
        user_requirement="测试 MISRA 规则库",
        language="c",
        source_code="""
void copy(char *dst, const char *src)
{
    strcpy(dst, src);
}
""",
        status=WorkflowStatus.REVIEWING
    )

    state = SafetyAgent(use_llm=False).process(state)

    assert state.status == WorkflowStatus.FIXING
    assert any("MISRA-C:21.6" in review.message for review in state.reviews)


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


def main():
    test_misra_c_static_rules()
    test_autosar_cpp_static_rules()
    test_safety_agent_blocks_static_rule_errors()
    test_automotive_safety_and_security_rules()
    test_cpp_automotive_security_rules()
    print("✅ Sprint 3 规则库测试通过")


if __name__ == "__main__":
    main()
