"""车载协议专家：向工作流状态注入领域约束和检查项。"""
import json
import re
from dataclasses import dataclass
from typing import Iterable, List

from agents.base import Agent
from core.state import ProtocolFinding, ReviewSeverity, State
from llm.prompts import PROTOCOL_EXPERT_CONTEXT_TEMPLATE, PROTOCOL_EXPERT_SYSTEM_PROMPT


CONTEXT_MARKER = "## 车载协议专家建议"


@dataclass(frozen=True)
class ProtocolProfile:
    """单个车载通信协议的静态指导信息。

    关键词分为三组，控制协议识别精度：
    - strong_keywords：强判别词，至少一个命中才算"识别到该协议"。
    - weak_keywords：弱判别词（如 `eventgroup`），仅在已有强判别词命中时
      作为加强证据，不单独触发识别。
    - negative_keywords：负向词，若出现在需求中会抑制本协议识别。
    """

    name: str
    strong_keywords: tuple[str, ...]
    weak_keywords: tuple[str, ...] = ()
    negative_keywords: tuple[str, ...] = ()
    guidance: tuple[str, ...] = ()
    review_points: tuple[str, ...] = ()
    finding_templates: tuple["ProtocolFindingTemplate", ...] = ()

    @property
    def keywords(self) -> tuple[str, ...]:
        """向后兼容的扁平关键词集合。"""

        return self.strong_keywords + self.weak_keywords


@dataclass(frozen=True)
class ProtocolFindingTemplate:
    """结构化协议检查项模板。"""

    check_id: str
    category: str
    severity: ReviewSeverity
    message: str
    recommendation: str


CAN_PROFILE = ProtocolProfile(
    name="CAN",
    strong_keywords=(
        "can",
        "controller area network",
        "canfd",
        "can fd",
        "arbitration id",
        "dlc",
        "bus-off",
        "iso 11898",
    ),
    guidance=(
        "读写帧字段前先校验消息指针。",
        "校验仲裁 ID 时要区分 11 位标准帧和 29 位扩展帧。",
        "复制或发送数据前校验 payload 长度或 DLC。",
        "为经典 CAN 和 CAN FD 定义明确的长度上限常量。",
        "信号打包和解包时显式声明大小端和位偏移。",
        "对非法输入、超时、bus-off、驱动失败暴露清晰返回码。",
        "安全关键的发送和接收路径避免动态内存分配。",
    ),
    review_points=(
        "访问 payload 前已经做了指针校验。",
        "DLC 边界与所选帧类型一致。",
        "驱动失败、超时和 bus-off 状态得到处理。",
        "协议路径中没有 malloc/free 和无界循环。",
    ),
    finding_templates=(
        ProtocolFindingTemplate(
            check_id="CAN-ID-RANGE",
            category="帧标识符",
            severity=ReviewSeverity.ERROR,
            message="CAN 仲裁 ID 校验应区分标准帧和扩展帧的取值范围。",
            recommendation="在接口中显式传入帧类型，并按 11 位或 29 位范围校验 arbitration_id。",
        ),
        ProtocolFindingTemplate(
            check_id="CAN-DLC-BOUNDS",
            category="payload 边界",
            severity=ReviewSeverity.ERROR,
            message="CAN/CAN FD 的 DLC 和 payload 长度应在使用前校验。",
            recommendation="定义经典 CAN 和 CAN FD 的最大长度常量，并在访问数据前校验 length。",
        ),
        ProtocolFindingTemplate(
            check_id="CAN-ERROR-STATE",
            category="错误处理",
            severity=ReviewSeverity.WARNING,
            message="发送路径应处理驱动失败、超时和 bus-off 状态。",
            recommendation="使用明确的返回码表达 OK、INVALID_PARAM、TIMEOUT、BUS_OFF、DRIVER_ERROR。",
        ),
        ProtocolFindingTemplate(
            check_id="CAN-SIGNAL-ENDIAN",
            category="信号打包",
            severity=ReviewSeverity.INFO,
            message="信号打包和解包应明确大小端和位偏移。",
            recommendation="为 pack/unpack 辅助函数提供 endian、start_bit 和 bit_length 约束。",
        ),
    ),
)

