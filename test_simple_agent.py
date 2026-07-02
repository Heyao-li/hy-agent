import asyncio
from src.hy_agent.core.llm import LLM
from src.hy_agent.tools.registry import ToolRegistry
from src.hy_agent.tools.builtin.calcutor import CalculatorTool
from src.hy_agent.agents.simlpe_agent import SimpleAgent


async def test_simple_agent_no_tools():
    """测试SimpleAgent无工具调用"""
    print("===== 测试 SimpleAgent 无工具调用 =====")
    llm = LLM()
    agent = SimpleAgent(
        name="test_agent",
        llm=llm,
        system_prompt="你是一个简洁回答助手，简短回复",
        enable_tool_calling=False
    )
    result = await agent.run("简单介绍Python异步async/await")
    print(f"\n【结果】\n{result}\n")


async def test_simple_agent_with_tools():
    """测试SimpleAgent带工具调用"""
    print("===== 测试 SimpleAgent 带工具调用 =====")

    registry = ToolRegistry()
    registry.register(CalculatorTool())

    llm = LLM()
    agent = SimpleAgent(
        name="calculator_agent",
        llm=llm,
        system_prompt="你是一个有用的AI助手",
        tool_registry=registry,
        enable_tool_calling=True
    )

    result = await agent.run("计算一下 (15 * 3 + 20) / 5 的结果")
    print(f"\n【结果】\n{result}\n")


async def test_simple_agent_math_chat():
    """测试SimpleAgent数学对话"""
    print("===== 测试 SimpleAgent 数学对话 =====")

    registry = ToolRegistry()
    registry.register(CalculatorTool())

    llm = LLM()
    agent = SimpleAgent(
        name="math_agent",
        llm=llm,
        system_prompt="你是一个数学助手，可以帮助计算数学表达式",
        tool_registry=registry,
        enable_tool_calling=True
    )

    questions = [
        "请计算 2 的平方根",
        "计算 sin(pi/2) 的值",
        "求 100 的平方根"
    ]

    for q in questions:
        print(f"\n--- 用户: {q}")
        result = await agent.run(q)
        print(f"--- Agent: {result}")


async def main():
    await test_simple_agent_no_tools()
    await test_simple_agent_with_tools()
    await test_simple_agent_math_chat()


if __name__ == "__main__":
    asyncio.run(main())
