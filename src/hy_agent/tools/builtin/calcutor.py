"""Calculator tool"""
from typing import Any
from ..base import Tool


class CalculatorTool(Tool):
    """Calculator tool for mathematical expressions"""

    def __init__(self):
        super().__init__(
            name="calculator",
            description="Calculate a mathematical expression. Input should be a valid Python math expression string.",
            parameters={
                "expression": {
                    "type": "string",
                    "description": "A valid Python mathematical expression (e.g., '2 + 2', 'sin(pi/2)', 'sqrt(16)')",
                    "required": True
                }
            }
        )

    async def execute(self, expression: str, **kwargs) -> Any:
        """Execute the calculator tool"""
        try:
            import math
            result = eval(expression, {"__builtins__": {}}, math.__dict__)
            return result
        except Exception as e:
            return f"Error: {str(e)}"
