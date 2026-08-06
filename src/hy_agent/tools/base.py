"""Tool base classes"""
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class Tool(ABC):
    """Base class for all tools,every tool must inherit from this class"""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Optional[Dict[str, Any]] = None
    ):
        """Initialize the tool with name, description, and parameters"""

        self.name = name
        self.description = description
        self.parameters = parameters or {}

    #所有子类必须强制实现的方法，用于执行工具的功能
    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """Execute the tool with given arguments"""
        pass


    #print可以打印出来的内容，用于调试工具的信息，面向用户显示 print(tool),显示f"Tool(name={self.name})"
    def to_openai_schema(self) -> Dict[str, Any]:
        """Convert tool to OpenAI function calling schema"""
        properties = {}
        required = []
        for param_name, param_info in (self.parameters or {}).items():
            prop = {
                "type": param_info.get("type") or "string",
                "description": param_info.get("description", ""),
            }
            for key, value in param_info.items():
                if key not in ("required", "type", "description"):
                    prop[key] = value
            properties[param_name] = prop
            if param_info.get("required", False):
                required.append(param_name)

        schema = {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                },
            },
        }
        if required:
            schema["function"]["parameters"]["required"] = required
        return schema

    def __str__(self) -> str:
        """Return a string representation of the tool"""
        return f"Tool(name={self.name})"

    def __repr__(self) -> str:
        return f"Tool(name={self.name}, description={self.description})"
