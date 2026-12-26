"""真实 LLM 端到端用例

只有配置了 LLM_API_KEY / LLM_MODEL_NAME / LLM_BASE_URL 才会执行，否则显式 skip。
注意：这里的断言必须能区分"模型真的回了"和"框架吞掉错误后返回兜底文案"。
"""
import pytest

from hy_agent import LLM, SimpleAgent
from hy_agent.config.llm_settings import LLMSettings

FAILURE_SENTINEL = "未获取到模型回复"

pytestmark = pytest.mark.integration


def _has_llm() -> bool:
    settings = LLMSettings()
    return bool(settings.API_KEY and settings.MODEL_NAME and settings.BASE_URL)


skip_no_llm = pytest.mark.skipif(
    not _has_llm(),
    reason="未配置 LLM_API_KEY / LLM_MODEL_NAME / LLM_BASE_URL，跳过真实模型用例",
)


@skip_no_llm
async def test_chat_connectivity():
    """连通性探针：Key 错/网络不通时这里必须失败，而不是静默 PASS

    max_tokens 不能给太小：带推理的模型会先花 completion token 思考，
    预算不够时 content 直接为空、finish_reason=length（踩过一次）。
    """
    llm = LLM()
    response = await llm.chat(
        [{"role": "user", "content": "只回复两个字：收到"}],
        max_tokens=300,
    )
    assert response is not None, "模型调用失败（检查 Key / BASE_URL / 网络）"
    assert (response["content"] or "").strip(), "模型返回了空内容"


@skip_no_llm
async def test_agent_calls_local_tool(calc_tool):
    agent = SimpleAgent(
        name="real_tool",
        llm=LLM(),
        system_prompt=["你是助手", "涉及计算时必须调用 calculator 工具"],
        tools=calc_tool,
    )
    result = await agent.run("用工具计算 15 * 3 + 20")

    assert FAILURE_SENTINEL not in result, result
    assert "65" in result, result


@skip_no_llm
async def test_agent_keeps_history_across_turns():
    agent = SimpleAgent(name="chat", llm=LLM(), system_prompt="你是简短的聊天助手")

    first = await agent.run("我叫小明，请记住我的名字")
    second = await agent.run("我叫什么名字？")

    assert FAILURE_SENTINEL not in first, first
    assert FAILURE_SENTINEL not in second, second
    assert "小明" in second, second
    assert len(agent.get_history()) == 4
