"""Tool registry for managing available tools"""
from typing import Dict, Optional, List
from .base import Tool


class ToolRegistry:
    """Registry for managing and looking up tools"""

    def __init__(self):
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a tool"""
        self._tools[tool.name] = tool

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
