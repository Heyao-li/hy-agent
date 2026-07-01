"""Async executor for tools"""
import asyncio
from typing import List, Any, Dict, Optional
from .base import Tool


class AsyncToolExecutor:
    """Executor for running tools asynchronously"""

    def __init__(self, tools: Optional[List[Tool]] = None):
        self.tools: Dict[str, Tool] = {t.name: t for t in tools} if tools else {}

    def add_tool(self, tool: Tool) -> None:
        """Add a tool to the executor"""
        self.tools[tool.name] = tool

    def remove_tool(self, name: str) -> bool:
        """Remove a tool by name"""
        if name in self.tools:
            del self.tools[name]
            return True
        return False

    async def execute(self, name: str, **kwargs) -> Any:
        """Execute a single tool by name"""
        tool = self.tools.get(name)
        if not tool:
            raise ValueError(f"Tool '{name}' not found")
        return await tool.execute(**kwargs)

    async def execute_many(
        self, calls: List[Dict[str, Any]], parallel: bool = False
    ) -> List[Any]:
        """Execute multiple tool calls

        Args:
            calls: List of dicts with 'name' and 'arguments' keys
            parallel: If True, execute in parallel; otherwise sequentially
        """
        if parallel:
            tasks = [self.execute(call["name"], **call.get("arguments", {})) for call in calls]
            return await asyncio.gather(*tasks)
        else:
            results = []
            for call in calls:
                result = await self.execute(call["name"], **call.get("arguments", {}))
                results.append(result)
            return results

    def __contains__(self, name: str) -> bool:
        return name in self.tools

    def __len__(self) -> int:
        return len(self.tools)
