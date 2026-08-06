"""MCP 服务器连接配置

统一描述一个 MCP server 的连接方式（stdio 或 sse/http），
MCPManager 据此创建 MCPClient。
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class MCPServerConfig:
    """一个 MCP server 的连接配置

    transport="stdio": 本地进程，command + args + env + cwd
    transport="sse":   远程 URL，url + headers
    """
    name: str
    transport: str = "stdio"

    # stdio 方式
    command: Optional[str] = None
    args: Optional[List[str]] = None
    env: Optional[Dict[str, str]] = None
    cwd: Optional[str] = None

    # sse/http 方式
    url: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    timeout: float = 10.0

    def validate(self) -> None:
        """装配期快速校验配置合法性"""
        if not self.name:
            raise ValueError("MCP server name 不能为空")
        if self.transport == "stdio":
            if not self.command:
                raise ValueError(f"MCP server '{self.name}': stdio 方式必须指定 command")
        elif self.transport == "sse":
            if not self.url:
                raise ValueError(f"MCP server '{self.name}': sse 方式必须指定 url")
        else:
            raise ValueError(
                f"MCP server '{self.name}': 不支持的 transport '{self.transport}' (支持 stdio/sse)"
            )