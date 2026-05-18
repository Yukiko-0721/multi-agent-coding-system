"""Workflow smoke tests using the offline mock LLM."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.coder import CoderAgent
from core.orchestrator import Orchestrator
from core.state import ProtocolFinding, Review, ReviewSeverity, State, WorkflowStatus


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


def test_python_workflow():
    orchestrator = Orchestrator(use_llm=False)
    state = orchestrator.run(
        requirement="Write a Pydantic model for user data.",
        language="python",
    )

    assert state.status == WorkflowStatus.FINISHED
    assert "BaseModel" in state.source_code


def test_max_iterations():
    state = State(user_requirement="iteration limit test", max_iterations=2)
    assert not state.is_max_iterations_reached()
    state.increment_iteration()
    assert not state.is_max_iterations_reached()
    state.increment_iteration()
    assert state.is_max_iterations_reached()


def test_review_history_is_preserved_when_coder_submits_new_revision():
    state = State(
        user_requirement="Fix the blocking issue.",
        language="c",
        source_code="int main(void) { return 1; }",
        previous_code="int main(void) { return 0; }",
        status=WorkflowStatus.FIXING,
        iteration_count=2,
    )
    state.add_review(
        Review(
            agent="Safety Officer",
            severity=ReviewSeverity.ERROR,
            message="Blocking issue to fix.",
            line_number=1,
        )
    )

    updated = CoderAgent(use_llm=False).process(state)

    assert updated.status == WorkflowStatus.REVIEWING
    assert len(updated.reviews) == 0
    assert len(updated.review_history) == 1
    assert updated.review_history[0].active is False
    assert updated.review_history[0].archive_reason == "new_revision_submitted"
    assert updated.review_history[0].archived_at_iteration == 2
    assert updated.review_history[0].resolved_at_iteration is None


def test_duplicate_review_reuses_existing_history_entry():
    state = State(iteration_count=3)

    first = state.add_review(
        Review(
            agent="Safety Officer",
            severity=ReviewSeverity.ERROR,
            message="[RULE-1] Duplicate issue",
            line_number=10,
        )
    )
    second = state.add_review(
        Review(
            agent="Safety Officer",
            severity=ReviewSeverity.ERROR,
            message="[RULE-1] Duplicate issue",
            line_number=10,
        )
    )

    assert first is second
    assert len(state.reviews) == 1
    assert len(state.review_history) == 1
    assert state.review_history[0].occurrence_count == 2


def test_protocol_findings_participate_in_workflow_blocking():
    orchestrator = Orchestrator(use_llm=False)
    state = orchestrator.run(
        requirement="Implement a LIN schedule table and PID checksum helper.",
        language="c",
    )

    assert state.protocol_findings
    assert any(finding.protocol == "LIN" for finding in state.protocol_findings)


def test_coder_includes_protocol_blockers_in_first_draft_prompt():
    state = State(
        user_requirement="Implement a LIN schedule table and PID checksum helper.",
        language="c",
        context="## 车载协议专家建议\n\n### LIN\n生成约束：\n- 计算并校验 protected identifier 的奇偶校验位。",
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="LIN",
            check_id="LIN-PID-PARITY",
            category="PID 校验",
            severity=ReviewSeverity.ERROR,
            message="LIN protected identifier 应计算并校验奇偶校验位。",
            recommendation="实现 lin_make_pid 或 lin_validate_pid。",
        )
    )

    prompt = CoderAgent(use_llm=False)._format_generation_context(state)

    assert "协议必须实现/必须校验项" in prompt
    assert "LIN-PID-PARITY" in prompt


def test_coder_includes_protocol_blockers_in_fix_prompt():
    state = State(
        user_requirement="Implement UDS security access and diagnostic session handling.",
        language="c",
        previous_code="int main(void) { return 0; }",
    )
    state.add_review(
        Review(
            agent="Safety Officer",
            severity=ReviewSeverity.ERROR,
            message="[UDS-SERVICE-VALIDATION] Missing SID validation.",
            line_number=1,
        )
    )
    state.add_protocol_finding(
        ProtocolFinding(
            protocol="UDS",
            check_id="UDS-SECURITY-ACCESS",
            category="安全访问",
            severity=ReviewSeverity.ERROR,
            message="UDS SecurityAccess 应包含种子/密钥校验、失败计数和锁定机制。",
            recommendation="增加 seed/key 校验和锁定处理。",
        )
    )

    prompt = CoderAgent(use_llm=False)._format_fix_requirements(state)

    assert "必须关闭的当前审查问题" in prompt
    assert "协议必须实现/必须校验项" in prompt
    assert "UDS-SECURITY-ACCESS" in prompt


def main():
    test_can_message_workflow()
    test_python_workflow()
    test_max_iterations()
    test_review_history_is_preserved_when_coder_submits_new_revision()
    test_duplicate_review_reuses_existing_history_entry()
    test_protocol_findings_participate_in_workflow_blocking()
    test_coder_includes_protocol_blockers_in_first_draft_prompt()
    test_coder_includes_protocol_blockers_in_fix_prompt()
    print("Workflow tests passed.")


if __name__ == "__main__":
    main()
