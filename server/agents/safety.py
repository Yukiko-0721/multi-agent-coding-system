"""Safety Officer 智能体：执行静态规则和 LLM 辅助代码审查。"""
import json
import re

from agents.base import Agent
from core.state import Review, ReviewSeverity, State, WorkflowStatus
from llm.prompts import SAFETY_REVIEW_PROMPT_TEMPLATE, get_safety_system_prompt
from rules import run_compliance_checks


class SafetyAgent(Agent):
    """审查生成代码中的阻塞级安全与合规问题。"""

    def __init__(self, use_llm: bool = True):
        super().__init__("Safety Officer", use_llm=use_llm)

    def process(self, state: State) -> State:
        self.log("开始安全审查。")

        self._review_with_static_rules(state)
        self._review_with_llm(state)

        if state.has_critical_issues():
            self.log(f"发现 {len(state.reviews)} 条问题，代码需要修改。")
            state.status = WorkflowStatus.FIXING
        else:
            self.log("安全审查通过。")
            state.status = WorkflowStatus.REVIEWING

        return state

    def _review_with_static_rules(self, state: State) -> None:
        issues = run_compliance_checks(state.source_code, state.language)
        for issue in issues:
            review = Review(
                agent=self.name,
                severity=issue.severity,
                message=f"[{issue.rule_id}] {issue.message}",
                line_number=issue.line_number
            )
            state.add_review(review)
            self.log(f"静态规则发现问题: {review.message}")

        if not issues:
            self.log("静态规则检查通过。")

    def _review_with_llm(self, state: State) -> None:
        system_prompt = get_safety_system_prompt(state.language)
        prompt = SAFETY_REVIEW_PROMPT_TEMPLATE.format(code=state.source_code)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        response = self.llm_client.chat(messages, temperature=0.3)
        self._parse_review_response(response, state)

    def _parse_review_response(self, response: str, state: State) -> None:
        try:
            json_match = re.search(r"\{[\s\S]*\}", response)
            data = json.loads(json_match.group() if json_match else response)

            for issue in data.get("issues", []):
                severity_name = str(issue.get("severity", "WARNING")).upper()
                severity = ReviewSeverity.__members__.get(severity_name, ReviewSeverity.WARNING)
                review = Review(
                    agent=self.name,
                    severity=severity,
                message=issue.get("message", "未知问题"),
                    line_number=issue.get("line"),
                )
                state.add_review(review)
                self.log(f"LLM 发现问题: {review.message}")

            if not data.get("issues", []):
                self.log("LLM 审查通过。")

        except json.JSONDecodeError:
            self.log("无法解析 LLM 审查响应，已忽略。")
