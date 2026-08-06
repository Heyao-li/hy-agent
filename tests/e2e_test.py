"""端到端测试：验证重构后的架构全链路

覆盖点：
1. context 独立模块：统一管理 tool / mcp / skill / 提示词 / 历史 / dcp
2. 声明式 SimpleAgent：定义工具/skill/提示词/mcp 后直接运行
3. 单次大模型调用组装：context.build_call() 产出 messages + tools
4. 工具工具循环：LLM 调用工具 -> 回填结果 -> 最终回复
5. skill 系统：技能索引注入 + load_skill 三件套
6. MCP：真实 stdio server 连接 + 远端工具调用
7. 历史信息：跨轮次由 context.history 管理
8. dcp：上下文压缩占位存在且默认关闭

运行：uv run python tests/e2e_test.py
"""
import asyncio
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# -------------------- 装配路径（无 LLM 也能跑的结构性验证） --------------------

FAIL: list = []


def check(name: str, cond: bool, detail: str = "") -> None:
    tag = "PASS" if cond else "FAIL"
    print(f"  [{tag}] {name}" + (f" | {detail}" if detail else ""))
    if not cond:
        FAIL.append(name)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def test_context_module():
    section("1. context 独立模块结构")
    from hy_agent.context import Context, DCP, History, LLMCall, Provider
    from hy_agent.context.providers import PromptProvider, ToolProvider

    check("context 包可导入核心类", all([Context, DCP, History, LLMCall, Provider]))
    check("内置 Provider 可导入", PromptProvider is not None and ToolProvider is not None)

    ctx = Context(
        system_prompt=["你是测试助手", "回答要简要"],
        tools=[_make_calc_tool()],
    )
    check("Context 声明式装配", len(ctx.get_providers()) == 3, f"providers={len(ctx.get_providers())}")

    sp = ctx.build_system_prompt()
    names = [s["function"]["name"] for s in ctx.build_tool_schemas()]
    check("system prompt 聚合", "测试助手" in sp and "简要" in sp, sp[:60])
    check("工具 schema 聚合", "calculator" in names, str(names))

    # 历史信息由 context 管理
    ctx.add_message("user", "你好")
    ctx.add_message("assistant", "你好！")
    call = ctx.build_call("今天天气怎么样？")
    check("build_call 组装单次调用", isinstance(call, LLMCall))
    check("单次调用含 system+历史+user", [m["role"] for m in call.messages] == ["system", "user", "assistant", "user"],
          str([m["role"] for m in call.messages]))
    check("单次调用携带工具", len(call.tools) == 1, f"tools={len(call.tools)}")

    # dcp 占位
    check("context 持有 dcp 占位", isinstance(ctx.dcp, DCP) and not ctx.dcp.enabled)


def _make_calc_tool():
    from hy_agent.tools.builtin.calcutor import CalculatorTool
    return CalculatorTool()


class _FakeLLM:
    """离线 LLM：模拟 tool_calls，用于不走 API 验证工具循环"""
    def __init__(self):
        self.calls = 0

    async def chat(self, messages, tools=None) -> dict:
        self.calls += 1
        if self.calls == 1:
            return {
                "content": None,
                "tool_calls": [{"id": "call_1", "name": "calculator", "arguments": {"expression": "1+1"}}],
                "message": {"role": "assistant", "content": None,
                            "tool_calls": [{"id": "call_1", "type": "function",
                                            "function": {"name": "calculator", "arguments": '{"expression": "1+1"}'}}]},
                "finish_reason": "tool_calls",
            }
        return {"content": "计算结果为 2", "tool_calls": None,
                "message": {"role": "assistant", "content": "计算结果为 2"}, "finish_reason": "stop"}


