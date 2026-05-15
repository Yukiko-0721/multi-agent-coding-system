"""CAN/LIN 协议专家：向工作流状态注入领域约束和检查项。"""
from dataclasses import dataclass
from typing import Iterable, List

from agents.base import Agent
from core.state import ProtocolFinding, ReviewSeverity, State


CONTEXT_MARKER = "## CAN/LIN 协议专家建议"


@dataclass(frozen=True)
class ProtocolProfile:
    """单个车载通信协议的静态指导信息。"""

    name: str
    keywords: tuple[str, ...]
    guidance: tuple[str, ...]
    review_points: tuple[str, ...]
    finding_templates: tuple["ProtocolFindingTemplate", ...]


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
    keywords=(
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
    keywords=(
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


class CanLinProtocolExpertAgent(Agent):
    """向共享工作流状态注入 CAN/LIN 协议约束。"""

    def __init__(self, use_llm: bool = False):
        super().__init__("CAN/LIN Protocol Expert", use_llm=use_llm)
        self._profiles = (CAN_PROFILE, LIN_PROFILE)

    def process(self, state: State) -> State:
        protocols = self.detect_protocols(
            state.user_requirement,
            self._strip_expert_guidance(state.context),
        )
        if not protocols:
            self.log("未识别到 CAN/LIN 协议关键词。")
            return state

        guidance_block = self.format_guidance(protocols)
        state.context = self._merge_context(state.context, guidance_block)
        self._merge_suggestions(state, self.iter_suggestions(protocols))
        self._merge_protocol_findings(state, protocols)

        protocol_names = ", ".join(profile.name for profile in protocols)
        self.log(f"已注入协议专家建议: {protocol_names}")
        return state

    def detect_protocols(self, *texts: str) -> List[ProtocolProfile]:
        haystack = "\n".join(text or "" for text in texts).lower()
        return [
            profile
            for profile in self._profiles
            if any(keyword in haystack for keyword in profile.keywords)
        ]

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
