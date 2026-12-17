"""Safety 智能体：结合协议规则、静态规则和 LLM 审查代码。"""
import json
import re

from agents.base import Agent
from core.state import Review, ReviewSeverity, State, WorkflowStatus
from llm.prompts import SAFETY_REVIEW_PROMPT_TEMPLATE, get_safety_system_prompt
from rules import run_compliance_checks, strip_comments_and_strings


class SafetyAgent(Agent):
    """审查生成代码中的阻塞级安全与合规问题。"""

    def __init__(self, use_llm: bool = True, llm_config=None):
        super().__init__("Safety Officer", use_llm=use_llm, llm_config=llm_config)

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
                source_type="protocol",
            )
            state.add_review(review)
            self.log(f"协议阻塞问题: {review.message}")

    def _protocol_finding_requires_review(self, finding, code: str) -> bool:
        cleaned = strip_comments_and_strings(code or "").lower()
        # ``_protocol_check_satisfied`` 返回 True 表示代码已实现该检查项；
        # 本方法返回 True 表示仍需要发阻塞问题。
        return not self._protocol_check_satisfied(finding.check_id, cleaned)

    def _protocol_check_satisfied(self, check_id: str, cleaned: str) -> bool:
        """在已剥离注释和字符串、归一化为小写的源码上判断某协议检查项是否已满足。

        返回 ``True`` 表示代码中**已实现**该项，无需再发阻塞问题。
        """

        def has_any(*tokens: str) -> bool:
            return any(token in cleaned for token in tokens)

        def has_all(*tokens: str) -> bool:
            return all(token in cleaned for token in tokens)

        if check_id == "CAN-ID-RANGE":
            has_frame_type = has_any(
                "frame_type",
                "can_frame_standard",
                "can_frame_extended",
                "extended",
            )
            has_standard_limit = "0x7ff" in cleaned
            has_extended_limit = "0x1fffffff" in cleaned
            return has_frame_type and has_standard_limit and has_extended_limit

        if check_id == "CAN-DLC-BOUNDS":
            has_length_reference = has_any("length", "dlc", "len")
            has_limit = has_any("can_max", "canfd_max", "max_data_length", "max_dlc")
            has_check = has_any(">", "<=", ">=", "<")
            return has_length_reference and has_limit and has_check

        if check_id == "LIN-PID-PARITY":
            return has_any("lin_make_pid", "lin_validate_pid", "compute_pid", "pid_parity")

        if check_id == "LIN-CHECKSUM-MODE":
            return has_any("checksum_mode", "classic_checksum", "enhanced_checksum")

        if check_id == "ETH-FRAME-BOUNDS":
            has_length = has_any("frame_length", "buffer_length", "payload_length", "length", "len")
            has_bound_check = has_any("<", ">", "<=", ">=")
            return has_length and has_bound_check

        if check_id == "ETH-HEADER-VALIDATION":
            has_mac = has_any("mac", "dest_mac", "src_mac")
            has_type = has_any("ether_type", "ethertype")
            has_vlan = has_any("vlan", "vlan_id", "tsn", "pcp")
            return (has_mac and has_type) or (has_type and has_vlan)

        if check_id == "SOMEIP-LENGTH-BOUNDS":
            has_length = has_any("message_length", "length", "header_length", "payload_length")
            has_buffer = has_any("buffer", "payload", "data", "pdu")
            has_check = has_any("<", ">", "<=", ">=")
            # SOME/IP 头部特定长度字段：只在出现 SOME/IP 头部相关 token 时才算已实现。
            has_someip_header = has_any("message_length", "header_length", "someip")
            return has_length and has_buffer and has_check and has_someip_header

        if check_id == "SOMEIP-SESSION-CONSISTENCY":
            return has_all("service_id", "method_id", "client_id", "session_id")

        if check_id == "UDS-SERVICE-VALIDATION":
            has_sid = has_any("sid", "service_id", "uds_sid")
            has_sub = has_any("sub_function", "subfunction", "sub_function", "sub-function", "subfunc")
            has_length = has_any("length", "payload_length", "data_length")
            return has_sid and has_sub and has_length

        if check_id == "UDS-SECURITY-ACCESS":
            has_seed = has_any("seed", "challenge", "request_seed")
            has_key = has_any("key", "response", "computed_key")
            has_counter_or_lock = has_any(
                "fail_count",
                "failure_count",
                "fail_counter",
                "failure_counter",
                "lock",
                "is_locked",
                "locked",
                "attempt",
                "attempts",
                "lockout",
                "retry_count",
            )
            return has_seed and has_key and has_counter_or_lock

        return False

    def _review_with_static_rules(self, state: State) -> None:
        issues = run_compliance_checks(state.source_code, state.language)
        for issue in issues:
            review = Review(
                agent=self.name,
                severity=issue.severity,
                message=f"[{issue.rule_id}] {issue.message}",
                line_number=issue.line_number,
                source_type="static",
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

        only_non_blocking = state.has_high_confidence_issues()
        if only_non_blocking:
            self.log("已存在高置信阻塞项，LLM 审查仅允许补充 WARNING/INFO。")

        self.log("开始调用 LLM 审查接口...")
        response = self.llm_client.chat(messages, temperature=0.3)
        self.log("LLM 审查接口返回完成。")
        self._parse_review_response(response, state, only_non_blocking=only_non_blocking)

    def _parse_review_response(
        self,
        response: str,
        state: State,
        only_non_blocking: bool = False,
    ) -> None:
        try:
            json_match = re.search(r"\{[\s\S]*\}", response)
            if not json_match:
                raise json.JSONDecodeError("No JSON object found.", response, 0)
            data = json.loads(json_match.group())

            existing_rule_messages = {
                review.message
                for review in state.reviews
                if review.source_type in {"protocol", "static"}
            }

            for issue in data.get("issues", []):
                severity_name = str(issue.get("severity", "WARNING")).upper()
                severity = ReviewSeverity.__members__.get(
                    severity_name,
                    ReviewSeverity.WARNING,
                )
                message = issue.get("message", "未知问题")
                line_number = issue.get("line")

                if only_non_blocking and severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}:
                    self.log(f"忽略低可信阻塞级 LLM 问题: {message}")
                    continue

                if any(message in existing for existing in existing_rule_messages):
                    continue

                if self._is_probable_false_positive(message, line_number, state.source_code):
                    self.log(f"忽略疑似误报: {message}")
                    continue

                review = Review(
                    agent=self.name,
                    severity=severity,
                    message=message,
                    line_number=line_number,
                    source_type="llm",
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
                    source_type="llm",
                )
            )

    def _is_probable_false_positive(
        self,
        message: str,
        line_number: int | None,
        code: str,
    ) -> bool:
        return (
            self._looks_like_uninitialized_variable_false_positive(message, line_number, code)
            or self._looks_like_guarded_buffer_false_positive(message, line_number, code)
            or self._looks_like_guarded_copy_false_positive(message, line_number, code)
        )

    def _looks_like_uninitialized_variable_false_positive(
        self,
        message: str,
        line_number: int | None,
        code: str,
    ) -> bool:
        lower = message.lower()
        if not any(token in lower for token in ("未初始化", "可能未初始化", "uninitialized", "not initialized")):
            return False

        identifiers = re.findall(r"\b[A-Za-z_]\w*\b", message)
        if not identifiers:
            return False

        code_lines = code.splitlines()
        limit = len(code_lines) if line_number is None else max(0, min(line_number, len(code_lines)))
        prefix = "\n".join(code_lines[:limit])

        for identifier in identifiers:
            if identifier.lower() in {"null", "json", "error", "warning", "critical"}:
                continue
            pattern = re.compile(rf"\b{re.escape(identifier)}\b\s*=\s*[^;]+;")
            if pattern.search(prefix):
                return True
        return False

    def _looks_like_guarded_buffer_false_positive(
        self,
        message: str,
        line_number: int | None,
        code: str,
    ) -> bool:
        lower = message.lower()
        buffer_keywords = ("缓冲区", "越界", "溢出", "out of bounds", "buffer overflow")
        if not any(token in lower for token in buffer_keywords):
            return False

        code_lines = code.splitlines()
        if line_number is None:
            start = 0
            end = len(code_lines)
        else:
            start = max(0, line_number - 12)
            end = min(len(code_lines), line_number + 3)
        window = "\n".join(code_lines[start:end]).lower()
        whole = code.lower()

        has_null_guard = any(
            token in whole
            for token in ("response == null", "response == 0", "response_len == null", "response_len == 0")
        )
        has_size_guard = any(
            token in window
            for token in (
                "*response_len <",
                "*response_len <=",
                "response_len <",
                "response_len <=",
                "(*response_len) >=",
                "(*response_len) >",
                "buffer_length",
                "payload_length",
                "seed_length <=",
                "key_length <=",
            )
        )

        return has_null_guard and has_size_guard

    def _looks_like_guarded_copy_false_positive(
        self,
        message: str,
        line_number: int | None,
        code: str,
    ) -> bool:
        lower = message.lower()
        if "memcpy" not in lower and "拷贝" not in lower and "复制" not in lower:
            return False

        code_lines = code.splitlines()
        if line_number is None:
            start = 0
            end = len(code_lines)
        else:
            start = max(0, line_number - 16)
            end = min(len(code_lines), line_number + 4)
        window = "\n".join(code_lines[start:end]).lower()

        has_explicit_copy_loop = "for (" in window and "response[" in window
        has_memcpy = "memcpy(" in window
        has_response_guard = any(
            token in window
            for token in ("*response_len", "response_len", "seed_length", "key_length", "payload_length")
        )
        has_bound_check = any(
            token in window
            for token in ("<=", ">=", "<", ">")
        )

        return (has_memcpy or has_explicit_copy_loop) and has_response_guard and has_bound_check
