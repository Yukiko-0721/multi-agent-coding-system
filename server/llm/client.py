"""OpenAI-compatible LLM client with an offline mock implementation."""
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol


class ChatClient(Protocol):
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        ...


@dataclass
class LLMConfig:
    """LLM connection settings."""

    api_key: str
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4"
    temperature: float = 0.7
    max_tokens: int = 20000
    timeout: int = 120


class LLMClient:
    """OpenAI-compatible chat client."""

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
                timeout=self.config.timeout
            )

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        self._init_client()

        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            temperature=temperature if temperature is not None else self.config.temperature,
            max_tokens=max_tokens or self.config.max_tokens
        )

        return response.choices[0].message.content or ""


class MockLLMClient:
    """Deterministic local client used by tests and offline development."""

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        prompt = "\n".join(message.get("content", "") for message in messages)
        prompt_lower = prompt.lower()

        if '"issues"' in prompt or "issues" in prompt_lower:
            return '{"issues": [], "summary": "Mock 审查通过。"}'

        if '"decision"' in prompt or "approve|reject|abandon" in prompt_lower:
            return (
                '{"decision": "APPROVE", '
                '"reason": "Mock 审查未发现阻塞问题。", '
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

    return arbitration_id <= CAN_EXTENDED_ID_MAX;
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


def create_llm_client(use_mock: bool = False) -> ChatClient:
    """Create a real or mock LLM client."""

    if use_mock:
        return MockLLMClient()
    return LLMClient()
