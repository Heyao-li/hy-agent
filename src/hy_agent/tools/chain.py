"""Tool chain for composing multiple tools"""
from typing import List, Any, Dict, Optional
from .base import Tool


class ToolChain:
    """Chain multiple tools to execute in sequence"""

    def __init__(self, tools: Optional[List[Tool]] = None):
        self.tools: List[Tool] = tools or []

    def add_tool(self, tool: Tool) -> "ToolChain":
        """Add a tool to the chain"""
        self.tools.append(tool)
        return self

    def add_tools(self, tools: List[Tool]) -> "ToolChain":
        """Add multiple tools to the chain"""
        self.tools.extend(tools)
        return self

    async def execute(self, input_data: Any, **kwargs) -> List[Any]:
        """Execute all tools in sequence"""
        results = []
        current_input = input_data

        for tool in self.tools:
            result = await tool.execute(input=current_input, **kwargs)
            results.append(result)
            current_input = result

        return results

    def clear(self) -> None:
        """Clear all tools from the chain"""
        self.tools.clear()

    def __len__(self) -> int:
        return len(self.tools)


    #迭代器协议，用于遍历工具链中的工具，有了这个for tools in ToolChain() 就可以遍历工具链中的工具了
    def __iter__(self):
        return iter(self.tools)
