"""
智能体基类。
定义所有智能体的公共接口，并统一管理 LLM 客户端。
"""
from abc import ABC, abstractmethod

from core.state import State
from llm.client import LLMConfig


class Agent(ABC):
    """
    智能体抽象基类。

    所有智能体都继承自该类。
    """

    def __init__(self, name: str, use_llm: bool = True, llm_config: LLMConfig | None = None):
        self.name = name
        self.use_llm = use_llm
        self.llm_config = llm_config
        self._llm_client = None

    @property
    def llm_client(self):
        """延迟创建 LLM 客户端。"""
        if self._llm_client is None:
            from llm.client import create_llm_client

            self._llm_client = create_llm_client(
                use_mock=not self.use_llm,
                config=self.llm_config,
            )
        return self._llm_client

    @abstractmethod
    def process(self, state: State) -> State:
        """处理状态并返回更新后的状态。"""

    def log(self, message: str):
        """打印统一格式的日志。"""
        print(f"[{self.name}] {message}")
