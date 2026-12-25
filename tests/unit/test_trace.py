"""Trace 聚合：括号里的每一个数字都要能被这一个测试解释"""
import json

from hy_agent.cli import main
from hy_agent.trace import load_events, percentile, summarize

BUDGET_1 = {"system": 500, "tools": 300, "history": 100, "tool_result": 0, "current_input": 100}
BUDGET_2 = {"system": 500, "tools": 300, "history": 200, "tool_result": 800, "current_input": 100}

EVENTS = [
    {"type": "run_start", "input": "分析影响面", "name": "hy-impact"},
    {
        "type": "llm_call",
        "round": 1,
        "ok": True,
        "model": "test-model",
        "latency_ms": 1200,
        "prompt_tokens": 1000,
        "completion_tokens": 50,
        "messages": 3,
        "tools": 10,
        "budget": BUDGET_1,
        "finish_reason": "tool_calls",
    },
    {"type": "tool_result", "round": 1, "tool": "grep", "ok": True, "duration_ms": 30, "chars": 200, "error": None},
    {"type": "tool_result", "round": 1, "tool": "read_file", "ok": False, "duration_ms": 10, "chars": 50, "error": "denied"},
    {
        "type": "llm_call",
        "round": 2,
        "ok": True,
        "model": "test-model",
        "latency_ms": 800,
        "prompt_tokens": 1500,
        "completion_tokens": 100,
        "messages": 5,
        "tools": 10,
        "budget": BUDGET_2,
        "finish_reason": "stop",
    },
    {
        "type": "run_end",
        "stop_reason": "completed",
        "rounds": 1,
        "duration_ms": 3000,
        "usage": {"prompt_tokens": 2500, "completion_tokens": 150, "total_tokens": 2650},
        "tool_calls": 2,
        "failed_tools": 1,
        "denied": 1,
    },
]


def test_summarize_counts_tokens_and_tools():
    summary = summarize(EVENTS)

    assert summary.runs == 1
    assert summary.llm_calls == 2
    assert summary.prompt_tokens == 2500
    assert summary.completion_tokens == 150
    assert summary.total_tokens == 2650

    assert summary.tool_calls == 2
    assert summary.tool_failures == 1
    assert summary.tool_success_rate == 0.5
    assert summary.denied == 1

    assert summary.tools["grep"].ok == 1
    assert summary.tools["read_file"].denied == 1
    assert summary.tools["read_file"].success_rate == 0.0


def test_summarize_reports_stop_reason_and_latency():
    summary = summarize(EVENTS)

    assert summary.stop_reasons["completed"] == 1
    assert summary.rounds == 1
    assert summary.duration_ms == 3000
    assert summary.llm_latency == [1200, 800]
    # 不插值、取较低位次：两个样本的 P50 就是较小的那个
    assert percentile(summary.llm_latency, 50) == 800
    assert percentile(summary.llm_latency, 95) == 1200
    assert summary.models["test-model"] == 2


def test_budget_average_finds_biggest_bucket():
    summary = summarize(EVENTS)

    average = summary.budget_average
    assert average["system"] == 500
    assert average["tool_result"] == 400  # (0 + 800) / 2
    assert summary.biggest_budget == "system"


def test_cost_is_opt_in():
    summary = summarize(EVENTS)
    assert summary.cost() == 0
    # 1 元/百万输入、2 元/百万输出
    assert summary.cost(price_in=1.0, price_out=2.0) == round(2500 / 1e6 + 300 / 1e6, 6)


def test_markdown_has_all_sections():
    md = summarize(EVENTS).to_markdown(price_in=1.0)

    for section in ("总览", "停止原因", "上下文归因", "工具质量"):
        assert section in md
    assert "test-model" in md
    assert "grep" in md
    assert "被策略拒绝" in md


def test_empty_trace_does_not_crash():
    summary = summarize([])
    assert summary.total_tokens == 0
    assert summary.to_markdown().startswith("# Trace 聚合")


def test_load_events_skips_bad_lines(tmp_path):
    target = tmp_path / "trace.jsonl"
    target.write_text(
        "\n".join(
            [
                json.dumps({"type": "run_start"}),
                "这不是 json",
                "",
                json.dumps({"type": "run_end", "stop_reason": "completed"}),
            ]
        ),
        encoding="utf-8",
    )

    events = load_events(target)
    assert [e["type"] for e in events] == ["run_start", "run_end"]


def test_cli_trace_outputs_markdown(tmp_path, capsys):
    target = tmp_path / "trace.jsonl"
    target.write_text("\n".join(json.dumps(e) for e in EVENTS), encoding="utf-8")

    code = main(["trace", str(target)])

    out = capsys.readouterr().out
    assert code == 0
    assert "# Trace 聚合" in out
    assert "grep" in out


def test_cli_trace_json_and_missing_file(tmp_path, capsys):
    target = tmp_path / "trace.jsonl"
    target.write_text(json.dumps(EVENTS[0]), encoding="utf-8")

    assert main(["trace", str(target), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["runs"] == 1

    assert main(["trace", str(tmp_path / "nope.jsonl")]) == 2
