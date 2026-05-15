"""Workflow smoke tests using the offline mock LLM."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.coder import CoderAgent
from core.orchestrator import Orchestrator
from core.state import Review, ReviewSeverity, State, WorkflowStatus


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
    assert any(review.agent == "CAN/LIN Protocol Expert" for review in state.review_history)
    assert state.iteration_count > 1


def main():
    test_can_message_workflow()
    test_python_workflow()
    test_max_iterations()
    test_review_history_is_preserved_when_coder_submits_new_revision()
    test_duplicate_review_reuses_existing_history_entry()
    test_protocol_findings_participate_in_workflow_blocking()
    print("Workflow tests passed.")


if __name__ == "__main__":
    main()
