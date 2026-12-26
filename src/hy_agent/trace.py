"""Trace 聚合：把一次运行的事件流变成一张能读的表

为什么不直接上 Jaeger / SigNoz：这两者解决的是"多实例、跨服务、找人"的问题；
现在要回答的是"这次 run 贵在哪、慢在哪、败在哪"，一张表比一棵 span 树更快。
但**字段名按 OpenTelemetry GenAI 语义约定命名**（`gen_ai.request.model`、
`gen_ai.usage.input_tokens` 一类，该约定仍在演进），将来接后端只需加 exporter。

输入：`hy impact --engine agent --trace traces/xxx.jsonl` 产出的 jsonl 事件流。
输出：Markdown 表格（总览 / stop_reason 分布 / 每轮 token / 工具质量）。
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

CATEGORIES = ("system", "tools", "history", "tool_result", "current_input")


@dataclass
class ToolStat:
    """单个工具的调用质量"""

    calls: int = 0
    ok: int = 0
    denied: int = 0
    timeouts: int = 0
    exceptions: int = 0
    chars: int = 0
    durations: List[int] = field(default_factory=list)

    @property
    def failures(self) -> int:
        return self.calls - self.ok

    @property
    def success_rate(self) -> float:
        return self.ok / self.calls if self.calls else 0.0

    @property
    def avg_chars(self) -> float:
        return self.chars / self.calls if self.calls else 0.0

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "ok": self.ok,
            "success_rate": round(self.success_rate, 4),
            "denied": self.denied,
            "timeouts": self.timeouts,
            "exceptions": self.exceptions,
            "avg_chars": round(self.avg_chars, 1),
            "p50_ms": percentile(self.durations, 50),
            "p95_ms": percentile(self.durations, 95),
        }


@dataclass
class TraceSummary:
    """一份 trace 的聚合结果（可跨多个 run）"""

    runs: int = 0
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    rounds: int = 0
    duration_ms: int = 0
    stop_reasons: Counter = field(default_factory=Counter)
    llm_latency: List[int] = field(default_factory=list)
    tools: Dict[str, ToolStat] = field(default_factory=dict)
    models: Counter = field(default_factory=Counter)
    budgets: List[dict] = field(default_factory=list)

    # ---------------- 派生指标 ----------------

    @property
    def tool_calls(self) -> int:
        return sum(stat.calls for stat in self.tools.values())

    @property
    def tool_failures(self) -> int:
        return sum(stat.failures for stat in self.tools.values())

    @property
    def tool_success_rate(self) -> float:
        return (
            (self.tool_calls - self.tool_failures) / self.tool_calls
            if self.tool_calls
            else 0.0
        )

    @property
    def denied(self) -> int:
        return sum(stat.denied for stat in self.tools.values())

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def budget_average(self) -> Dict[str, float]:
        """每轮各类的平均 token（回答"上下文到底被谁占着"）"""
        if not self.budgets:
            return {}
        totals = {name: 0 for name in CATEGORIES}
        for budget in self.budgets:
            for name in CATEGORIES:
                totals[name] += int(budget.get(name) or 0)
        return {name: round(value / len(self.budgets), 1) for name, value in totals.items()}

    @property
    def biggest_budget(self) -> Optional[str]:
        average = self.budget_average
        if not average or not any(average.values()):
            return None
        return max(average, key=average.get)

    def cost(self, price_in: float = 0.0, price_out: float = 0.0) -> float:
        """按每百万 token 的单价估算成本（默认 0，不做假设）"""
        return round(
            self.prompt_tokens / 1e6 * price_in + self.completion_tokens / 1e6 * price_out, 6
        )

    def to_dict(self) -> dict:
        return {
            "runs": self.runs,
            "llm_calls": self.llm_calls,
            "rounds": self.rounds,
            "duration_ms": self.duration_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "stop_reasons": dict(self.stop_reasons),
            "models": dict(self.models),
            "llm_latency_p50": percentile(self.llm_latency, 50),
            "llm_latency_p95": percentile(self.llm_latency, 95),
            "tool_calls": self.tool_calls,
            "tool_success_rate": round(self.tool_success_rate, 4),
            "denied": self.denied,
            "budget_average": self.budget_average,
            "tools": {name: stat.to_dict() for name, stat in self.tools.items()},
        }

    # ---------------- 渲染 ----------------

    def to_markdown(self, price_in: float = 0.0, price_out: float = 0.0) -> str:
        lines: List[str] = ["# Trace 聚合", ""]

        lines += ["## 总览", "", "| 指标 | 值 |", "|---|---|"]
        lines.append(f"| run 数 | {self.runs} |")
        lines.append(f"| LLM 调用 / 工具轮次 | {self.llm_calls} / {self.rounds} |")
        lines.append(f"| 工具调用（成功率） | {self.tool_calls}（{self.tool_success_rate:.0%}） |")
        lines.append(f"| 被策略拒绝 | {self.denied} |")
        lines.append(
            f"| token（prompt / completion / 合计） | {self.prompt_tokens} / "
            f"{self.completion_tokens} / {self.total_tokens} |"
        )
        lines.append(
            f"| LLM 延迟 P50 / P95 | {percentile(self.llm_latency, 50)} / "
            f"{percentile(self.llm_latency, 95)} ms |"
        )
        if len(self.tools) and self.tool_calls:
            slowest = max(
                self.tools.items(), key=lambda item: percentile(item[1].durations, 95)
            )
            lines.append(
                f"| 最慢工具（P95） | {slowest[0]}：{percentile(slowest[1].durations, 95)} ms |"
            )
        lines.append(f"| 端到端耗时 | {self.duration_ms} ms |")
        if price_in or price_out:
            lines.append(f"| 估算成本 | {self.cost(price_in, price_out):.6f} |")
        if self.models:
            models = ", ".join(f"{name}×{count}" for name, count in self.models.items())
            lines.append(f"| 模型 | {models} |")

        if self.stop_reasons:
            lines += ["", "## 停止原因", "", "| 原因 | 次数 |", "|---|---|"]
            for reason, count in self.stop_reasons.most_common():
                lines.append(f"| {reason} | {count} |")

        average = self.budget_average
        if average:
            total = sum(average.values()) or 1
            lines += [
                "",
                f"## 上下文归因（每轮平均，最大项：{self.biggest_budget}）",
                "",
                "| 类别 | 平均 token | 占比 |",
                "|---|---|---|",
            ]
            for name in CATEGORIES:
                lines.append(f"| {name} | {average[name]:g} | {average[name] / total:.1%} |")

        if self.tools:
            lines += [
                "",
                "## 工具质量",
                "",
                "| 工具 | 调用 | 成功率 | 拒绝 | 超时 | 异常 | 平均字符 | P50 | P95 |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
            for name, stat in sorted(
                self.tools.items(), key=lambda item: item[1].calls, reverse=True
            ):
                lines.append(
                    f"| {name} | {stat.calls} | {stat.success_rate:.0%} | {stat.denied} | "
                    f"{stat.timeouts} | {stat.exceptions} | {stat.avg_chars:.0f} | "
                    f"{percentile(stat.durations, 50)} | {percentile(stat.durations, 95)} |"
                )

        return "\n".join(lines)


def format_timeline(events: Iterable[dict]) -> str:
    """按时间顺序展开事件流：每轮模型说了什么、想调什么、工具回了什么

    聚合表回答"贵在哪"，时间线回答"它到底干了什么"——诊断跑偏必须看这个。
    旧事件流没有 content/tool_names/args 字段，这里会显示"（未记录）"，不报错。
    """
    lines: List[str] = ["# 事件时间线", ""]
    rounds = 0

    for event in events or []:
        kind = event.get("type")

        if kind == "run_start":
            lines += [
                "## run_start",
                "",
                f"- agent：`{event.get('name')}`",
                f"- 输入：{event.get('input')}",
                "",
            ]

        elif kind == "llm_call":
            rounds += 1
            lines.append(f"## 第 {rounds} 轮 · LLM")
            lines.append("")
            lines.append(
                f"- token：prompt {event.get('prompt_tokens')} / completion "
                f"{event.get('completion_tokens')} · 延迟 {event.get('latency_ms')} ms · "
                f"finish={event.get('finish_reason')}"
            )
            content = event.get("content")
            if content:
                lines.append(f"- 模型说：{content}")
            elif "content" in event:
                lines.append("- 模型说：（没有文本，只发了工具调用）")
            else:
                lines.append("- 模型说：（旧事件流未记录）")
            names = event.get("tool_names") or []
            if names:
                lines.append("- 想调：" + "、".join(f"`{name}`" for name in names))
            lines.append("")

        elif kind == "tool_result":
            status = "ok" if event.get("ok") else str(event.get("error") or "失败")
            args = event.get("args")
            lines.append(
                f"- ← `{event.get('tool')}` {status} · {event.get('chars')} 字符 · "
                f"{event.get('duration_ms')} ms · 参数 `{args if args else '（未记录）'}`"
            )

        elif kind == "run_end":
            lines += [
                "",
                "## run_end",
                "",
                f"- stop_reason=`{event.get('stop_reason')}` · rounds={event.get('rounds')} · "
                f"工具调用={event.get('tool_calls')} · 失败={event.get('failed_tools')} · "
                f"token={event.get('usage')}",
            ]

    return "\n".join(lines)


def percentile(values: Iterable[int], q: float) -> int:
    """整数百分位（空列表返回 0；不插值，取最近位次）"""
    items = sorted(values or [])
    if not items:
        return 0
    index = min(len(items) - 1, max(0, int(round((q / 100) * (len(items) - 1)))))
    return items[index]


def summarize(events: Iterable[dict]) -> TraceSummary:
    """把事件流聚合成 TraceSummary（对未知事件类型宽容跳过）"""
    summary = TraceSummary()

    for event in events or []:
        kind = event.get("type")

        if kind == "run_start":
            summary.runs += 1

        elif kind == "llm_call":
            summary.llm_calls += 1
            summary.prompt_tokens += int(event.get("prompt_tokens") or 0)
            summary.completion_tokens += int(event.get("completion_tokens") or 0)
            latency = int(event.get("latency_ms") or 0)
            if latency:
                summary.llm_latency.append(latency)
            if event.get("model"):
                summary.models[event["model"]] += 1
            if event.get("budget"):
                summary.budgets.append(event["budget"])

        elif kind == "tool_result":
            name = str(event.get("tool") or "?")
            stat = summary.tools.setdefault(name, ToolStat())
            stat.calls += 1
            if event.get("ok"):
                stat.ok += 1
            error = event.get("error")
            if error == "denied":
                stat.denied += 1
            elif error == "timeout":
                stat.timeouts += 1
            elif error == "exception":
                stat.exceptions += 1
            stat.chars += int(event.get("chars") or 0)
            stat.durations.append(int(event.get("duration_ms") or 0))

        elif kind == "run_end":
            summary.rounds += int(event.get("rounds") or 0)
            summary.duration_ms += int(event.get("duration_ms") or 0)
            reason = event.get("stop_reason")
            if reason:
                summary.stop_reasons[str(reason)] += 1

    return summary


def load_events(path: Union[str, Path]) -> List[dict]:
    """读取 jsonl 事件流（跳过坏行，不让一条脏数据毁掉整份报告）"""
    events: List[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events