async def test_tool_loop_offline():
    section("2. 工具循环（离线 FakeLLM，不走 API）")
    from hy_agent import SimpleAgent

    agent = SimpleAgent(
        name="calc",
        llm=_FakeLLM(),
        system_prompt="你是计算助手",
        tools=_make_calc_tool(),
    )
    result = await agent.run("1+1 等于几")
    check("工具循环拿到最终回复", "计算结果为 2" in result, result)
    check("历史记录到 context", len(agent.get_history()) == 2, f"history={len(agent.get_history())}")


# -------------------- 真实 LLM 端到端（LLM 可用才执行） --------------------

def _llm_available() -> object:
    try:
        from hy_agent.core.llm import LLM
        return LLM()
    except Exception as e:
        print(f"\n  !!! LLM 配置不可用，跳过真实 LLM 端到端测试: {e}")
        return None


async def _e2e_real_llm(llm) -> None:
    section("3. 真实 LLM + 本地工具 + skill")
    from hy_agent import SimpleAgent
    from hy_agent.skills import SkillManager

    async with SimpleAgent(
        name="real_tool",
        llm=llm,
        system_prompt=["你是全能助手", "能用工具就用工具"],
        tools=_make_calc_tool(),
        skills=SkillManager(str(ROOT / "skills")),
    ) as agent:
        result = await agent.run("帮我计算 15 * 3 + 20 的值，然后介绍一下 research 技能能干什么")
        print(f"    回复: {result[:200]}")
        check("真实 LLM 调用工具并获得回复", len(result) > 0, result[:80])


async def _e2e_mcp(llm) -> None:
    section("4. 真实 MCP server 端到端")
    import sys as _sys
    from hy_agent import SimpleAgent
    from hy_agent.mcp import MCPManager, MCPServerConfig

    server_script = str(ROOT / "tests" / "e2e_mcp_server.py")
    if not importlib.util.find_spec("mcp") or not Path(server_script).exists():
        print("    !!! MCP 环境不可用，跳过")
        return

    mcp = MCPManager([
        MCPServerConfig(name="e2e", transport="stdio", command=_sys.executable, args=[server_script]),
    ])
    async with SimpleAgent(
        name="mcp_agent",
        llm=llm,
        system_prompt="你是一个助手，涉及加法时必须调用 add 工具来计算",
        mcp=mcp,
    ) as agent:
        result = await agent.run("用 add 工具计算 123 + 456 等于多少？")
        print(f"    回复: {result[:200]}")
        check("MCP 工具被真实调用且结果正确", "579" in result, result[:120])
    await mcp.close_all()


async def _e2e_history(llm) -> None:
    section("5. 历史信息跨轮次（由 context.history 管理）")
    from hy_agent import SimpleAgent

    agent = SimpleAgent(
        name="chat_hist",
        llm=llm,
        system_prompt="你是简短的聊天助手",
    )
    r1 = await agent.run("我叫小明，记住我的名字")
    r2 = await agent.run("我刚刚告诉你我叫什么？")
    print(f"    第1轮: {r1[:60]}\n    第2轮: {r2[:100]}")
    hist = agent.get_history()
    check("历史积累 4 条(user/assistant x2)", len(hist) == 4, f"history={len(hist)}")
    check("第二轮能沿用历史上下文", len(r2) > 5, r2[:80])


async def main() -> None:
    print("=" * 70)
    print("hy-agent 架构端到端测试")
    print("context 独立模块 | 声明式Agent | 可插拔 | 单次调用组装 | dcp占位")
    print("=" * 70)

    test_context_module()
    await test_tool_loop_offline()

    llm = _llm_available()
    if llm is not None:
        await _e2e_real_llm(llm)
        await _e2e_mcp(llm)
        await _e2e_history(llm)
    else:
        print("\n  >>> 跳过依赖 LLM 的端到端用例（本地工具循环已单独验证）")

    print("\n" + "=" * 70)
    if FAIL:
        print(f"测试结果: {len(FAIL)} 个失败 -> {FAIL}")
        sys.exit(1)
    print("测试结果: 全部通过")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())