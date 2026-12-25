"""Context 装配与单次调用组装"""
import pytest

from hy_agent.context import Context, DCP, History, LLMCall, Provider, PromptProvider, ToolProvider


def test_declarative_assembly(calc_tool):
    ctx = Context(
        system_prompt=["你是测试助手", "回答要简要"],
        tools=[calc_tool],
    )
    # 2 个 PromptProvider + 1 个 ToolProvider
    assert len(ctx.get_providers()) == 3
    assert isinstance(ctx.get_providers()[0], PromptProvider)
    assert isinstance(ctx.get_providers()[-1], ToolProvider)

    prompt = ctx.build_system_prompt()
    assert "测试助手" in prompt and "简要" in prompt

    names = [s["function"]["name"] for s in ctx.build_tool_schemas()]
    assert names == ["calculator"]


async def test_build_call_assembles_system_history_user(calc_tool):
    ctx = Context(system_prompt="你是测试助手", tools=[calc_tool])
    ctx.add_message("user", "你好")
    ctx.add_message("assistant", "你好！")

    call = await ctx.build_call("今天天气怎么样？")

    assert isinstance(call, LLMCall)
    assert [m["role"] for m in call.messages] == ["system", "user", "assistant", "user"]
    assert len(call.tools) == 1


async def test_build_call_dcp_enabled_does_not_crash():
    """回归：过去 build_call 内部用 asyncio.run，dcp.enabled=True 时必崩"""
    ctx = Context(dcp=DCP(enabled=True))
    call = await ctx.build_call("hi")
    assert call.messages[-1] == {"role": "user", "content": "hi"}


async def test_dcp_failure_is_isolated():
    class BoomDCP(DCP):
        async def compress(self, messages):
            raise RuntimeError("boom")

    ctx = Context(dcp=BoomDCP(enabled=True))
    ctx.add_message("user", "历史消息")
    call = await ctx.build_call("hi")
    # 压缩失败时降级为原样注入，绝不能拖垮整轮对话
    assert [m["role"] for m in call.messages] == ["user", "user"]


async def test_duplicate_tool_name_keeps_first(calc_tool):
    from hy_agent.tools.builtin.calcutor import CalculatorTool

    duplicate = CalculatorTool()  # 同名工具
    ctx = Context(tools=[calc_tool, duplicate])
    schemas = ctx.build_tool_schemas()
    assert len(schemas) == 1

    registry = ctx.build_tools_registry()
    assert len(registry) == 1


def test_history_trim():
    history = History(max_size=2)
    history.add("user", "1")
    history.add("assistant", "2")
    history.add("user", "3")
    assert [m.content for m in history.get()] == ["2", "3"]


async def test_remove_provider_invalidates_cache(calc_tool):
    ctx = Context(tools=[calc_tool])
    assert len((await ctx.build_call("hi")).tools) == 1

    provider = ctx.get_providers()[0]
    assert ctx.remove_provider(provider) is True
    assert not (await ctx.build_call("hi")).tools


async def test_provider_hooks_are_optional():
    class Empty(Provider):
        pass

    ctx = Context(providers=[Empty()])
    await ctx.prepare_all()
    call = await ctx.build_call("hi")
    assert call.tools is None
    await ctx.close()
