# V-Pilot 生成的代码
# 会话 ID: 20251204_162427
# 生成时间: 2025-12-04 16:29:53
# 需求: 写一个异步的 HTTP 客户端封装
# 状态: finished
# 迭代次数: 3

import logging
import aiohttp
import asyncio
from typing import Dict, Optional, Tuple, Union, Any, cast, AsyncContextManager
from aiohttp import ClientSession, ClientResponse, ClientError
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

class AsyncHttpClient:
    """异步HTTP客户端封装，遵循安全编码规范"""
    
    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout: float = 15.0,
        headers: Optional[Dict[str, str]] = None,
        raise_for_status: bool = True
    ) -> None:
        """
        初始化HTTP客户端
        
        :param base_url: 基础URL（末尾不带斜杠），如 'https://api.example.com'
        :param timeout: 请求超时时间（秒）
        :param headers: 全局请求头
        :param raise_for_status: 是否在非2xx响应时抛出异常
        """
        self._base_url = base_url.rstrip('/') if base_url else None
        self._timeout = timeout
        self._headers = headers or {}
        self._raise_for_status = raise_for_status
        self._session: Optional[ClientSession] = None

    async def __aenter__(self) -> AsyncContextManager:
        """创建并返回客户端实例，自动管理session生命周期"""
        self._session = ClientSession(
            base_url=self._base_url,
            timeout=aiohttp.ClientTimeout(total=self._timeout),
            headers=self._headers
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """关闭session资源"""
        if self._session:
            await self._session.close()
            self._session = None

    async def _request(
        self,
        method: str,
        url: str,
        params: Optional[Dict] = None,
        data: Optional[Union[Dict, str]] = None,
        json: Optional[Dict] = None,
        **kwargs
    ) -> ClientResponse:
        """
        执行HTTP请求的核心方法（内部使用）
        
        :param method: HTTP方法（GET/POST等）
        :param url: 相对路径或完整URL
        :param params: 查询参数
        :param data: 表单数据
        :param json: JSON数据
        :param kwargs: 其他请求参数
        :return: ClientResponse对象
        """
        # 验证参数类型
        if not isinstance(method, str) or not method.isalpha():
            raise ValueError("Invalid HTTP method")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL cannot be empty")
        
        full_url = url
        if self._base_url and not url.startswith(('http://', 'https://')):
            full_url = f"{self._base_url}/{url.lstrip('/')}"
        
        # 处理URL路径：移除查询参数以避免泄露敏感信息
        parsed_url = urlparse(full_url)
        safe_url = parsed_url.path

        # 记录请求信息（脱敏处理）
        logger.info(
            "Request: %s %s | Params: [REDACTED] | JSON: [REDACTED]",
            method.upper(),
            safe_url
        )
        
        # 执行请求
        try:
            async with self._session.request(
                method,
                full_url,
                params=params,
                data=data,
                json=json,
                **kwargs
            ) as response:
                # 自动处理状态码
                if self._raise_for_status and not 200 <= response.status < 300:
                    raise aiohttp.ClientResponseError(
                        response.request_info,
                        response.history,
                        status=response.status,
                        message=response.reason,
                        headers=response.headers
                    )
                return response
        except ClientError as e:
            logger.error("Network error: %s", e)
            raise
        except Exception as e:
            logger.exception("Unexpected error in HTTP request")
            raise ConnectionError("Unexpected error during request") from e

    async def get(
        self,
        url: str,
        params: Optional[Dict] = None,
        **kwargs
    ) -> ClientResponse:
        """执行GET请求"""
        return await self._request("GET", url, params=params, **kwargs)

    async def post(
        self,
        url: str,
        data: Optional[Union[Dict, str]] = None,
        json: Optional[Dict] = None,
        **kwargs
    ) -> ClientResponse:
        """执行POST请求"""
        return await self._request("POST", url, data=data, json=json, **kwargs)

    async def put(
        self,
        url: str,
        data: Optional[Union[Dict, str]] = None,
        json: Optional[Dict] = None,
        **kwargs
    ) -> ClientResponse:
        """执行PUT请求"""
        return await self._request("PUT", url, data=data, json=json, **kwargs)

    async def delete(
        self,
        url: str,
        **kwargs
    ) -> ClientResponse:
        """执行DELETE请求"""
        return await self._request("DELETE", url, **kwargs)

    async def patch(
        self,
        url: str,
        data: Optional[Union[Dict, str]] = None,
        json: Optional[Dict] = None,
        **kwargs
    ) -> ClientResponse:
        """执行PATCH请求"""
        return await self._request("PATCH", url, data=data, json=json, **kwargs)