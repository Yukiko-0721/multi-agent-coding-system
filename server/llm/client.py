"""兼容 OpenAI 接口的 LLM 客户端与本地 Mock 实现。"""
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol


class ChatClient(Protocol):
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        ...


@dataclass
class LLMConfig:
    """LLM 连接配置。"""

    api_key: str
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4"
    temperature: float = 0.7
    max_tokens: int = 20000
    timeout: int = 120


class LLMClient:
    """基于 OpenAI SDK 的兼容式客户端。"""

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or self._load_from_env()
        self._client = None

    def _load_from_env(self) -> LLMConfig:
        api_key = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("LLM_MODEL", "gpt-4")

        if not api_key:
            raise ValueError("Please set LLM_API_KEY or OPENAI_API_KEY.")

        return LLMConfig(api_key=api_key, base_url=base_url, model=model)

    def _init_client(self):
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise ImportError("Please install the openai package: pip install openai") from exc

            self._client = OpenAI(
                api_key=self.config.api_key,
                base_url=self.config.base_url,
                timeout=self.config.timeout,
            )

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        self._init_client()

        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            temperature=temperature if temperature is not None else self.config.temperature,
            max_tokens=max_tokens or self.config.max_tokens,
            stream=True,
        )

        chunks: list[str] = []
        reasoning_chunks: list[str] = []

        for chunk in response:
            choices = getattr(chunk, "choices", None)
            if not choices:
                continue

            delta = choices[0].delta
            content = getattr(delta, "content", None)
            reasoning_content = getattr(delta, "reasoning_content", None)

            if content:
                chunks.append(content)
            if reasoning_content:
                reasoning_chunks.append(reasoning_content)

        content_text = "".join(chunks).strip()
        reasoning_text = "".join(reasoning_chunks).strip()

        if content_text:
            return content_text
        if reasoning_text:
            return reasoning_text
        return ""


