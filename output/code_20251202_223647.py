# V-Pilot 生成的代码
# 会话 ID: 20251202_223647
# 生成时间: 2025-12-02 22:54:25
# 需求: 写一个异步的 HTTP 客户端封装
# 状态: failed
# 迭代次数: 5

import logging
import aiohttp
from typing import Any, Dict, Optional, Union, List
from aiohttp import ClientSession, ClientResponseError, ClientError
from urllib.parse import urlparse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class HTTPError(Exception):
    """Custom exception for HTTP request failures."""
    
    def __init__(self, message: str, status_code: int, response_text: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text

class AsyncHttpClient:
    """Asynchronous HTTP client with request validation and error handling."""
    
    DEFAULT_REQUEST_TIMEOUT = 10.0
    MAX_CONNECTIONS_PER_HOST = 100

    def __init__(
        self,
        base_url: str,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        verify_ssl: bool = True,
        proxy: Optional[str] = None
    ) -> None:
        """
        Initialize the HTTP client with configuration parameters.
        
        Args:
            base_url: Base URL for all requests
            timeout: Request timeout in seconds (default: 10.0)
            verify_ssl: Whether to verify SSL certificates (default: True)
            proxy: HTTP proxy URL (e.g., "http://proxy:8080")
        """
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.verify_ssl = verify_ssl
        self.proxy = proxy
        self.session: Optional[ClientSession] = None

    async def __aenter__(self) -> "AsyncHttpClient":
        """Enter the context manager and initialize the client session."""
        connector = aiohttp.TCPConnector(
            verify_ssl=self.verify_ssl,
            limit_per_host=self.MAX_CONNECTIONS_PER_HOST,
            force_close=True
        )
        self.session = aiohttp.ClientSession(
            base_url=self.base_url,
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=self.timeout),
            trust_env=True,
            raise_for_status=False
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit the context manager and close the session."""
        if self.session:
            await self.session.close()
            self.session = None

    async def _request(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, str]] = None,
        data: Optional[Union[Dict[str, Any], bytes]] = None,
        json: Optional[Dict] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """
        Execute the HTTP request with validation and error handling.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            url: Request URL path
            params: Query parameters
            data: Form data (Dictionary or bytes)
            json: JSON payload
            headers: Additional headers
        
        Returns:
            Parsed JSON response
            
        Raises:
            HTTPError: When HTTP response indicates an error
            ValueError: Invalid method or parameters
        """
        if not method.strip().upper() in ["GET", "POST", "PUT", "DELETE", "PATCH"]:
            raise ValueError(f"Invalid HTTP method: {method}")
        
        # URL validation - check path and query for path traversal sequences
        parsed = urlparse(url)
        if '..' in parsed.path or '..' in parsed.query:
            raise ValueError("URL cannot contain path traversal sequence")
        
        # Ensure URL starts with '/'
        url = url.strip()
        if not url.startswith('/'):
            url = '/' + url

        # Prepare headers
        headers = headers or {}
        headers.setdefault("Accept", "application/json")
        headers.setdefault("Content-Type", "application/json")
        
        # Execute request
        try:
            async with self.session.request(
                method=method,
                url=url,
                params=params,
                data=data,
                json=json,
                headers=headers
            ) as response:
                # Handle non-2xx responses
                if response.status >= 400:
                    error_detail = await response.text()
                    logger.error(
                        "HTTP request failed: %s %s | Status: %s | Body: %s",
                        method, url, response.status, error_detail[:200] + "..." if len(error_detail) > 200 else error_detail,
                        exc_info=True
                    )
                    raise HTTPError(
                        f"HTTP {response.status}: {response.reason}",
                        response.status,
                        error_detail
                    )
                
                # Parse response
                content_type = response.headers.get("Content-Type", "")
                if "application/json" in content_type:
                    return await response.json()
                
                # Handle non-JSON responses
                response_text = await response.text()
                logger.warning("Received non-JSON response: %s", content_type)
                return {"text": response_text}
                
        except ClientResponseError as e:
            logger.error("HTTP response error: %s", e, exc_info=True)
            raise HTTPError(f"HTTP error: {e}", e.status, e.message)
        except ClientError as e:
            logger.error("Network error: %s", e, exc_info=True)
            raise HTTPError(f"Network error: {e}", 500)
        except Exception as e:
            logger.exception("Unexpected error during HTTP request", exc_info=True)
            raise HTTPError(f"Unexpected error: {e}", 500)

    async def get(
        self,
        url: str,
        params: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """Execute a GET request."""
        return await self._request("GET", url, params=params, headers=headers)

    async def post(
        self,
        url: str,
        data: Optional[Union[Dict[str, Any], bytes]] = None,
        json: Optional[Dict] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """Execute a POST request."""
        return await self._request("POST", url, data=data, json=json, headers=headers)

    async def put(
        self,
        url: str,
        data: Optional[Union[Dict[str, Any], bytes]] = None,
        json: Optional[Dict] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """Execute a PUT request."""
        return await self._request("PUT", url, data=data, json=json, headers=headers)

    async def delete(
        self,
        url: str,
        params: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """Execute a DELETE request."""
        return await self._request("DELETE", url, params=params, headers=headers)

    async def patch(
        self,
        url: str,
        data: Optional[Union[Dict[str, Any], bytes]] = None,
        json: Optional[Dict] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> dict:
        """Execute a PATCH request."""
        return await self._request("PATCH", url, data=data, json=json, headers=headers)