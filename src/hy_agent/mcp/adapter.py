"""MCPTool - 把 MCP 远端工具适配为框架 Tool

MCP 工具的 inputSchema 是 JSON Schema 格式，
需要转换为框架 Tool 的 parameters 字典（to_openai_schema 会消费它）。

命名空间：通过 name_prefix 给远端工具名加前缀（如 "db_"），
避免多个 server 同名工具冲突；execute() 时自动还原远端原名。
"""
from typing import Any, Dict, Optional

from ..tools.base import Tool
from .client import MCPClient


def _schema_to_parameters(schema: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """把 MCP inputSchema (JSON Schema) 转换为框架 parameters 格式

    JSON Schema: {"type":"object","properties":{...},"required":[...]}
    框架格式:    {name: {"type","description","required":bool, ...}}
    """
    if not schema or not isinstance(schema, dict):
        return {}

    properties = schema.get("properties", {}) or {}
    required = set(schema.get("required", []) or [])

    params: Dict[str, Any] = {}
    for name, prop in properties.items():
        if not isinstance(prop, dict):
            continue
        item = {
            "type": prop.get("type") or "string",
            "description": prop.get("description", ""),
            "required": name in required,
        }
        # 透传 enum 等附加约束
        if "enum" in prop:
            item["enum"] = prop["enum"]
        params[name] = item
    return params


class MCPTool(Tool):
    """适配 MCP 远端工具为本地 Tool

    执行时通过绑定的 MCPClient 转发 call_tool。
    remote_name 为远端原始工具名；name（对外暴露名）可能带前缀。
    """

    def __init__(
        self,
        client: MCPClient,
        remote_name: str,
        description: str = "",
        schema: Optional[dict] = None,
        name_prefix: str = "",
    ):
        self._client = client
        self._remote_name = remote_name
        super().__init__(
            name=f"{name_prefix}{remote_name}",
            description=description,
            parameters=_schema_to_parameters(schema),
        )

    async def execute(self, **kwargs) -> Any:
        result = await self._client.call_tool(self._remote_name, kwargs)
        if result["is_error"]:
            return {"error": result["content"]}
        return result["content"]

    @property
    def remote_name(self) -> str:
        return self._remote_name