LIN_PROFILE = ProtocolProfile(
    name="LIN",
    strong_keywords=(
        "lin",
        "local interconnect network",
        "protected id",
        "pid",
        "lin checksum",
        "schedule table",
        "break field",
        "sync field",
        "iso 17987",
    ),
    guidance=(
        "访问 payload 前校验帧指针和数据长度。",
        "计算并校验 protected identifier 的奇偶校验位。",
        "显式选择 classic 或 enhanced checksum 模式。",
        "把调度时序、slot 时间和响应超时表达清楚。",
        "在 API 中区分主节点请求、从节点响应和诊断帧。",
        "为 checksum、timeout、parity、bus error 暴露明确返回码。",
        "LIN 编码、解码、调度和诊断路径避免动态内存分配。",
    ),
    review_points=(
        "PID 奇偶校验计算和校验逻辑清晰可见。",
        "checksum 模式明确且经过校验。",
        "调度和超时处理表达清楚。",
        "协议状态不依赖隐藏的动态内存。",
    ),
    finding_templates=(
        ProtocolFindingTemplate(
            check_id="LIN-PID-PARITY",
            category="PID 校验",
            severity=ReviewSeverity.ERROR,
            message="LIN protected identifier 应计算并校验奇偶校验位。",
            recommendation="实现 lin_make_pid 或 lin_validate_pid，覆盖 ID0-ID5、P0、P1。",
        ),
        ProtocolFindingTemplate(
            check_id="LIN-CHECKSUM-MODE",
            category="checksum",
            severity=ReviewSeverity.ERROR,
            message="LIN checksum 处理应显式声明 classic 或 enhanced 模式。",
            recommendation="在帧描述中携带 checksum_mode，并为诊断帧使用 classic checksum。",
        ),
        ProtocolFindingTemplate(
            check_id="LIN-SCHEDULE-TIMING",
            category="调度时序",
            severity=ReviewSeverity.WARNING,
            message="LIN 调度表应表达 slot 周期和响应超时。",
            recommendation="为每个 schedule entry 定义 slot_ms、response_timeout_ms 和错误处理路径。",
        ),
        ProtocolFindingTemplate(
            check_id="LIN-FRAME-ROLE",
            category="帧角色",
            severity=ReviewSeverity.INFO,
            message="LIN API 应区分主节点请求、从节点响应和诊断帧。",
            recommendation="使用 frame_role 或 frame_type 枚举表达方向和诊断用途。",
        ),
    ),
)

ETHERNET_PROFILE = ProtocolProfile(
    name="Automotive Ethernet",
    strong_keywords=(
        "automotive ethernet",
        "车载以太网",
        "100base-t1",
        "1000base-t1",
        "ether_type",
        "ethertype",
    ),
    weak_keywords=(
        "avb",
        "tsn",
        "vlan",
        "mac address",
    ),
    guidance=(
        "显式校验以太网帧长度、缓冲区边界和指针有效性。",
        "区分普通数据流与时间敏感流，明确优先级、VLAN 或 TSN 配置。",
        "对 MAC、以太网类型字段、VLAN 标签等关键字段做合法性校验。",
        "处理链路中断、丢帧、超时和队列溢出等状态。",
        "避免在高速收发路径中进行不可控动态内存分配。",
    ),
    review_points=(
        "帧长度和缓冲区边界校验明确。",
        "关键头字段在使用前已经验证。",
        "异常链路状态和收发失败得到处理。",
        "时间敏感流配置与普通流量处理逻辑分离。",
    ),
    finding_templates=(
        ProtocolFindingTemplate(
            check_id="ETH-FRAME-BOUNDS",
            category="帧边界",
            severity=ReviewSeverity.ERROR,
            message="车载以太网帧长度和缓冲区边界应在访问前校验。",
            recommendation="在接收和解析前显式校验 frame_length、buffer_length 和最小头长度。",
        ),
        ProtocolFindingTemplate(
            check_id="ETH-HEADER-VALIDATION",
            category="头字段校验",
            severity=ReviewSeverity.ERROR,
            message="MAC、以太网类型和 VLAN/TSN 关键字段应做合法性验证。",
            recommendation="在转发、过滤或解析前校验 destination MAC、ether_type 和 VLAN 标签范围。",
        ),
        ProtocolFindingTemplate(
            check_id="ETH-LINK-STATE",
            category="链路状态",
            severity=ReviewSeverity.WARNING,
            message="链路中断、超时、队列溢出等车载以太网异常状态应得到处理。",
            recommendation="为收发接口提供 link_down、timeout、queue_full 等明确返回路径。",
        ),
    ),
)

