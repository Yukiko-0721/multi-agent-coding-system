"""Coder 智能体：负责生成和修复源代码。"""
import re

from agents.base import Agent
from core.state import State, WorkflowStatus
from llm.prompts import (
    CODER_FIX_PROMPT_TEMPLATE,
    format_reviews_for_prompt,
    get_coder_system_prompt,
)


class CoderAgent(Agent):
    """使用真实或 Mock LLM 客户端生成源代码。"""

    def __init__(self, use_llm: bool = True):
        super().__init__("Coder", use_llm=use_llm)

    def process(self, state: State) -> State:
        self.log(f"收到需求: {state.user_requirement}")

        if state.reviews:
            self.log(f"收到 {len(state.reviews)} 条审查意见，准备修复。")
            for review in state.reviews:
                self.log(f"  - [{review.severity.value}] {review.message}")

        if state.architect_suggestions:
            self.log(f"收到 {len(state.architect_suggestions)} 条额外建议。")

        code = self._generate_with_llm(state)

        state.archive_reviews(reason="new_revision_submitted")
        state.architect_suggestions = []
        state.update_code(code)
        state.status = WorkflowStatus.REVIEWING
        return state

    def _generate_with_llm(self, state: State) -> str:
        system_prompt = get_coder_system_prompt(state.language)

        if not state.previous_code:
            user_prompt = (
                f"需求: {state.user_requirement}\n"
                f"语言: {state.language}\n"
                f"{self._format_context(state)}"
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        else:
            reviews_text = format_reviews_for_prompt(state.reviews)
            extra_guidance = self._format_context(state)
            fix_prompt = CODER_FIX_PROMPT_TEMPLATE.format(
                code=state.previous_code,
                reviews=f"{reviews_text}\n{extra_guidance}".strip(),
                requirement=state.user_requirement,
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": fix_prompt},
            ]

        response = self.llm_client.chat(messages)
        return self._extract_code_from_response(response)

    def _format_context(self, state: State) -> str:
        parts = []
        if state.context.strip():
            parts.append(f"上下文:\n{state.context.strip()}")
        if state.architect_suggestions:
            suggestions = "\n".join(f"- {item}" for item in state.architect_suggestions)
            parts.append(f"额外建议:\n{suggestions}")
        return "\n\n".join(parts)

    def _extract_code_from_response(self, response: str) -> str:
        if "```" in response:
            pattern = r"```(?:c|cpp|c\+\+|python|java|javascript|typescript)?\n?([\s\S]*?)```"
            matches = re.findall(pattern, response)
            if matches:
                return matches[0].strip()
        return response.strip()
