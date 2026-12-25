"""Token 归因：估算规则与五类占比"""
from hy_agent.context import budget_report, estimate_tokens


def test_cjk_costs_more_per_char_than_ascii():
    zh = "这是一段中文"          # 6 字
    en = "this is a sentence"   # 17 字符
    # 中文按 1 字 ≈ 1 token，英文按 4 字符 ≈ 1 token
    assert estimate_tokens(zh) > estimate_tokens(en) / 3


def test_estimate_handles_none_and_empty():
    assert estimate_tokens(None) == 0
    assert estimate_tokens("") == 0
    assert estimate_tokens({"a": 1}) > 0


def test_categories_are_attributed():
    messages = [
        {"role": "system", "content": "你是代码助手"},
        {"role": "user", "content": "上一轮的提问"},
        {"role": "assistant", "content": "上一轮的回答"},
        {"role": "tool", "tool_call_id": "c1", "content": "x" * 400},
        {"role": "user", "content": "当前这个问题"},
    ]
    report = budget_report(messages, tools=[{"type": "function", "function": {"name": "grep"}}])

    assert report.categories["system"] > 0
    assert report.categories["history"] > 0
    assert report.categories["tool_result"] > 0
    assert report.categories["tools"] > 0
    assert report.categories["current_input"] > 0
    assert report.total == sum(report.categories.values())


def test_last_user_message_is_current_input():
    messages = [
        {"role": "user", "content": "第一问"},
        {"role": "assistant", "content": "第一答"},
        {"role": "user", "content": "第二问"},
    ]
    report = budget_report(messages)
    assert report.messages[-1].category == "current_input"
    assert report.messages[0].category == "history"


def test_shares_sum_to_one():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    report = budget_report(messages)
    assert abs(sum(report.share(c) for c in report.categories) - 1.0) < 1e-9


def test_markdown_contains_all_categories():
    md = budget_report([{"role": "user", "content": "hi"}]).to_markdown()
    for category in ("system", "tools", "history", "tool_result", "current_input", "合计"):
        assert category in md
