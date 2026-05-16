"""Safety 智能体：结合静态规则和 LLM 审查代码。"""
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

        self._review_protocol_findings(state)
        self._review_with_static_rules(state)
        self._review_with_llm(state)
        state.resolve_stale_reviews()

        if state.has_critical_issues():
            self.log(f"发现 {len(state.reviews)} 条阻塞问题。")
            state.status = WorkflowStatus.FIXING
        else:
            self.log("安全审查通过。")
            state.status = WorkflowStatus.REVIEWING

        return state

    def _review_protocol_findings(self, state: State) -> None:
        for finding in state.protocol_findings:
            if finding.severity not in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}:
                continue
            if not self._protocol_finding_requires_review(finding, state.source_code):
                continue

            review = Review(
                agent=finding.source,
                severity=finding.severity,
                message=f"[{finding.check_id}] {finding.message}",
                line_number=finding.line_number,
            )
            state.add_review(review)
            self.log(f"协议阻塞问题: {review.message}")

    def _protocol_finding_requires_review(self, finding, code: str) -> bool:
        code_lower = code.lower()

        if finding.check_id == "CAN-ID-RANGE":
            has_frame_type = (
                "frame_type" in code_lower
                or "can_frame_standard" in code_lower
                or "can_frame_extended" in code_lower
                or "extended" in code_lower
            )
            has_standard_limit = "0x7ff" in code_lower
            has_extended_limit = "0x1fffffff" in code_lower
            return not (has_frame_type and has_standard_limit and has_extended_limit)

        if finding.check_id == "CAN-DLC-BOUNDS":
            has_length_reference = any(token in code_lower for token in ("length", "dlc", "len"))
            has_limit = any(token in code_lower for token in ("can_max", "canfd_max", "max_data_length"))
            has_check = any(token in code_lower for token in (">", "<=", ">=", "<"))
            return not (has_length_reference and has_limit and has_check)

        if finding.check_id == "LIN-PID-PARITY":
            return not any(token in code_lower for token in ("lin_make_pid", "lin_validate_pid", "parity"))

        if finding.check_id == "LIN-CHECKSUM-MODE":
            return not any(token in code_lower for token in ("checksum_mode", "classic checksum", "enhanced checksum"))

        if finding.check_id == "ETH-FRAME-BOUNDS":
            has_length = any(token in code_lower for token in ("frame_length", "buffer_length", "length", "len"))
            has_bound_check = any(token in code_lower for token in ("<", ">", "<=", ">="))
            return not (has_length and has_bound_check)

        if finding.check_id == "ETH-HEADER-VALIDATION":
            has_mac = "mac" in code_lower
            has_type = "ether_type" in code_lower or "ethertype" in code_lower
            has_vlan = "vlan" in code_lower or "tsn" in code_lower
            return not ((has_mac and has_type) or (has_type and has_vlan))

        if finding.check_id == "SOMEIP-LENGTH-BOUNDS":
            has_length = any(token in code_lower for token in ("message_length", "length", "header_length"))
            has_buffer = "buffer" in code_lower
            has_check = any(token in code_lower for token in ("<", ">", "<=", ">="))
            return not (has_length and has_buffer and has_check)

        if finding.check_id == "SOMEIP-SESSION-CONSISTENCY":
            required_tokens = ("service_id", "method_id", "client_id", "session_id")
            return not all(token in code_lower for token in required_tokens)

        if finding.check_id == "UDS-SERVICE-VALIDATION":
            has_sid = "sid" in code_lower or "service_id" in code_lower
            has_sub = "sub_function" in code_lower or "subfunction" in code_lower
            has_length = "length" in code_lower or "payload_length" in code_lower
            return not (has_sid and has_sub and has_length)

        if finding.check_id == "UDS-SECURITY-ACCESS":
            has_seed = "seed" in code_lower
            has_key = "key" in code_lower
            has_counter_or_lock = "fail_count" in code_lower or "lock" in code_lower or "attempt" in code_lower
            return not (has_seed and has_key and has_counter_or_lock)

        return False

    def _review_with_static_rules(self, state: State) -> None:
        issues = run_compliance_checks(state.source_code, state.language)
        for issue in issues:
            review = Review(
                agent=self.name,
                severity=issue.severity,
                message=f"[{issue.rule_id}] {issue.message}",
                line_number=issue.line_number,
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
            if not json_match:
                raise json.JSONDecodeError("No JSON object found.", response, 0)
            data = json.loads(json_match.group())

            for issue in data.get("issues", []):
                severity_name = str(issue.get("severity", "WARNING")).upper()
                severity = ReviewSeverity.__members__.get(
                    severity_name,
                    ReviewSeverity.WARNING,
                )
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
            self.log("LLM 审查响应不是合法的 JSON，已按阻塞问题处理。")
            state.add_review(
                Review(
                    agent=self.name,
                    severity=ReviewSeverity.ERROR,
                    message="LLM 审查响应不是合法的 JSON。",
                )
            )
