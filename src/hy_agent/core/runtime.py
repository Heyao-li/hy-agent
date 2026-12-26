"""Agent 运行时：工具循环的唯一实现

与旧的 `Agent.run_tool_loop` 相比，这里显式管理：
- 停止原因（StopReason）：区分模型失败 / 工具连续失败 / 轮次超限 / 正常结束
- 单工具超时与结果截断：一条命令卡住或输出 5 万字符，不会拖垮整轮
- 权限策略：工具执行前统一检查（v0.1 用只读策略给 bash 兜底）
- 事件流：每次 LLM 调用与工具调用都留痕，供 trace / 评测使用
- 历史写入时机：先落 user 消息，失败的一轮也不会丢输入

Agent 只负责装配，循环本身在这里。
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from .llm import LLM
from .logger import get_logger

logger = get_logger(__name__)

DEFAULT_MAX_ROUNDS = 20
DEFAULT_TOOL_TIMEOUT = 30.0
DEFAULT_MAX_RESULT_CHARS = 8000

FALLBACK_EMPTY = "未获取到模型回复"
FALLBACK_TOOL_FAILURES = "工具调用连续失败,请稍后重试或换个问法"

# 最后一轮前的强制收敛提醒：不加它，模型会一路探索到轮次用尽、一个字都不交
CONVERGE_NUDGE = (
    "工具轮次即将用尽。下一轮必须直接给出最终答案（按要求的 JSON 块），"
    "不要再调用任何工具；信息不足就写进 risks。"
)


def _preview(value: Any, limit: int = 200) -> str:
    """把模型输出/工具参数压成一行预览，供 trace 诊断用（不参与任何判断）。"""
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "…"


class StopReason(str, Enum):
    """一轮运行的结束原因（评测靠它区分失败类型）"""

    COMPLETED = "completed"
    MAX_ROUNDS = "max_rounds"
    LLM_ERROR = "llm_error"
    TOOL_FAILURES = "tool_failures"
    EMPTY_RESPONSE = "empty_response"


@dataclass
class StepRecord:
    """一次工具调用的记录"""

    round: int
    tool: str
    ok: bool
    duration_ms: int
    chars: int
    error: Optional[str] = None  # denied / timeout / exception

    def to_dict(self) -> Dict[str, Any]:
        return {
            "round": self.round,
            "tool": self.tool,
            "ok": self.ok,
            "duration_ms": self.duration_ms,
            "chars": self.chars,
            "error": self.error,
        }


@dataclass
class RunResult:
    """一次运行的完整结果（替代只返回裸字符串）"""

    text: str
    stop_reason: StopReason
    rounds: int = 0
    steps: List[StepRecord] = field(default_factory=list)
    usage: Dict[str, int] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)
    # 完整对话（system/user/assistant/tool），用于事后审阅"模型到底看到了什么、说了什么"
    messages: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def tool_failures(self) -> int:
        return sum(1 for step in self.steps if not step.ok)

    @property
    def denied(self) -> int:
        return sum(1 for step in self.steps if step.error == "denied")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "stop_reason": self.stop_reason.value,
            "rounds": self.rounds,
            "usage": dict(self.usage),
            "steps": [step.to_dict() for step in self.steps],
        }


EventHook = Callable[[Dict[str, Any]], None]


class AgentRuntime:
    """执行"调用模型 → 执行工具 → 回填结果"的循环"""

    def __init__(
        self,
        llm: LLM,
        *,
        name: str = "agent",
        tool_timeout: float = DEFAULT_TOOL_TIMEOUT,
        max_result_chars: int = DEFAULT_MAX_RESULT_CHARS,
        policy: Any = None,
        on_event: Optional[EventHook] = None,
    ):
        self.llm = llm
        self.name = name
        self.tool_timeout = tool_timeout
        self.max_result_chars = max_result_chars
        self.policy = policy
        self.on_event = on_event

    # ---------------- 主循环 ----------------

    async def run(
        self,
        context,
        input_text: str,
        *,
        tool_retries: int = 3,
        max_rounds: Optional[int] = None,
    ) -> RunResult:
        max_rounds = max_rounds or DEFAULT_MAX_ROUNDS
        events: List[Dict[str, Any]] = []
        steps: List[StepRecord] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

        self._emit(events, "run_start", input=input_text, name=self.name)

        await context.prepare_all()
        call = await context.build_call(input_text)
        # 先写 user 消息：中途失败也不会丢掉这一轮输入
        context.add_message("user", input_text)

        messages = call.messages
        tools = call.tools
        registry = context.build_tools_registry()

        rounds = 0
        llm_failures = 0
        tool_failures = 0
        nudged = False
        text = ""
        stop_reason = StopReason.EMPTY_RESPONSE
        run_started = time.monotonic()

        while True:
            # 记录"这次请求长什么样"：token 花在 system / 工具 / 历史 / 当前输入 各多少
            budget = {}
            try:
                # 局部导入：core ↔ context 存在潜在环，放到运行期再解析
                from ..context.budget import budget_report

                budget = budget_report(messages, tools).categories
            except Exception:  # 归因失败不能影响主流程
                budget = {}

            started_call = time.monotonic()
            response = await self.llm.chat(messages, tools=tools)
            latency_ms = int((time.monotonic() - started_call) * 1000)
            call_usage = (response or {}).get("usage") or {}

            tool_calls = (response or {}).get("tool_calls")
            # 记录模型这一轮"说了什么、想调什么"：没有它，trace 只能看到结果，看不到动机
            self._emit(
                events,
                "llm_call",
                round=rounds + 1,
                ok=bool(response),
                model=getattr(self.llm, "model", ""),
                latency_ms=latency_ms,
                prompt_tokens=int(call_usage.get("prompt_tokens") or 0),
                completion_tokens=int(call_usage.get("completion_tokens") or 0),
                messages=len(messages),
                tools=len(tools) if tools else 0,
                budget=budget,
                finish_reason=(response or {}).get("finish_reason"),
                content=_preview((response or {}).get("content")),
                tool_names=[str(tc.get("name")) for tc in (tool_calls or [])],
            )

            if not response:
                llm_failures += 1
                if llm_failures >= tool_retries:
                    stop_reason = StopReason.LLM_ERROR
                    break
                continue

            self._add_usage(usage, response.get("usage"))

            if not tool_calls:
                text = (response.get("content") or "").strip()
                stop_reason = StopReason.COMPLETED if text else StopReason.EMPTY_RESPONSE
                break

            if not tools:
                # 模型想调工具但本次调用没提供工具：直接采用它给出的文本
                text = (response.get("content") or "").strip()
                stop_reason = StopReason.COMPLETED if text else StopReason.EMPTY_RESPONSE
                break

            if rounds >= max_rounds:
                stop_reason = StopReason.MAX_ROUNDS
                break
            rounds += 1

            messages.append(response["message"])
            round_failed = False
            for tool_call in tool_calls:
                content, step = await self._execute_tool(
                    registry, tool_call, round_no=rounds, events=events
                )
                steps.append(step)
                if not step.ok:
                    round_failed = True
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.get("id"),
                        "content": content,
                    }
                )

            if round_failed:
                tool_failures += 1
                if tool_failures >= tool_retries:
                    stop_reason = StopReason.TOOL_FAILURES
                    text = FALLBACK_TOOL_FAILURES
                    break
                continue

            tool_failures = 0

            # 倒数第二轮结束时提醒收敛：真实跑里模型会在 12 轮内一路探索、最后不交答案
            if not nudged and rounds == max_rounds - 1:
                messages.append({"role": "user", "content": CONVERGE_NUDGE})
                nudged = True

        if not text:
            text = FALLBACK_EMPTY
        context.add_message("assistant", text)

        result = RunResult(
            text=text,
            stop_reason=stop_reason,
            rounds=rounds,
            steps=steps,
            usage=usage,
            events=events,
            messages=list(messages),
        )
        self._emit(
            events,
            "run_end",
            stop_reason=stop_reason.value,
            rounds=rounds,
            duration_ms=int((time.monotonic() - run_started) * 1000),
            usage=usage,
            tool_calls=len(steps),
            failed_tools=sum(1 for step in steps if not step.ok),
            denied=sum(1 for step in steps if step.error == "denied"),
        )
        logger.info(
            f"Agent(name={self.name}) 结束 | reason={stop_reason.value} "
            f"| rounds={rounds} | tools={len(steps)} | tokens={usage['total_tokens']}"
        )
        return result

    # ---------------- 工具执行 ----------------

    async def _execute_tool(
        self,
        registry,
        tool_call: Dict[str, Any],
        *,
        round_no: int,
        events: List[Dict[str, Any]],
    ) -> tuple[str, StepRecord]:
        name = tool_call.get("name") or "unknown"
        arguments = tool_call.get("arguments") or {}
        started = time.monotonic()

        if self.policy is not None:
            decision = self.policy.check(name, arguments)
            if not decision.allow:
                content = f"工具 {name} 被权限策略拒绝: {decision.reason}"
                return content, self._step(
                    round_no, name, False, started, content,
                    error="denied", events=events, args=arguments,
                )

        try:
            raw = await asyncio.wait_for(
                registry.execute_tool(name, arguments), timeout=self.tool_timeout
            )
            text = raw if isinstance(raw, str) else str(raw)
            content = self._truncate(text)
            return content, self._step(
                round_no, name, True, started, content,
                error=None, events=events, args=arguments,
            )
        except asyncio.TimeoutError:
            content = f"工具 {name} 执行超时（>{self.tool_timeout:g}s），请缩小任务范围后重试"
            return content, self._step(
                round_no, name, False, started, content,
                error="timeout", events=events, args=arguments,
            )
        except Exception as e:  # noqa: BLE001 - 报错要回填给模型，不能中断整轮
            content = f"工具 {name} 执行失败(报错信息请参考以下内容修正后再试):\n{e}"
            return content, self._step(
                round_no, name, False, started, content,
                error="exception", events=events, args=arguments,
            )

    def _step(
        self,
        round_no: int,
        name: str,
        ok: bool,
        started: float,
        content: str,
        *,
        error: Optional[str],
        events: List[Dict[str, Any]],
        args: Optional[Dict[str, Any]] = None,
    ) -> StepRecord:
        duration_ms = int((time.monotonic() - started) * 1000)
        step = StepRecord(
            round=round_no,
            tool=name,
            ok=ok,
            duration_ms=duration_ms,
            chars=len(content),
            error=error,
        )
        self._emit(
            events,
            "tool_result",
            round=round_no,
            tool=name,
            ok=ok,
            duration_ms=duration_ms,
            chars=step.chars,
            error=error,
            # 参数是诊断"为什么调错/为什么绕圈"的唯一线索
            args=_preview(json.dumps(args or {}, ensure_ascii=False), 300),
        )
        return step

    # ---------------- 辅助 ----------------

    def _truncate(self, text: str) -> str:
        if len(text) <= self.max_result_chars:
            return text
        omitted = len(text) - self.max_result_chars
        return (
            text[: self.max_result_chars]
            + f"\n…[结果被截断，省略 {omitted} 字符；如需完整内容请缩小查询范围]"
        )

    @staticmethod
    def _add_usage(total: Dict[str, int], usage: Optional[Dict[str, Any]]) -> None:
        if not usage:
            return
        for key in total:
            try:
                total[key] += int(usage.get(key) or 0)
            except (TypeError, ValueError):
                continue

    def _emit(self, events: List[Dict[str, Any]], event_type: str, **payload: Any) -> None:
        record = {"type": event_type, **payload}
        events.append(record)
        if self.on_event is not None:
            try:
                self.on_event(record)
            except Exception:  # 事件钩子不能影响主流程
                pass
