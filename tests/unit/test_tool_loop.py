"""Agent 工具循环（离线 FakeLLM，不消耗真实 API）"""
from hy_agent import Context, SimpleAgent


class FakeLLM:
    """按预设脚本返回 chat 结果，记录收到的 messages"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.received = []

    async def chat(self, messages, tools=None):
        self.received.append([dict(m) for m in messages])
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


def _tool_call_round(name="calculator", arguments=None, call_id="call_1"):
    arguments = arguments or {"expression": "1+1"}
    return {
        "content": None,
        "tool_calls": [{"id": call_id, "name": name, "arguments": arguments}],
        "message": {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": '{"expression": "1+1"}'},
                }
            ],
        },
        "finish_reason": "tool_calls",
    }


def _final_round(content="计算结果为 2"):
    return {
        "content": content,
        "tool_calls": None,
        "message": {"role": "assistant", "content": content},
        "finish_reason": "stop",
    }


async def test_tool_loop_executes_tool_and_returns(calc_tool):
    llm = FakeLLM([_tool_call_round(), _final_round()])
    agent = SimpleAgent(name="calc", llm=llm, system_prompt="你是计算助手", tools=calc_tool)

    result = await agent.run("1+1 等于几")

    assert result == "计算结果为 2"
    # 第二轮请求里应包含 assistant(tool_calls) + tool 结果
    second = llm.received[1]
    assert any(m["role"] == "tool" for m in second)
    tool_message = next(m for m in second if m["role"] == "tool")
    assert tool_message["tool_call_id"] == "call_1"
    assert "2" in tool_message["content"]
    # 历史只记录 user/assistant 文本
    assert [m.content for m in agent.get_history()] == ["1+1 等于几", "计算结果为 2"]


async def test_tool_loop_gives_up_after_consecutive_failures(calc_tool):
    llm = FakeLLM([_tool_call_round(name="not_exists")])
    agent = SimpleAgent(name="calc", llm=llm, tools=calc_tool)

    result = await agent.run("1+1 等于几", tool_retries=2)

    assert "工具调用连续失败" in result
    assert len(llm.received) == 2


async def test_tool_loop_stops_at_max_rounds(calc_tool):
    llm = FakeLLM([_tool_call_round()])
    agent = SimpleAgent(name="calc", llm=llm, tools=calc_tool, max_tool_rounds=1)

    result = await agent.run("1+1 等于几")

    assert result == "未获取到模型回复"
    # 第 1 轮正常执行工具，第 2 轮触发上限
    assert len(llm.received) == 2


async def test_llm_failure_returns_fallback(calc_tool):
    llm = FakeLLM([None])
    agent = SimpleAgent(name="calc", llm=llm, tools=calc_tool)

    result = await agent.run("hi", tool_retries=2)

    assert result == "未获取到模型回复"
    assert len(llm.received) == 2


async def test_history_is_accumulated_across_turns():
    llm = FakeLLM([_final_round("第一次回复")])
    agent = SimpleAgent(name="chat", llm=llm)

    await agent.run("第一问")
    llm.responses = [_final_round("第二次回复")]
    await agent.run("第二问")

    assert [m.content for m in agent.get_history()] == [
        "第一问",
        "第一次回复",
        "第二问",
        "第二次回复",
    ]
    # 第二次请求应带上上一轮历史
    assert any(m.get("content") == "第一次回复" for m in llm.received[1])


async def test_close_tears_down_providers():
    order = []

    class Recorder:
        async def prepare(self):
            order.append("prepare")

        async def teardown(self):
            order.append("teardown")

        def provide_system_prompt(self):
            return ""

        def provide_context(self):
            return ""

        def provide_tools(self):
            return []

    llm = FakeLLM([_final_round()])
    agent = SimpleAgent(name="t", llm=llm, context=Context())
    agent.context.add_provider(Recorder())

    await agent.run("hi")
    await agent.close()

    assert order == ["prepare", "teardown"]