SOMEIP_PROFILE = ProtocolProfile(
    name="SOME/IP",
    strong_keywords=(
        "some/ip",
        "someip",
        "some_ip",
        "some/ip-sd",
        "rpc over ip",
        "sd message",
    ),
    weak_keywords=(
        "service discovery",
        "eventgroup",
        "event_group",
    ),
    negative_keywords=(
        "uds",
        "unified diagnostic services",
    ),
    guidance=(
        "解析 SOME/IP 报文前校验 message length、service id、method id 和 client/session 关联。",
        "显式校验 Request/Response/Notification/Event 等消息类型。",
        "区分 SOME/IP 与 SOME/IP-SD，处理服务发现消息和业务消息的边界。",
        "明确处理服务未注册、会话不匹配、超时和版本不兼容场景。",
    ),
    review_points=(
        "SOME/IP 长度字段和头部边界已验证。",
        "service/method/client/session 字段一致性得到检查。",
        "消息类型、接口版本、返回码逻辑清晰。",
        "服务发现与业务调用链路分离。",
    ),
    finding_templates=(
        ProtocolFindingTemplate(
            check_id="SOMEIP-LENGTH-BOUNDS",
            category="长度校验",
            severity=ReviewSeverity.ERROR,
            message="SOME/IP 报文长度和头部边界应在解析前校验。",
            recommendation="在访问 payload 前校验 SOME/IP 头长度、message length 和 buffer 长度一致性。",
        ),
        ProtocolFindingTemplate(
            check_id="SOMEIP-SESSION-CONSISTENCY",
            category="会话一致性",
            severity=ReviewSeverity.ERROR,
            message="SOME/IP 的 service id、method id、client id、session id 应保持一致性校验。",
            recommendation="在响应匹配和回调分发前验证 service/method/client/session 组合。",
        ),
        ProtocolFindingTemplate(
            check_id="SOMEIP-SD-SEPARATION",
            category="服务发现边界",
            severity=ReviewSeverity.WARNING,
            message="SOME/IP 服务发现消息和业务消息应采用清晰分离的处理逻辑。",
            recommendation="将 SOME/IP-SD 解析与业务 RPC 路径分离，避免混用状态机。",
        ),
    ),
)

