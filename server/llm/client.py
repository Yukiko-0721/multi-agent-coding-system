"""
LLM 客户端接口
封装 OpenAI 风格的 API 调用
支持：OpenAI, DeepSeek, SiliconFlow 等兼容接口
"""
import os
from typing import Optional, List, Dict
from dataclasses import dataclass


@dataclass
class LLMConfig:
    """LLM 配置"""
    api_key: str
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4"
    temperature: float = 0.7
    max_tokens: int = 20000
    timeout: int = 120  # 增加超时时间到 120 秒


class LLMClient:
    """
    LLM 客户端
    
    支持的模型：
    - OpenAI: gpt-4, gpt-3.5-turbo
    - DeepSeek: deepseek-chat, deepseek-coder
    - SiliconFlow: deepseek-ai/DeepSeek-V2.5
    """
    
    def __init__(self, config: Optional[LLMConfig] = None):
        """
        初始化 LLM 客户端
        
        优先级：
        1. 传入的 config 参数
        2. 环境变量
        """
        if config:
            self.config = config
        else:
            self.config = self._load_from_env()
        
        self._client = None
    
    def _load_from_env(self) -> LLMConfig:
        """从环境变量加载配置"""
        api_key = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("LLM_MODEL", "gpt-4")
        
        if not api_key:
            raise ValueError("请设置环境变量 LLM_API_KEY")
        
        return LLMConfig(
            api_key=api_key,
            base_url=base_url,
            model=model
        )
    
    def _init_client(self):
        """延迟初始化客户端"""
        if self._client is None:
            try:
                from openai import OpenAI
                self._client = OpenAI(
                    api_key=self.config.api_key,
                    base_url=self.config.base_url,
                    timeout=self.config.timeout
                )
            except ImportError:
                raise ImportError("请安装 openai 库: pip install openai")
    
    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        """
        发送聊天请求
        
        Args:
            messages: 消息列表，格式: [{"role": "user", "content": "..."}]
            temperature: 温度参数（可选）
            max_tokens: 最大令牌数（可选）
            
        Returns:
            模型回复的文本
        """
        self._init_client()
        
        response = self._client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            temperature=temperature or self.config.temperature,
            max_tokens=max_tokens or self.config.max_tokens
        )
        
        return response.choices[0].message.content


def create_llm_client() -> LLMClient:
    """创建 LLM 客户端"""
    return LLMClient()
