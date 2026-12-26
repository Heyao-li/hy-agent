"""AgentRuntime：停止原因、超时、截断、权限拒绝、历史写入时机"""
import asyncio

from hy_agent.context import Context
from hy_agent.core.runtime import AgentRuntime, StopReason
from hy_agent.security.policy import Decision, ReadOnlyPolicy
from hy_agent.tools.base import Tool


class FakeLLM:
    """按脚本返回，记录每次收到的 messages"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.received = []

    async def chat(self, messages, tools=None):
        self.received.append([dict(m) for m in messages])
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


class EchoTool(Tool):
    def __init__(self, name="echo", result="ok", delay=0.0):
        super().__init__(
            name=name,
            description="回显",
            parameters={"text": {"type": "string", "description": "内容"}},
        )
        self.result = result
        self.delay = delay

    async def execute(self, **kwargs):
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def tool_round(name="echo", arguments=None, call_id="call_1", usage=None):
    arguments = arguments or {"text": "hi"}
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
                    "function": {"name": name, "arguments": "{}"},
                }
            ],
        },
        "finish_reason": "tool_calls",
        "usage": usage,
    }


def final_round(content="完成", usage=None):
    return {
        "content": content,
        "tool_calls": None,
        "message": {"role": "assistant", "content": content},
        "finish_reason": "stop",
        "usage": usage,
    }


def make_runtime(llm, **kwargs):
    context = Context(tools=kwargs.pop("tools", None))
    return AgentRuntime(llm, **kwargs), context


async def test_completed_returns_result_and_writes_history():
    llm = FakeLLM([final_round("答案", usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})])
    runtime, context = make_runtime(llm)

    result = await runtime.run(context, "问题")

    assert result.text == "答案"
    assert result.stop_reason is StopReason.COMPLETED
    assert result.usage["total_tokens"] == 15
    assert [m.content for m in context.get_history()] == ["问题", "答案"]


async def test_tool_result_is_backfilled_and_usage_accumulated():
    llm = FakeLLM(
        [
            tool_round(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}),
            final_round("完成", usage={"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11}),
        ]
    )
    runtime, context = make_runtime(llm, tools=[EchoTool()])

    result = await runtime.run(context, "跑一下")

    assert result.stop_reason is StopReason.COMPLETED
    assert result.rounds == 1
    assert result.steps[0].ok is True
    assert result.usage["total_tokens"] == 23
    tool_message = next(m for m in llm.received[1] if m["role"] == "tool")
    assert "ok" in tool_message["content"]


async def test_max_rounds_is_reported():
    llm = FakeLLM([tool_round(), tool_round(call_id="call_2")])
    runtime, context = make_runtime(llm, tools=[EchoTool()])

    result = await runtime.run(context, "无限调工具", max_rounds=1)

    assert result.stop_reason is StopReason.MAX_ROUNDS
    assert result.text  # 有兜底文案，不是空串
    # rounds 记录的是"真正执行过的工具轮次"，不能把被拦下的那一轮算进去
    assert result.rounds == 1
    assert len(result.steps) == 1


async def test_converge_nudge_is_injected_before_last_round():
    llm = FakeLLM([tool_round(), final_round("已收敛")])
    runtime, context = make_runtime(llm, tools=[EchoTool()])

    result = await runtime.run(context, "一直调工具", max_rounds=2)

    assert result.stop_reason is StopReason.COMPLETED
    assert result.text == "已收敛"
    # 最后一轮前必须提醒收敛，否则模型会探索到轮次用尽、一个字都不交
    last_call = llm.received[-1]
    assert any(
        m["role"] == "user" and "轮次即将用尽" in str(m.get("content")) for m in last_call
    )


async def test_llm_error_after_retries_keeps_user_input():
    llm = FakeLLM([None])
    runtime, context = make_runtime(llm)

    result = await runtime.run(context, "这轮模型挂了", tool_retries=2)

    assert result.stop_reason is StopReason.LLM_ERROR
    # 先落 user 消息：失败的一轮也不能丢掉输入
    assert context.get_history()[0].content == "这轮模型挂了"
    assert len(llm.received) == 2


async def test_tool_failures_stop_and_report():
    llm = FakeLLM([tool_round(name="boom")])
    runtime, context = make_runtime(llm, tools=[EchoTool(name="boom", result=RuntimeError("炸了"))])

    result = await runtime.run(context, "调坏工具", tool_retries=2)

    assert result.stop_reason is StopReason.TOOL_FAILURES
    assert result.tool_failures == 2
    assert result.steps[0].error == "exception"


async def test_policy_denial_is_recorded_not_raised():
    class DenyAll:
        def check(self, name, arguments=None):
            return Decision(False, "测试策略拒绝一切")

    llm = FakeLLM([tool_round(), final_round("换个方式答")])
    runtime, context = make_runtime(llm, tools=[EchoTool()], policy=DenyAll())

    result = await runtime.run(context, "试试")

    assert result.steps[0].ok is False
    assert result.steps[0].error == "denied"
    assert result.denied == 1
    # 拒绝原因要回填给模型，而不是让整轮失败
    tool_message = next(m for m in llm.received[1] if m["role"] == "tool")
    assert "拒绝" in tool_message["content"]


async def test_tool_timeout_is_reported():
    llm = FakeLLM([tool_round(name="slow"), final_round("超时后继续")])
    runtime, context = make_runtime(
        llm, tools=[EchoTool(name="slow", delay=0.2)], tool_timeout=0.05
    )

    result = await runtime.run(context, "慢工具")

    assert result.steps[0].error == "timeout"
    assert result.steps[0].ok is False


async def test_long_tool_result_is_truncated():
    llm = FakeLLM([tool_round(), final_round("ok")])
    runtime, context = make_runtime(
        llm, tools=[EchoTool(result="x" * 500)], max_result_chars=100
    )

    result = await runtime.run(context, "长输出")

    tool_message = next(m for m in llm.received[1] if m["role"] == "tool")
    assert "截断" in tool_message["content"]
    assert len(tool_message["content"]) < 300


async def test_events_carry_observability_fields():
    """trace 里的字段就是监控能看到的全部：少了哪个，报表就瞎一块"""
    from hy_agent.trace import summarize

    llm = FakeLLM(
        [
            tool_round(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}),
            final_round("完成", usage={"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11}),
        ]
    )
    llm.model = "fake-model"
    runtime, context = make_runtime(llm, tools=[EchoTool()])

    result = await runtime.run(context, "跑一下")

    calls = [e for e in result.events if e["type"] == "llm_call"]
    assert calls and calls[0]["model"] == "fake-model"
    assert "latency_ms" in calls[0]
    assert calls[0]["budget"]["current_input"] > 0
    assert calls[0]["prompt_tokens"] >= 0

    end = next(e for e in result.events if e["type"] == "run_end")
    assert end["duration_ms"] >= 0
    assert end["tool_calls"] == 1
    assert end["stop_reason"] == "completed"

    summary = summarize(result.events)
    assert summary.runs == 1
    assert summary.llm_calls == 2
    assert summary.total_tokens == 23
    assert summary.tools["echo"].calls == 1


async def test_bash_policy_is_enforced_through_runtime():
    """真实策略挂在运行时上：写操作应被拒绝，而不是执行"""
    llm = FakeLLM([tool_round(name="bash", arguments={"cmd": "rm -rf /tmp/x"}), final_round("被拒了")])
    runtime, context = make_runtime(
        llm, tools=[EchoTool(name="bash")], policy=ReadOnlyPolicy(root=".")
    )

    result = await runtime.run(context, "删点东西")

    assert result.steps[0].error == "denied"
    tool_message = next(m for m in llm.received[1] if m["role"] == "tool")
    assert "白名单" in tool_message["content"]