UDS_PROFILE = ProtocolProfile(
    name="UDS",
    strong_keywords=(
        "uds",
        "unified diagnostic services",
        "诊断服务",
        "diagnostic session",
        "security access",
        "routinecontrol",
        "readdataidentifier",
        "writedataidentifier",
        "seed/key",
        "iso 14229",
    ),
    weak_keywords=(
        "sub-function",
        "sub_function",
        "subfunction",
        "sid",
    ),
    guidance=(
        "显式区分 UDS 服务 ID、子功能、肯定响应与否定响应。",
        "处理诊断会话切换、会话超时和安全访问状态。",
        "对种子/密钥、安全访问次数限制和错误锁定逻辑进行校验。",
        "在例程控制、读写 DID、擦写请求等敏感服务前做权限与状态检查。",
    ),
    review_points=(
        "服务 ID 与子功能解析逻辑清晰。",
        "诊断会话和安全访问状态机明确。",
        "否定响应码使用合理且覆盖异常场景。",
        "敏感服务前存在权限、状态和长度检查。",
    ),
    finding_templates=(
        ProtocolFindingTemplate(
            check_id="UDS-SERVICE-VALIDATION",
            category="服务解析",
            severity=ReviewSeverity.ERROR,
            message="UDS 服务 ID、子功能和长度应在处理前完成合法性校验。",
            recommendation="在执行服务前校验 SID、sub-function、payload length 与服务定义一致。",
        ),
        ProtocolFindingTemplate(
            check_id="UDS-SECURITY-ACCESS",
            category="安全访问",
            severity=ReviewSeverity.ERROR,
            message="UDS SecurityAccess 应包含种子/密钥校验、失败计数和锁定机制。",
            recommendation="为安全访问流程增加 seed/key 校验、失败计数和超限锁定处理。",
        ),
        ProtocolFindingTemplate(
            check_id="UDS-SESSION-STATE",
            category="会话状态",
            severity=ReviewSeverity.WARNING,
            message="UDS 诊断会话切换、会话超时和敏感服务权限边界应处理清晰。",
            recommendation="显式建模 default/extended/programming session，并在敏感服务前检查会话状态。",
        ),
    ),
)


