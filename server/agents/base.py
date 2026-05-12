"""
智能体基类
定义所有智能体的公共接口，集成 LLM 支持
"""
from abc import ABC, abstractmethod
from core.state import State


class Agent(ABC):
    """
    智能体抽象基类
    
    所有智能体（Coder, Safety Officer, Architect）都继承这个类
    """
    
    def __init__(self, name: str, use_llm: bool = True):
        self.name = name
        self.use_llm = use_llm
        self._llm_client = None
    
    @property
    def llm_client(self):
        """延迟加载 LLM 客户端"""
        if self._llm_client is None:
            from llm.client import create_llm_client
            self._llm_client = create_llm_client(use_mock=not self.use_llm)
        return self._llm_client
    
    @abstractmethod
    def process(self, state: State) -> State:
        """
        处理状态并返回更新后的状态
        
        Args:
            state: 当前工作流状态
            
        Returns:
            更新后的状态
        """
        pass
    
    def log(self, message: str):
        """打印日志"""
        print(f"[{self.name}] {message}")