class MockLLMClient:
    """供测试和离线开发使用的确定性本地客户端。"""

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        prompt = "\n".join(message.get("content", "") for message in messages)
        prompt_lower = prompt.lower()

        if "你是一名车载通信协议专家" in prompt or "识别到的协议场景" in prompt:
            return """
{
  "CAN": {
    "generation_constraints": [
      "读写帧字段前先校验消息指针。",
      "显式区分标准帧和扩展帧，并校验仲裁 ID 范围。",
      "访问数据前校验 payload 长度或 DLC。"
    ],
    "review_checklist": [
      "指针校验存在且位置靠前。",
      "DLC 边界与帧类型一致。",
      "错误状态和返回码定义清楚。"
    ],
    "structured_findings": [
      {
        "check_id": "CAN-DLC-BOUNDS",
        "severity": "error",
        "message": "CAN/CAN FD 的 DLC 和 payload 长度应在使用前校验。"
      }
    ]
  },
  "LIN": {
    "generation_constraints": [
      "计算并校验 protected identifier 的奇偶校验位。",
      "显式选择 classic 或 enhanced checksum 模式。"
    ],
    "review_checklist": [
      "PID 奇偶校验逻辑清晰可见。",
      "checksum 模式明确且经过校验。"
    ],
    "structured_findings": [
      {
        "check_id": "LIN-SCHEDULE-TIMING",
        "severity": "warning",
        "message": "LIN 调度表应表达 slot 周期和响应超时。"
      }
    ]
  },
  "Automotive Ethernet": {
    "generation_constraints": [
      "显式校验以太网帧长度、缓冲区边界和指针有效性。",
      "区分普通数据流与时间敏感流，明确优先级、VLAN 或 TSN 配置。"
    ],
    "review_checklist": [
      "帧长度和缓冲区边界校验明确。",
      "关键头字段在使用前已经验证。"
    ],
    "structured_findings": [
      {
        "check_id": "ETH-FRAME-BOUNDS",
        "severity": "error",
        "message": "车载以太网帧长度和缓冲区边界应在访问前校验。"
      }
    ]
  },
  "SOME/IP": {
    "generation_constraints": [
      "解析 SOME/IP 报文前校验 message length、service id、method id 和 client/session 关联。",
      "显式校验 Request/Response/Notification/Event 等消息类型。"
    ],
    "review_checklist": [
      "SOME/IP 长度字段和头部边界已验证。",
      "service/method/client/session 字段一致性得到检查。"
    ],
    "structured_findings": [
      {
        "check_id": "SOMEIP-LENGTH-BOUNDS",
        "severity": "error",
        "message": "SOME/IP 报文长度和头部边界应在解析前校验。"
      }
    ]
  },
  "UDS": {
    "generation_constraints": [
      "显式区分 UDS 服务 ID、子功能、肯定响应与否定响应。",
      "处理诊断会话切换、会话超时和安全访问状态。"
    ],
    "review_checklist": [
      "服务 ID 与子功能解析逻辑清晰。",
      "诊断会话和安全访问状态机明确。"
    ],
    "structured_findings": [
      {
        "check_id": "UDS-SERVICE-VALIDATION",
        "severity": "error",
        "message": "UDS 服务 ID、子功能和长度应在处理前完成合法性校验。"
      }
    ]
  }
}
""".strip()

        if '"issues"' in prompt or "issues" in prompt_lower:
            return '{"issues": [], "summary": "Mock 审查通过。"}'

        if (
            '"decision"' in prompt
            or "最终决策" in prompt
            or "架构裁决" in prompt
            or "决策规则" in prompt
        ):
            return (
                '{"decision": "APPROVE", '
                '"reason": "Mock 审查未发现阻塞问题。", '
                '"assessment": {"requirement_status": "met", "blocking_issues": false, "should_continue": false}, '
                '"suggestions": []}'
            )

        if "python" in prompt_lower or "pydantic" in prompt_lower:
            return '''```python
from pydantic import BaseModel, Field


class UserData(BaseModel):
    """Simple validated user data model."""

    name: str = Field(..., min_length=1, max_length=64)
    email: str = Field(..., min_length=3, max_length=254)
    age: int = Field(..., ge=0, le=150)
```'''

        if "java" in prompt_lower:
            return '''```java
public final class GeneratedResult {
    private final String value;

    public GeneratedResult(final String value) {
        if (value == null) {
            throw new IllegalArgumentException("value must not be null");
        }
        this.value = value;
    }

    public String getValue() {
        return value;
    }
}
```'''

        if "cpp" in prompt_lower or "c++" in prompt_lower:
            return '''```cpp
#include <cstdint>
#include <optional>

std::optional<std::uint32_t> add_checked(
    const std::uint32_t left,
    const std::uint32_t right)
{
    constexpr std::uint32_t kMax = 0xFFFFFFFFU;
    if (left > (kMax - right)) {
        return std::nullopt;
    }
    return left + right;
}
```'''

        return '''```c
#include <stdint.h>
#include <stdbool.h>

#define CAN_MAX_CLASSIC_DLC ((uint8_t)8U)
#define CAN_STANDARD_ID_MAX ((uint32_t)0x7FFU)
#define CAN_EXTENDED_ID_MAX ((uint32_t)0x1FFFFFFFU)

typedef enum
{
    CAN_FRAME_STANDARD = 0,
    CAN_FRAME_EXTENDED = 1
} can_frame_type_t;

typedef struct
{
    can_frame_type_t frame_type;
    uint32_t arbitration_id;
    uint8_t data[CAN_MAX_CLASSIC_DLC];
    uint8_t length;
} can_message_t;

static bool can_is_valid_id(const can_frame_type_t frame_type, const uint32_t arbitration_id)
{
    if (frame_type == CAN_FRAME_STANDARD) {
        return arbitration_id <= CAN_STANDARD_ID_MAX;
    }

    if (frame_type == CAN_FRAME_EXTENDED) {
        return arbitration_id <= CAN_EXTENDED_ID_MAX;
    }

    return false;
}

bool can_prepare_message(can_message_t * const message,
                         const can_frame_type_t frame_type,
                         const uint32_t arbitration_id,
                         const uint8_t * const data,
                         const uint8_t length)
{
    uint8_t index;

    if ((message == 0) ||
        (data == 0) ||
        (length > CAN_MAX_CLASSIC_DLC) ||
        (!can_is_valid_id(frame_type, arbitration_id))) {
        return false;
    }

    message->frame_type = frame_type;
    message->arbitration_id = arbitration_id;
    message->length = length;

    for (index = 0U; index < length; index++) {
        message->data[index] = data[index];
    }

    return true;
}
```'''


def create_llm_client(
    use_mock: bool = False,
    config: Optional[LLMConfig] = None,
) -> ChatClient:
    """创建真实或 Mock 的 LLM 客户端。"""

    if use_mock:
        return MockLLMClient()
    return LLMClient(config=config)
