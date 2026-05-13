"""Architect 智能体：决定工作流是否继续迭代。"""
import json
import re

from agents.base import Agent
from core.state import State, WorkflowStatus
from llm.prompts import (
    ARCHITECT_REVIEW_PROMPT_TEMPLATE,
    ARCHITECT_SYSTEM_PROMPT,
    format_reviews_for_prompt,
)


class ArchitectAgent(Agent):
    """在审查后批准、驳回或放弃生成代码。"""

    def __init__(self, use_llm: bool = True):
        super().__init__("Architect", use_llm=use_llm)

    def process(self, state: State) -> State:
        self.log("开始架构决策。")
        return self._decide_with_llm(state)

    def _decide_with_llm(self, state: State) -> State:
        user_prompt = ARCHITECT_REVIEW_PROMPT_TEMPLATE.format(
            iteration=state.iteration_count,
            max_iteration=state.max_iterations,
            code=state.source_code,
            reviews=format_reviews_for_prompt(state.reviews),
            requirement=state.user_requirement,
        )
        messages = [
            {"role": "system", "content": ARCHITECT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        response = self.llm_client.chat(messages)
        decision_data = self._parse_decision(response)
        decision = str(decision_data.get("decision", "REJECT")).upper()
        reason = decision_data.get("reason", "未提供原因。")

        if state.has_critical_issues() and decision == "APPROVE":
            decision = "REJECT"
            reason = "仍存在阻塞级审查问题。"

        self.log(f"决策: {decision}")
        self.log(f"原因: {reason}")

        if decision == "APPROVE":
            state.status = WorkflowStatus.FINISHED
            return state

        if decision == "ABANDON" or state.is_max_iterations_reached():
            state.status = WorkflowStatus.FAILED
            return state

        suggestions = decision_data.get("suggestions", [])
        if isinstance(suggestions, list):
            state.architect_suggestions = [str(item) for item in suggestions]
        state.status = WorkflowStatus.DRAFTING
        return state

    def _parse_decision(self, response: str) -> dict:
        try:
            json_match = re.search(r"\{.*\}", response, re.DOTALL)
            if json_match:
                json_text = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", json_match.group())
                return json.loads(json_text)
        except json.JSONDecodeError:
            pass

        response_lower = response.lower()
        if "approve" in response_lower:
            return {"decision": "APPROVE", "reason": "根据响应推断。"}
        if "abandon" in response_lower:
            return {"decision": "ABANDON", "reason": "根据响应推断。"}
        return {"decision": "REJECT", "reason": "根据响应推断。"}
