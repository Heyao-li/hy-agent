"""MCP 端到端用例

- 连接 / 列工具 / 调工具：不依赖 LLM，只依赖本机 mcp + 测试 server
- Agent 驱动 MCP 工具：同时需要 LLM
"""
import importlib.util
import sys
from pathlib import Path

import pytest

from hy_agent.config.llm_settings import LLMSettings

pytestmark = pytest.mark.integration

SERVER = Path(__file__).resolve().parents[1] / "e2e_mcp_server.py"


def _mcp_available() -> bool:
    return importlib.util.find_spec("mcp") is not None and SERVER.exists()


def _has_llm() -> bool:
    settings = LLMSettings()
    return bool(settings.API_KEY and settings.MODEL_NAME and settings.BASE_URL)


skip_no_mcp = pytest.mark.skipif(
    not _mcp_available(), reason="未安装 mcp 或缺少 tests/e2e_mcp_server.py"
)
skip_no_llm = pytest.mark.skipif(
    not _has_llm(), reason="未配置 LLM_*，跳过需要模型驱动的 MCP 用例"
)


def _manager():
    from hy_agent.mcp import MCPManager, MCPServerConfig

    return MCPManager(
        [
            MCPServerConfig(
                name="e2e",
                transport="stdio",
                command=sys.executable,
                args=[str(SERVER)],
            )
        ]
    )


@skip_no_mcp
async def test_client_lists_and_calls_remote_tool():
    manager = _manager()
    client = manager.get_client("e2e")
    try:
        tools = await client.list_tools()
        assert {t.name for t in tools} == {"add", "echo"}

        result = await client.call_tool("add", {"a": 123, "b": 456})
        assert result["success"] is True
        assert "579" in result["content"]

        bad = await client.call_tool("nope", {})
        assert bad["success"] is False
    finally:
        await manager.close_all()


@skip_no_mcp
async def test_component_exposes_prefixed_tools():
    from hy_agent.mcp import MCPComponent

    manager = _manager()
    component = MCPComponent(manager)
    try:
        await component.prepare()
        assert "e2e_add" in component.list_tools()
        assert "e2e_echo" in component.list_tools()
    finally:
        await component.teardown()


@skip_no_mcp
@skip_no_llm
async def test_agent_uses_mcp_tool():
    from hy_agent import LLM, SimpleAgent

    manager = _manager()
    agent = SimpleAgent(
        name="mcp_agent",
        llm=LLM(),
        system_prompt="你是一个助手，涉及加法时必须调用 e2e_add 工具",
        mcp=manager,
    )
    try:
        result = await agent.run("用 e2e_add 工具计算 123 + 456 等于多少？")
        assert "未获取到模型回复" not in result, result
        assert "579" in result, result
    finally:
        await agent.close()
