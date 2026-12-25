"""Token 归因：没有它，所有"优化"都是感觉

一件事只做一件事：把一次调用的 messages 拆成
`system / tools / history / tool_result / current_input` 五类，
给出各类 token 估算与占比。后续所有压缩实验的"省了多少"都由它测量。

估算规则（s01 的校准表就放在这里，改权重必须同步改这张表）：
- 中日韩字符：约 1 字符 = 1 token
- 其他字符（英文/代码/JSON）：约 4 字符 = 1 token
- 每条消息额外 +4 token 的结构开销

这是估算，不是计费。真实数字来自 API 返回的 usage，
两者同时记录，才能算出「估算误差率」——那本身就是 s01 的实验指标。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

# 权重表：改这里必须同步改 docs 里的校准数据
CJK_TOKENS_PER_CHAR = 1.0
OTHER_CHARS_PER_TOKEN = 4.0
MESSAGE_OVERHEAD = 4

CATEGORIES = ("system", "tools", "history", "tool_result", "current_input")


def is_cjk(char: str) -> bool:
    code = ord(char)
    return (
        0x4E00 <= code <= 0x9FFF      # 基本汉字
        or 0x3400 <= code <= 0x4DBF   # 扩展 A
        or 0x3040 <= code <= 0x30FF   # 日文假名
        or 0xAC00 <= code <= 0xD7AF   # 韩文
        or 0xFF00 <= code <= 0xFFEF   # 全角标点
        or 0x3000 <= code <= 0x303F   # 中文标点
    )


def estimate_tokens(text: Any) -> int:
    """粗略估算文本 token 数（中文按字、英文按 4 字符）"""
    if text is None:
        return 0
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    if not text:
        return 0
    cjk = sum(1 for ch in text if is_cjk(ch))
    other = len(text) - cjk
    return int(cjk * CJK_TOKENS_PER_CHAR + other / OTHER_CHARS_PER_TOKEN) + 1


@dataclass
class MessageBudget:
    """单条消息的归因结果"""

    index: int
    role: str
    category: str
    tokens: int
    chars: int

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "role": self.role,
            "category": self.category,
            "tokens": self.tokens,
            "chars": self.chars,
        }


@dataclass
class BudgetReport:
    """一次调用的 token 预算报告"""

    categories: Dict[str, int] = field(default_factory=dict)
    messages: List[MessageBudget] = field(default_factory=list)
    tools_chars: int = 0

    @property
    def total(self) -> int:
        return sum(self.categories.values())

    def share(self, category: str) -> float:
        return self.categories.get(category, 0) / self.total if self.total else 0.0

    def to_dict(self) -> dict:
        return {
            "total_tokens": self.total,
            "categories": dict(self.categories),
            "shares": {k: round(self.share(k), 4) for k in self.categories},
            "tools_chars": self.tools_chars,
            "messages": [m.to_dict() for m in self.messages],
        }

    def to_markdown(self) -> str:
        lines = ["| 类别 | token 估算 | 占比 |", "|---|---|---|"]
        for category in CATEGORIES:
            tokens = self.categories.get(category, 0)
            lines.append(f"| {category} | {tokens} | {self.share(category):.1%} |")
        lines.append(f"| **合计** | **{self.total}** | 100.0% |")
        return "\n".join(lines)


def classify(messages: Iterable[dict]) -> List[MessageBudget]:
    """给每条消息打上归属类别

    - `system`：系统提示词
    - `tool_result`：role=tool，工具输出（压缩时最先动的部分）
    - `current_input`：最后一条 user 消息，也就是"这次到底在问什么"
    - `history`：其余历史消息（含 assistant 的工具调用请求）
    """
    items = [m for m in messages]
    last_user = -1
    for i, message in enumerate(items):
        if message.get("role") == "user":
            last_user = i

    result: List[MessageBudget] = []
    for i, message in enumerate(items):
        role = str(message.get("role") or "?")
        if role == "system":
            category = "system"
        elif role == "tool":
            category = "tool_result"
        elif role == "user" and i == last_user:
            category = "current_input"
        else:
            category = "history"

        content = message.get("content")
        chars = len(content) if isinstance(content, str) else len(
            json.dumps(content, ensure_ascii=False) if content is not None else ""
        )
        tokens = estimate_tokens(content) + MESSAGE_OVERHEAD
        if message.get("tool_calls"):
            tokens += estimate_tokens(message["tool_calls"])

        result.append(
            MessageBudget(index=i, role=role, category=category, tokens=tokens, chars=chars)
        )
    return result


def budget_report(messages: Iterable[dict], tools: Optional[List[dict]] = None) -> BudgetReport:
    """生成预算报告：消息按类别归因，工具 schema 单独归到 tools"""
    breakdown = classify(messages)
    categories = {name: 0 for name in CATEGORIES}
    for item in breakdown:
        categories[item.category] += item.tokens

    tools_chars = 0
    if tools:
        tools_chars = len(json.dumps(tools, ensure_ascii=False))
        categories["tools"] = estimate_tokens(tools) + len(tools) * MESSAGE_OVERHEAD

    return BudgetReport(
        categories=categories, messages=breakdown, tools_chars=tools_chars
    )
