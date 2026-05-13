"""CAN/LIN 协议专家智能体。

在 Coder 生成或修复代码之前，本智能体会把 CAN/LIN 协议约束注入到
工作流状态中。这里保持确定性实现，确保 Mock 模式下也能稳定工作。
"""
from dataclasses import dataclass
from typing import Iterable, List

from agents.base import Agent
from core.state import State


CONTEXT_MARKER = "## CAN/LIN 协议专家建议"


@dataclass(frozen=True)
class ProtocolProfile:
    """单个车载通信协议的静态指导信息。"""

    name: str
    keywords: tuple[str, ...]
    guidance: tuple[str, ...]
    review_points: tuple[str, ...]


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
        "读写帧字段前必须校验消息指针。",
        "根据标准帧 11 位或扩展帧 29 位约束校验仲裁 ID 范围。",
        "复制 payload 前必须校验 DLC 和数据长度。",
        "为经典 CAN 和 CAN FD 的最大 payload 长度定义显式常量。",
        "信号打包和解包时必须明确大小端。",
        "为非法输入、驱动失败、超时、bus-off 等状态暴露清晰返回码。",
        "安全关键的发送、接收、打包、解包路径禁止动态内存分配。",
    ),
    review_points=(
        "访问 payload 前存在指针校验。",
        "DLC 边界与所选 CAN 帧类型匹配。",
        "驱动返回值、bus-off 和错误状态得到处理。",
        "协议路径中不使用 malloc/free 或无界循环。",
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
        "访问 payload 字节前必须校验帧指针和数据长度。",
        "计算并校验 protected identifier 的奇偶校验位。",
        "根据帧类型明确选择 classic checksum 或 enhanced checksum。",
        "清晰表达 schedule table 时序、slot timeout 和 response timeout。",
        "API 中区分主节点请求、从节点响应和诊断帧。",
        "为 checksum、timeout、parity、bus error 等情况暴露清晰返回码。",
        "LIN 编码、解码、调度和诊断路径禁止动态内存分配。",
    ),
    review_points=(
        "PID 奇偶校验计算与校验逻辑清晰可见。",
        "checksum 模式明确且被校验。",
        "调度时序和超时处理被明确表达。",
        "不依赖动态内存或隐藏的全局协议状态。",
    ),
)


class CanLinProtocolExpertAgent(Agent):
    """向共享工作流状态注入 CAN/LIN 协议约束。"""

    def __init__(self, use_llm: bool = False):
        super().__init__("CAN/LIN Protocol Expert", use_llm=use_llm)
        self._profiles = (CAN_PROFILE, LIN_PROFILE)

    def process(self, state: State) -> State:
        protocols = self.detect_protocols(state.user_requirement, state.context)
        if not protocols:
            self.log("未识别到 CAN/LIN 协议关键词。")
            return state

        guidance_block = self.format_guidance(protocols)
        state.context = self._merge_context(state.context, guidance_block)
        self._merge_suggestions(state, self.iter_suggestions(protocols))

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
            lines.append("生成约束:")
            lines.extend(f"- {item}" for item in profile.guidance)
            lines.append("审查清单:")
            lines.extend(f"- {item}" for item in profile.review_points)
        return "\n".join(lines).strip()

    def iter_suggestions(self, protocols: Iterable[ProtocolProfile]) -> Iterable[str]:
        for profile in protocols:
            for item in profile.guidance:
                yield f"{profile.name}: {item}"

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
