"""工具 schema 与注册表"""
import pytest

from hy_agent.tools.base import Tool
from hy_agent.tools.registry import ToolRegistry


class EchoTool(Tool):
    def __init__(self):
        super().__init__(
            name="echo",
            description="回显",
            parameters={
                "text": {"type": "string", "description": "文本", "required": True},
                "upper": {"type": "boolean", "description": "是否大写"},
            },
        )

    async def execute(self, text: str, upper: bool = False, **kwargs):
        return text.upper() if upper else text


def test_to_openai_schema():
    schema = EchoTool().to_openai_schema()
    assert schema["type"] == "function"
    fn = schema["function"]
    assert fn["name"] == "echo"
    assert fn["parameters"]["properties"]["upper"]["type"] == "boolean"
    assert fn["parameters"]["required"] == ["text"]


def test_tool_without_required_omits_key():
    class NoParam(Tool):
        def __init__(self):
            super().__init__(name="noop", description="无参数")

        async def execute(self, **kwargs):
            return None

    schema = NoParam().to_openai_schema()
    assert "required" not in schema["function"]["parameters"]


async def test_registry_execute():
    registry = ToolRegistry()
    registry.register(EchoTool())

    assert await registry.execute_tool("echo", {"text": "hi"}) == "hi"
    assert await registry.execute_tool("echo", {"text": "hi", "upper": True}) == "HI"

    with pytest.raises(ValueError, match="not found"):
        await registry.execute_tool("missing", {})


def test_registry_unregister():
    registry = ToolRegistry()
    tool = EchoTool()
    registry.register(tool)
    assert "echo" in registry
    assert registry.unregister("echo") is True
    assert registry.unregister("echo") is False
    assert len(registry) == 0


def test_mcp_schema_conversion_preserves_required_and_enum():
    from hy_agent.mcp.adapter import _schema_to_parameters

    params = _schema_to_parameters(
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "description": "模式", "enum": ["a", "b"]},
                "n": {"type": "integer", "description": "数量"},
            },
            "required": ["mode"],
        }
    )
    assert params["mode"]["required"] is True
    assert params["mode"]["enum"] == ["a", "b"]
    assert params["n"]["required"] is False


def test_mcp_schema_handles_empty():
    from hy_agent.mcp.adapter import _schema_to_parameters

    assert _schema_to_parameters(None) == {}
    assert _schema_to_parameters({}) == {}
