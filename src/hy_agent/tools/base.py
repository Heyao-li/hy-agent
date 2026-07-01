"""Tool base classes"""
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class Tool(ABC):
    """Base class for all tools"""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Optional[Dict[str, Any]] = None
    ):
        self.name = name
        self.description = description
        self.parameters = parameters or {}

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """Execute the tool with given arguments"""
        pass

    def __str__(self) -> str:
        return f"Tool(name={self.name})"

    def __repr__(self) -> str:
        return f"Tool(name={self.name}, description={self.description})"