class VehicleProtocolExpertAgent(Agent):
    """向共享工作流状态注入车载协议约束。"""

    def __init__(self, use_llm: bool = False, llm_config=None):
        super().__init__("Vehicle Protocol Expert", use_llm=use_llm, llm_config=llm_config)
        self._profiles = (
            CAN_PROFILE,
            LIN_PROFILE,
            ETHERNET_PROFILE,
            SOMEIP_PROFILE,
            UDS_PROFILE,
        )

    def process(self, state: State) -> State:
        protocols = self.detect_protocols(
            state.user_requirement,
            self._strip_expert_guidance(state.context),
        )
        if not protocols:
            self.log("未识别到车载协议关键词。")
            return state

        guidance_block = self._build_guidance_block(state, list(protocols))
        state.context = self._merge_context(state.context, guidance_block)
        self._merge_suggestions(state, self.iter_suggestions(protocols))
        self._merge_protocol_findings(state, protocols)

        protocol_names = ", ".join(profile.name for profile in protocols)
        self.log(f"已注入协议专家建议: {protocol_names}")
        return state

    def detect_protocols(self, *texts: str) -> List[ProtocolProfile]:
        """识别需求中涉及的车载协议。

        判定规则：
        1. 强判别词至少一个命中。
        2. 负向词中至少一个出现时直接抑制。
        3. 弱判别词不单独触发，只在强判别词已命中时纳入结果用于上下文增强。
        """

        haystack = "\n".join(text or "" for text in texts).lower()
        detected: List[ProtocolProfile] = []
        for profile in self._profiles:
            if profile.negative_keywords and any(
                neg in haystack for neg in profile.negative_keywords
            ):
                continue
            if any(self._keyword_in(haystack, kw) for kw in profile.strong_keywords):
                detected.append(profile)
        return detected

    @staticmethod
    def _keyword_in(haystack: str, keyword: str) -> bool:
        """对关键词做宽松匹配：包含分隔符变体（空格/下划线/连字符）即可。"""

        if keyword in haystack:
            return True
        normalized = keyword.replace("-", "").replace("_", "").replace(" ", "")
        normalized_haystack = haystack.replace("-", "").replace("_", "").replace(" ", "")
        return normalized in normalized_haystack

    def format_guidance(self, protocols: Iterable[ProtocolProfile]) -> str:
        lines = [CONTEXT_MARKER]
        for profile in protocols:
            lines.append(f"\n### {profile.name}")
            lines.append("生成约束：")
            lines.extend(f"- {item}" for item in profile.guidance)
            lines.append("审查清单：")
            lines.extend(f"- {item}" for item in profile.review_points)
            lines.append("结构化检查项：")
            lines.extend(
                f"- {template.check_id} [{template.severity.value}]: {template.message}"
                for template in profile.finding_templates
            )
        return "\n".join(lines).strip()

    def iter_suggestions(self, protocols: Iterable[ProtocolProfile]) -> Iterable[str]:
        for profile in protocols:
            for item in profile.guidance:
                yield f"{profile.name}: {item}"

    def iter_protocol_findings(
        self,
        protocols: Iterable[ProtocolProfile],
    ) -> Iterable[ProtocolFinding]:
        for profile in protocols:
            for template in profile.finding_templates:
                yield ProtocolFinding(
                    protocol=profile.name,
                    check_id=template.check_id,
                    category=template.category,
                    severity=template.severity,
                    message=template.message,
                    recommendation=template.recommendation,
                )

    def _build_guidance_block(self, state: State, protocols: List[ProtocolProfile]) -> str:
        llm_block = self._generate_guidance_with_llm(state, protocols)
        if llm_block:
            return llm_block
        return self.format_guidance(protocols)

    def _generate_guidance_with_llm(self, state: State, protocols: List[ProtocolProfile]) -> str:
        if not self.use_llm:
            return ""

        protocol_names = ", ".join(profile.name for profile in protocols)
        user_prompt = PROTOCOL_EXPERT_CONTEXT_TEMPLATE.format(
            requirement=state.user_requirement,
            context=(self._strip_expert_guidance(state.context) or "").strip() or "无",
        )
        messages = [
            {"role": "system", "content": PROTOCOL_EXPERT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"识别到的协议场景：{protocol_names}\n\n{user_prompt}",
            },
        ]

        try:
            response = self.llm_client.chat(messages, temperature=0.2)
        except Exception as exc:
            self.log(f"协议专家 LLM 调用失败，回退到本地模板: {exc}")
            return ""

        parsed, findings = self._parse_llm_guidance_response(response, protocols)
        if not parsed:
            self.log("协议专家 LLM 响应无法解析，回退到本地模板。")
            return ""

        for finding in findings:
            state.add_protocol_finding(finding)
            self.log(f"LLM 协议检查项已注入: {finding.check_id} [{finding.severity.value}]")
        return parsed

    @staticmethod
    def _coerce_severity(value) -> ReviewSeverity:
        """将 LLM 返回的 severity 字符串安全映射为枚举。"""

        if isinstance(value, ReviewSeverity):
            return value
        name = str(value or "info").strip().lower()
        mapping = {
            "info": ReviewSeverity.INFO,
            "warning": ReviewSeverity.WARNING,
            "error": ReviewSeverity.ERROR,
            "critical": ReviewSeverity.CRITICAL,
        }
        return mapping.get(name, ReviewSeverity.INFO)

    def _extract_json_text(self, text: str) -> str:
        fenced_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
        if fenced_match:
            return fenced_match.group(1).strip()

        json_match = re.search(r"\{[\s\S]*\}", text)
        if json_match:
            return json_match.group().strip()

        return ""

    def _protocol_payload(self, data: dict, profile_name: str):
        aliases = {
            "CAN": ("CAN", "can"),
            "LIN": ("LIN", "lin"),
            "Automotive Ethernet": (
                "Automotive Ethernet",
                "automotive ethernet",
                "automotive_ethernet",
                "vehicle_ethernet",
                "ethernet",
                "车载以太网",
            ),
            "SOME/IP": ("SOME/IP", "some/ip", "someip", "some_ip"),
            "UDS": ("UDS", "uds", "unified diagnostic services"),
        }

        for key in aliases.get(profile_name, (profile_name, profile_name.lower())):
            if key in data:
                return data[key]

        protocols_block = data.get("protocols")
        if isinstance(protocols_block, dict):
            for key in aliases.get(profile_name, (profile_name, profile_name.lower())):
                if key in protocols_block:
                    return protocols_block[key]

        return None

    def _parse_llm_guidance_response(
        self,
        response: str,
        protocols: List[ProtocolProfile],
    ) -> tuple[str, List[ProtocolFinding]]:
        """解析 LLM 的协议建议响应。

        返回 ``(context_block, findings)``：
        - ``context_block``：拼装后的人类可读 context 文本。
        - ``findings``：从 LLM structured_findings 解析得到的结构化检查项，
          供 ``state.add_protocol_finding`` 写入。
        """

        text = response.strip()
        if not text:
            return "", []

        if CONTEXT_MARKER in text:
            return text, []

        json_text = self._extract_json_text(text)
        if not json_text:
            return "", []

        try:
            data = json.loads(json_text)
        except json.JSONDecodeError:
            return "", []

        lines = [CONTEXT_MARKER]
        findings: List[ProtocolFinding] = []
        seen_check_ids: set[str] = set()
        for profile in protocols:
            profile_data = self._protocol_payload(data, profile.name)
            if not isinstance(profile_data, dict):
                continue

            generation_constraints = profile_data.get("generation_constraints", [])
            review_checklist = profile_data.get("review_checklist", [])
            structured_findings = profile_data.get("structured_findings", [])

            lines.append(f"\n### {profile.name}")
            lines.append("生成约束：")
            if isinstance(generation_constraints, list) and generation_constraints:
                lines.extend(f"- {item}" for item in generation_constraints)
            else:
                lines.extend(f"- {item}" for item in profile.guidance)

            lines.append("审查清单：")
            if isinstance(review_checklist, list) and review_checklist:
                lines.extend(f"- {item}" for item in review_checklist)
            else:
                lines.extend(f"- {item}" for item in profile.review_points)

            lines.append("结构化检查项：")
            if isinstance(structured_findings, list) and structured_findings:
                for raw in structured_findings:
                    if not isinstance(raw, dict):
                        continue
                    check_id = str(raw.get("check_id") or "").strip()
                    if not check_id:
                        continue
                    severity = self._coerce_severity(raw.get("severity"))
                    finding = ProtocolFinding(
                        protocol=profile.name,
                        check_id=check_id,
                        category=str(raw.get("category") or "LLM 协议检查项"),
                        severity=severity,
                        message=str(raw.get("message") or "").strip() or check_id,
                        recommendation=str(raw.get("recommendation") or "").strip(),
                        source="LLM Protocol Expert",
                    )
                    if check_id in seen_check_ids:
                        continue
                    seen_check_ids.add(check_id)
                    findings.append(finding)
                    lines.append(
                        f"- {finding.check_id} [{finding.severity.value}]: {finding.message}"
                    )
            else:
                lines.extend(
                    f"- {template.check_id} [{template.severity.value}]: {template.message}"
                    for template in profile.finding_templates
                )

        block = "\n".join(lines).strip() if len(lines) > 1 else ""
        return block, findings

    def _strip_expert_guidance(self, context: str) -> str:
        if CONTEXT_MARKER not in context:
            return context
        return context.split(CONTEXT_MARKER, 1)[0].rstrip()

    def _merge_context(self, current_context: str, guidance_block: str) -> str:
        if CONTEXT_MARKER in current_context:
            prefix = current_context.split(CONTEXT_MARKER, 1)[0].rstrip()
            return f"{prefix}\n\n{guidance_block}".strip()

        if current_context.strip():
            return f"{current_context.strip()}\n\n{guidance_block}"
        return guidance_block

    def _merge_suggestions(self, state: State, suggestions: Iterable[str]) -> None:
        existing = set(state.architect_suggestions)
        for suggestion in suggestions:
            if suggestion not in existing:
                state.architect_suggestions.append(suggestion)
                existing.add(suggestion)

    def _merge_protocol_findings(
        self,
        state: State,
        protocols: Iterable[ProtocolProfile],
    ) -> None:
        for finding in self.iter_protocol_findings(protocols):
            state.add_protocol_finding(finding)
