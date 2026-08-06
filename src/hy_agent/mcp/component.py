"""MCPComponent - 把 MCP server 集合适配为通用 Component

任何 agent 只要在 ContextManager 里装配本组件：
- prepare(): 惰性连接所有绑定 server，拉取工具 schema（幂等，支持运行期新增 server）
- provide_tools(): 暴露全部远端工具（MCPTool 适配器，支持命名空间前缀）
- provide_context(): 注入资源/提示词清单（惰性，不拉内容，防 token 爆）
- teardown(): 关闭持有的连接（ContextManager.close() 自动触发）

用法:
    manager = MCPManager([...])
    agent = SimpleAgent(..., context=ContextManager([
        MCPComponent(manager),   # 装配全部 server
        # 或 MCPComponent(manager, servers=["db"]) 只装配部分
    ]))
"""
from typing import List, Optional

from ..context.providers import Provider
from ..core.logger import get_logger
from ..tools.base import Tool
from .adapter import MCPTool
from .client import MCPClient
from .manager import MCPManager

logger = get_logger(__name__)


class ResourceReadTool(Tool):
    """读取 MCP 资源内容（按需注入，防止全量塞进上下文）"""

    def __init__(self, client: MCPClient):
        super().__init__(
            name=f"mcp_read_resource_{client.config.name}",
            description=(
                f"读取 MCP server '{client.config.name}' 中某个资源的完整内容。"
                "资源清单见上下文中的资源列表，需要具体内容时调用。"
            ),
            parameters={
                "uri": {
                    "type": "string",
                    "description": "资源 URI（来自上下文资源清单）",
                    "required": True,
                }
            },
        )
        self._client = client

    async def execute(self, uri: str, **kwargs) -> str:
        try:
            return await self._client.read_resource(uri)
        except Exception as e:
            return f"[MCP 资源读取失败] {e}"


class MCPComponent(Provider):
    """MCP 系统组件：注入资源/提示词清单 + 提供远端工具

    Args:
        manager: 共享的 MCPManager（连接池，无状态可共享）
        servers: 只装配其中哪些 server（None = 全部）
        tool_prefix: 工具名命名空间前缀。None = 自动加 "<server>_"，"" = 不加前缀
    """

    def __init__(
        self,
        manager: MCPManager,
        servers: Optional[List[str]] = None,
        tool_prefix: Optional[str] = None,
    ):
        self.manager = manager
        self._server_names: Optional[set] = set(servers) if servers else None
        self.tool_prefix = tool_prefix
        self._prepared_servers: set = set()
        self._tools: List[Tool] = []
        self._resource_catalog: List[str] = []
        self._prompt_catalog: List[str] = []

    # ---------------- Component 协议 ----------------

    async def prepare(self) -> None:
        """惰性连接并拉取元数据。

        幂等：已 prepared 的 server 跳过；运行期新增的 server 会在下次 prepare 被拾取。
        连接失败只记录日志，不置整体状态，下次调用可重试。
        """
        for client in self._selected_clients():
            name = client.config.name
            if name in self._prepared_servers:
                continue
            try:
                await client.connect()
                await self._register_server_tools(client)
                self._prepared_servers.add(name)
            except Exception as e:
                logger.error(f"MCP server '{name}' 初始化失败: {type(e).__name__}: {e}")
                import traceback
                logger.error(traceback.format_exc())

        logger.debug(
            f"MCPComponent 当前: 工具 {len(self._tools)} 个, "
            f"资源 {len(self._resource_catalog)} 条, 提示词 {len(self._prompt_catalog)} 条"
        )

    async def teardown(self) -> None:
        """收尾：关闭本组件装配的 server 连接（按连接顺序逆序，规避 anyio 跨任务异常）"""
        for client in reversed(self._selected_clients()):
            try:
                if client.connected:
                    await client.close()
            except Exception as e:
                logger.error(f"MCP server '{client.config.name}' 关闭失败: {e}")
        self._prepared_servers.clear()
        self._tools.clear()
        self._resource_catalog.clear()
        self._prompt_catalog.clear()

    def provide_system_prompt(self) -> str:
        return ""

    def provide_context(self) -> str:
        """注入 MCP 资源/提示词清单（不放全文）

        取决于 prepare() 已执行；框架保证 agent 运行路径先 prepare 后构建。
        未 prepare 时返回空字符串，不抛错。
        """
        parts = []
        if self._resource_catalog:
            lines = ["## 可用的 MCP 资源(URI)，需要完整内容时用 mcp_read_resource_* 工具读取:"]
            lines.extend(self._resource_catalog)
            parts.append("\n".join(lines))
        if self._prompt_catalog:
            lines = ["## 可用的 MCP 提示词模板:"]
            lines.extend(self._prompt_catalog)
            parts.append("\n".join(lines))
        return "\n\n".join(parts)

    def provide_tools(self) -> List[Tool]:
        return self._tools

    # ---------------- 内部 ----------------

    def _selected_clients(self) -> List[MCPClient]:
        all_clients = self.manager.all_clients()
        if self._server_names is None:
            return all_clients
        return [c for c in all_clients if c.config.name in self._server_names]

    def _prefix_for(self, client: MCPClient) -> str:
        if self.tool_prefix is None:
            return f"{client.config.name}_"
        return self.tool_prefix

    async def _register_server_tools(self, client: MCPClient) -> None:
        prefix = self._prefix_for(client)
        for mcp_tool in await client.list_tools():
            self._tools.append(
                MCPTool(
                    client=client,
                    remote_name=mcp_tool.name,
                    description=mcp_tool.description or "",
                    schema=mcp_tool.input_schema,
                    name_prefix=prefix,
                )
            )
        # 资源读取工具（有资源才注册）
        resources = await client.list_resources()
        if resources:
            self._tools.append(ResourceReadTool(client))
            self._resource_catalog.extend(
                f"- {r.uri}: {getattr(r, 'name', '') or ''} "
                f"{getattr(r, 'description', '') or ''}".strip()
                for r in resources
            )
        self._prompt_catalog.extend(
            f"- {p.name}: {getattr(p, 'description', '') or ''}".strip()
            for p in await client.list_prompts()
        )

    def list_tools(self) -> List[str]:
        """已暴露的工具名（含命名空间前缀）"""
        return [t.name for t in self._tools]