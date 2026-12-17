"""Coder 智能体：负责生成和修复源代码。"""
import re

from agents.base import Agent
from core.state import ReviewSeverity, State, WorkflowStatus
from llm.prompts import (
    CODER_DRAFT_PROMPT_TEMPLATE,
    CODER_FIX_PROMPT_TEMPLATE,
    format_reviews_for_prompt,
    get_coder_system_prompt,
)


class CoderAgent(Agent):
    """使用真实或 Mock LLM 客户端生成源代码。"""

    def __init__(self, use_llm: bool = True, llm_config=None):
        super().__init__("Coder", use_llm=use_llm, llm_config=llm_config)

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
            user_prompt = CODER_DRAFT_PROMPT_TEMPLATE.format(
                requirement=state.user_requirement,
                language=state.language,
                context=self._format_generation_context(state),
            )
        else:
            user_prompt = CODER_FIX_PROMPT_TEMPLATE.format(
                code=state.previous_code,
                reviews=self._format_fix_requirements(state),
                requirement=state.user_requirement,
            )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        response = self.llm_client.chat(messages)
        return self._extract_code_from_response(response)

    def _format_generation_context(self, state: State) -> str:
        parts: list[str] = []

        if state.context.strip():
            parts.append(f"上下文：\n{state.context.strip()}")

        blocking_protocol_items = [
            finding
            for finding in state.protocol_findings
            if finding.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
        ]
        if blocking_protocol_items:
            lines = ["协议必须实现/必须校验项："]
            for finding in blocking_protocol_items:
                lines.append(
                    f"- [{finding.protocol}] {finding.check_id}: {finding.message}；建议：{finding.recommendation}"
                )
            parts.append("\n".join(lines))

        if state.architect_suggestions:
            lines = ["额外建议："]
            lines.extend(f"- {item}" for item in state.architect_suggestions)
            parts.append("\n".join(lines))

        return "\n\n".join(parts).strip() or "无"

    def _format_fix_requirements(self, state: State) -> str:
        sections: list[str] = []

        if state.reviews:
            sections.append("必须关闭的当前审查问题：")
            sections.append(format_reviews_for_prompt(state.reviews))

        blocking_protocol_items = [
            finding
            for finding in state.protocol_findings
            if finding.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
        ]
        if blocking_protocol_items:
            lines = ["协议必须实现/必须校验项："]
            for finding in blocking_protocol_items:
                lines.append(
                    f"- [{finding.protocol}] {finding.check_id}: {finding.message}；建议：{finding.recommendation}"
                )
            sections.append("\n".join(lines))

        if state.architect_suggestions:
            lines = ["架构建议："]
            lines.extend(f"- {item}" for item in state.architect_suggestions)
            sections.append("\n".join(lines))

        if state.context.strip():
            sections.append(f"补充上下文：\n{state.context.strip()}")

        return "\n\n".join(sections).strip() or "无附加要求。"

    def _extract_code_from_response(self, response: str) -> str:
        if "```" in response:
            pattern = r"```(?:c|cpp|c\+\+|python-carla|python|java|javascript|typescript)?\n?([\s\S]*?)```"
            matches = re.findall(pattern, response)
            if matches:
                return matches[0].strip()
        return response.strip()
