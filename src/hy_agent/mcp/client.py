"""MCPClient - 连接并调用一个 MCP server

职责：
- 惰性建连（stdio / sse），连接后保持会话
- 拉取 tools / resources / prompts 元数据（缓存）
- 调用远端工具、读取资源、获取提示词
"""
from contextlib import AsyncExitStack
from typing import Any, Dict, List, Optional

from ..core.logger import get_logger
from .config import MCPServerConfig

logger = get_logger(__name__)


class MCPClient:
    """封装对单个 MCP server 的连接、元数据与调用"""

    def __init__(self, config: MCPServerConfig):
        config.validate()
        self.config = config
        self._exit_stack: Optional[AsyncExitStack] = None
        self._session = None
        self._tools_cache: Optional[List[Any]] = None
        self._resources_cache: Optional[List[Any]] = None
        self._prompts_cache: Optional[List[Any]] = None

    # ---------------- 生命周期 ----------------

    @property
    def connected(self) -> bool:
        return self._session is not None

    async def connect(self) -> None:
        """惰性建连。已连接则复用。"""
        if self._session is not None:
            return

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.client.sse import sse_client

        stack = AsyncExitStack()
        try:
            if self.config.transport == "stdio":
                params = StdioServerParameters(
                    command=self.config.command,
                    args=self.config.args or [],
                    env=self.config.env,
                    cwd=self.config.cwd,
                )
                read, write = await stack.enter_async_context(stdio_client(params))
                logger.debug(f"MCPClient 已创建 stdio 传输: {self.config.command}")
            else:  # sse
                read, write = await stack.enter_async_context(
                    sse_client(self.config.url, headers=self.config.headers)
                )
                logger.debug(f"MCPClient 已创建 sse 传输: {self.config.url}")

            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._session = session
            self._exit_stack = stack
            logger.info(
                f"MCP server '{self.config.name}' 连接成功 "
                f"({self._server_info(session)})"
            )
        except Exception:
            await stack.aclose()
            self._session = None
            self._exit_stack = None
            raise

    @staticmethod
    def _server_info(session) -> str:
        try:
            info = session.server_info
            return f"name={getattr(info, 'name', '?')} version={getattr(info, 'version', '?')}"
        except Exception:
            return "info-unknown"

    async def close(self) -> None:
        """关闭连接与会话"""
        if self._exit_stack is not None:
            await self._exit_stack.aclose()
        self._exit_stack = None
        self._session = None
        self._tools_cache = None
        self._resources_cache = None
        self._prompts_cache = None
        logger.info(f"MCP server '{self.config.name}' 已关闭")

    # ---------------- 元数据（懒加载缓存） ----------------

    async def list_tools(self) -> List[Any]:
        """列出远端工具（mcp.types.Tool 列表），连接后缓存"""
        await self.connect()
        if self._tools_cache is None:
            result = await self._session.list_tools()
            self._tools_cache = list(result.tools or [])
        return self._tools_cache

    async def list_resources(self) -> List[Any]:
        """列出远端资源（mcp.types.Resource 列表），连接后缓存"""
        await self.connect()
        if self._resources_cache is None:
            result = await self._session.list_resources()
            self._resources_cache = list(result.resources or [])
        return self._resources_cache

    async def list_prompts(self) -> List[Any]:
        """列出远端提示词模板（mcp.types.Prompt 列表），连接后缓存"""
        await self.connect()
        if self._prompts_cache is None:
            result = await self._session.list_prompts()
            self._prompts_cache = list(result.prompts or [])
        return self._prompts_cache

    # ---------------- 调用 ----------------

    async def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """调用远端工具

        Returns:
            {"success": bool, "content": str, "is_error": bool, "struct": raw}
        """
        await self.connect()
        result = await self._session.call_tool(name, arguments or {})
        is_error = bool(getattr(result, "is_error", False))
        content = self._render_content(result.content)
        return {
            "success": not is_error,
            "is_error": is_error,
            "content": content,
        }

    async def read_resource(self, uri: str) -> str:
        """读取资源内容并渲染为文本"""
        await self.connect()
        result = await self._session.read_resource(uri)
        parts = []
        for item in result.contents or []:
            text = getattr(item, "text", None)
            if text is not None:
                parts.append(text)
            else:
                parts.append(str(getattr(item, "blob", "")))
        return "\n".join(parts)

    # ---------------- 渲染 ----------------

    @staticmethod
    def _render_content(content: List[Any]) -> str:
        """把 MCP 的内容块数组渲染为文本"""
        parts = []
        for block in content or []:
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
            elif hasattr(block, "model_dump"):
                parts.append(str(block.model_dump()))
        return "\n".join(parts)