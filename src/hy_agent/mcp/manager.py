"""MCPManager - 管理多个 MCP server 连接（类似 SkillManager）

只负责维护 client 实例列表，无会话状态，可全局共享。
MCPComponent 从中选取需要的 server 装配进某个 agent。
"""
from typing import Dict, List, Optional

from ..core.logger import get_logger
from .client import MCPClient
from .config import MCPServerConfig

logger = get_logger(__name__)


class MCPManager:
    """MCP server 连接池管理器"""

    def __init__(self, configs: Optional[List[MCPServerConfig]] = None):
        self._clients: Dict[str, MCPClient] = {}
        for cfg in configs or []:
            self.add_server(cfg)

    def add_server(self, config: MCPServerConfig) -> MCPClient:
        """注册一个 server（同名会覆盖，旧连接延迟关闭）"""
        config.validate()
        old = self._clients.get(config.name)
        client = MCPClient(config)
        self._clients[config.name] = client
        if old is not None and old.connected:
            import asyncio
            try:
                # 同名覆盖时尽量关闭旧连接；事件循环若在运行则调度，否则直接补关
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self._silent_close(old))
                else:
                    loop.run_until_complete(self._silent_close(old))
            except RuntimeError:
                pass
        logger.info(f"MCP server '{config.name}' 已注册 ({config.transport})")
        return client

    @staticmethod
    async def _silent_close(client: MCPClient) -> None:
        try:
            await client.close()
        except Exception:
            pass

    def get_client(self, name: str) -> Optional[MCPClient]:
        return self._clients.get(name)

    def list_servers(self) -> List[str]:
        return list(self._clients.keys())

    def all_clients(self) -> List[MCPClient]:
        return list(self._clients.values())

    def remove_server(self, name: str) -> bool:
        """移除一个 server（仅从池中摘除，不会同步关闭连接）"""
        if name in self._clients:
            del self._clients[name]
            return True
        return False

    async def remove_server_async(self, name: str) -> bool:
        """异步移除并关闭一个 server 的连接"""
        client = self._clients.pop(name, None)
        if client:
            if client.connected:
                await client.close()
            return True
        return False

    async def close_all(self) -> None:
        """关闭全部连接（进程退出时调用）

        注意：并发 stdio 会话须按连接顺序逆序关闭（LIFO），
        否则 anyio 会报 cancel scope 跨任务异常。
        """
        clients = list(self._clients.values())
        for client in reversed(clients):
            try:
                await client.close()
            except Exception as e:
                logger.warning(f"MCP server '{client.config.name}' 关闭异常: {e}")
        self._clients.clear()