"""Tool registry for managing available tools"""
from typing import Dict, Optional, List, Any
from .base import Tool
import json
import re


class ToolRegistry:
    """Registry for managing and looking up tools"""

    def __init__(self):
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a tool"""
        self._tools[tool.name] = tool

    def register_tool(self, tool: Tool) -> None:
        """Register a tool (alias for register)"""
        self.register(tool)

    def unregister(self, name: str) -> bool:
        """Unregister a tool by name"""
        if name in self._tools:
            del self._tools[name]
            return True
        return False

    def get(self, name: str) -> Optional[Tool]:
        """Get a tool by name"""
        return self._tools.get(name)

    def list_tools(self) -> List[str]:
        """List all registered tool names"""
        return list(self._tools.keys())

    def clear(self) -> None:
        """Clear all registered tools"""
        self._tools.clear()

    def get_tool_descriptions(self) -> str:
        """Get formatted descriptions of all registered tools for system prompt"""
        if not self._tools:
            return "暂无可用工具"

        descriptions = []
        for tool in self._tools.values():
            desc_parts = [f"**{tool.name}**: {tool.description}"]

            if tool.parameters:
                params_str = []
                for param_name, param_info in tool.parameters.items():
                    required = param_info.get("required", False)
                    required_str = "(必需)" if required else "(可选)"
                    param_type = param_info.get("type", "any")
                    param_desc = param_info.get("description", "")
                    params_str.append(f"  - {param_name}: {param_type} {required_str} - {param_desc}")
                if params_str:
                    desc_parts.append("参数:")
                    desc_parts.extend(params_str)

            descriptions.append("\n".join(desc_parts))

        return "\n\n".join(descriptions)

    async def execute_tool(self, tool_name: str, parameters: str) -> Any:
        """Execute a tool by name with given parameters

        Args:
            tool_name: Name of the tool to execute
            parameters: Parameters string (can be JSON or key=value format)

        Returns:
            Tool execution result
        """
        tool = self.get(tool_name)
        if not tool:
            raise ValueError(f"Tool '{tool_name}' not found")

        kwargs = self._parse_parameters(parameters, tool.parameters)
        return await tool.execute(**kwargs)

    def _parse_parameters(self, parameters: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Parse parameters string into dict

        Supports two formats:
        1. JSON: '{"key": "value", "key2": "value2"}'
        2. Key=Value: "key=value,key2=value2"
        """
        if not parameters or parameters.strip() == "":
            return {}

        parameters = parameters.strip()

        if parameters.startswith("{"):
            try:
                return json.loads(parameters)
            except json.JSONDecodeError:
                pass

        kwargs = {}
        parts = parameters.split(",")
        for part in parts:
            part = part.strip()
            if "=" in part:
                key, value = part.split("=", 1)
                kwargs[key.strip()] = value.strip()
            else:
                if schema:
                    first_param = list(schema.keys())[0]
                    kwargs[first_param] = part

        return kwargs

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)


_default_registry = ToolRegistry()


def get_default_registry() -> ToolRegistry:
    """Get the default global tool registry"""
    return _default_registry


def register_tool(tool: Tool) -> None:
    """Register a tool to the default registry"""
    _default_registry.register(tool)


def get_tool(name: str) -> Optional[Tool]:
    """Get a tool from the default registry"""
    return _default_registry.get(name)
