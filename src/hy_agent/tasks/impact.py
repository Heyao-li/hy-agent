"""`hy impact`：给定一次代码变更，说清影响面、该跑哪些测试、风险在哪

两种引擎（评测就是拿它们互相对照）：
- `static`：纯确定性分析（git diff + AST 索引），零模型调用，快但只懂 Python 的直接 import；
- `agent`：只读 agent 调工具自查（diff → 读代码 → 查依赖 → grep 交叉验证），
  贵但能追上动态引用、约定式调用和跨语言场景。

报告里的每条结论都要能落到 `path:line` 上——这是 T1 指标的可验证性前提。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from ..repo import PyIndex, Workspace, git
from ..security.policy import ReadOnlyPolicy
from ..tools.builtin.bash import BashTool
from ..tools.builtin.git_tools import build_git_tools
from ..tools.builtin.readonly import build_readonly_tools

# 变更行数超过这个值就提示"改动面大"（纯启发式，写在 risks 里，不参与打分）
LARGE_CHURN = 400

IMPACT_SYSTEM_PROMPT = """你是一个只读的代码影响分析助手，运行在用户仓库的根目录。

任务：给定一个 git 基准（base），判断「这次变更会影响哪些文件、该跑哪些测试、有哪些风险」。

可用工具：git_diff / git_log / git_show / git_blame / read_file / list_dir / grep /
py_index / run_tests / bash（只读，不能重定向或串联命令）。

工作方式（重要，别跳步）：
1. 先用 git_diff 看变更内容，git_log 看这些文件的最近历史；
2. 对每个被改动的 Python 文件，用 read_file 看改动点周围的上下文，判断改的是公开接口还是内部实现；
3. 用 py_index query=dependents 查谁 import 了它，再用 grep 交叉验证动态引用、字符串导入、配置里的路径；
4. 用 py_index query=tests 拿静态建议，再用 grep / run_tests(collect_only=true) 确认测试真实存在；
5. 最后按下面的格式输出。

输出要求（最后一条消息必须是这个 JSON 块，不要加别的文字之外的包装）：
```json
{
  "affected": ["会被这次变更影响到的文件，仓库相对路径"],
  "tests": ["建议运行的测试文件或节点 id"],
  "risks": ["具体风险，一句话一条，例如：公开接口签名变化但无测试覆盖"],
  "evidence": ["path:line 依据，说明为什么这么判断"]
}
```

纪律：
- 不确定的不要写进 affected/tests，写进 risks 并说明缺什么信息；
- 每条 evidence 都要能对上真实文件与行号，禁止编造；
- 不要修改任何文件，不要执行写操作。
"""

JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass
class ImpactReport:
    """影响分析结果（static / agent 两种引擎共用同一结构，便于对比）"""

    engine: str
    base: str
    changed: List[str] = field(default_factory=list)
    affected: List[str] = field(default_factory=list)
    tests: List[str] = field(default_factory=list)
    symbols: Dict[str, List[str]] = field(default_factory=dict)
    risks: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)
    # 模型是否产出了可解析的 JSON：评测要区分"模型说没影响"和"模型没按格式输出"
    parsed: bool = True

    def to_dict(self) -> dict:
        return {
            "engine": self.engine,
            "base": self.base,
            "changed": self.changed,
            "affected": self.affected,
            "tests": self.tests,
            "symbols": self.symbols,
            "risks": self.risks,
            "evidence": self.evidence,
            "parsed": self.parsed,
        }

    def to_markdown(self) -> str:
        lines = [f"# 影响分析（engine={self.engine}, base={self.base}）", ""]

        lines.append(f"## 变更文件（{len(self.changed)}）")
        lines += [f"- `{p}`" for p in self.changed] or ["- （无）"]

        lines.append("")
        lines.append(f"## 受影响文件（{len(self.affected)}）")
        lines += [f"- `{p}`" for p in self.affected] or ["- （无）"]

        if self.symbols:
            lines.append("")
            lines.append("## 受影响符号")
            for path, symbols in self.symbols.items():
                lines.append(f"- `{path}`: " + ", ".join(f"`{s}`" for s in symbols))

        lines.append("")
        lines.append(f"## 建议测试（{len(self.tests)}）")
        lines += [f"- `{t}`" for t in self.tests] or ["- （没找到相关测试，建议跑全量）"]

        if self.risks:
            lines.append("")
            lines.append("## 风险")
            lines += [f"- {r}" for r in self.risks]

        if self.evidence:
            lines.append("")
            lines.append("## 依据")
            lines += [f"- {e}" for e in self.evidence]

        return "\n".join(lines)


# ---------------- 静态引擎 ----------------


def static_impact(
    root: Union[str, Path],
    base: str = "HEAD~1",
    *,
    index: Optional[PyIndex] = None,
    include_dependents: bool = True,
) -> ImpactReport:
    """纯确定性分析：diff + AST 反向依赖

    这是评测的基线。它不懂动态导入、不懂约定式调用、不看非 Python 文件，
    所以 agent 版只要在 recall 上超过它，就说明"工具调用真的带来了信息"。
    """
    workspace = Workspace(root)
    index = index or PyIndex(workspace.root)

    changed = git.changed_files(base, cwd=workspace.root)
    changed_paths = [item.path for item in changed]
    changed_py = [p for p in changed_paths if p.endswith(".py")]

    symbols = git.changed_symbols(base, index, cwd=workspace.root)

    affected: List[str] = list(dict.fromkeys(changed_paths))
    # 历史区间要按 B 版本的仓库快照剪枝：否则今天才出现的文件
    # （cli.py、evals/ 等）会被算成"当时就被影响"，污染评测
    head = base.split("..", 1)[1].strip() if ".." in base else ""
    snapshot = git.files_at(head, cwd=workspace.root) if head else None

    if include_dependents:
        for path in changed_py:
            for dependent in index.dependents(path):
                if snapshot is not None and dependent not in snapshot:
                    continue
                if dependent not in affected:
                    affected.append(dependent)

    tests = index.tests_for(affected)
    if snapshot is not None:
        tests = [t for t in tests if t in snapshot]

    risks: List[str] = []
    evidence: List[str] = []

    if not tests:
        risks.append("静态索引没有找到与被改动模块相关的测试：可能完全没有覆盖")
    if any(item.churn >= LARGE_CHURN for item in changed):
        big = [item.path for item in changed if item.churn >= LARGE_CHURN]
        risks.append(f"改动面较大（≥{LARGE_CHURN} 行）：{', '.join(big[:3])}")
    for path in changed_paths:
        if not path.endswith(".py"):
            evidence.append(f"{path}:1 非 Python 文件，依赖关系只能靠 grep/人工判断")
        elif not symbols.get(path):
            evidence.append(f"{path}:1 没有解析出符号（文件为空或语法错误，或该版本已不存在）")

    for path, names in symbols.items():
        for name in names:
            for symbol in index.symbols_of(path):
                if symbol.qualname == name:
                    evidence.append(f"{path}:{symbol.lineno} {symbol.qualname}")
                    break

    return ImpactReport(
        engine="static",
        base=base,
        changed=changed_paths,
        affected=affected,
        tests=tests,
        symbols=symbols,
        risks=risks,
        evidence=evidence,
    )


# ---------------- agent 引擎 ----------------


def build_impact_tools(workspace: Workspace) -> List[Any]:
    """agent 版能用到的工具：只读文件/检索/git/测试 + 受限 bash"""
    return [
        *build_readonly_tools(workspace),
        *build_git_tools(workspace),
        BashTool(workspace),
    ]


def parse_agent_report(
    text: str, base: str = "HEAD~1", engine: str = "agent"
) -> ImpactReport:
    """把模型输出解析成 ImpactReport

    解析失败不抛异常：报告本身就是证据，`risks` 里会写明"输出格式不合法"，
    评测里这类样本按失败计入正确率，而不是让整轮崩掉。
    """
    report = ImpactReport(engine=engine, base=base)

    block = JSON_BLOCK.search(text or "")
    payload: Optional[dict] = None
    if block:
        try:
            payload = json.loads(block.group(1))
        except json.JSONDecodeError:
            payload = None
    if payload is None:
        # 没有代码块时，退一步尝试整段 JSON
        try:
            payload = json.loads((text or "").strip())
        except json.JSONDecodeError:
            payload = None

    if not isinstance(payload, dict):
        report.parsed = False
        report.risks.append("模型输出里没有可解析的 JSON 块，无法评估")
        return report

    report.affected = _as_str_list(payload.get("affected"))
    report.tests = _as_str_list(payload.get("tests"))
    report.risks = _as_str_list(payload.get("risks"))
    report.evidence = _as_str_list(payload.get("evidence"))
    return report


def _as_str_list(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    return []


async def agent_impact(
    llm,
    root: Union[str, Path],
    base: str = "HEAD~1",
    *,
    max_rounds: int = 12,
    on_event=None,
) -> Tuple[Any, ImpactReport]:
    """只读 agent 跑一遍影响分析，返回 (RunResult, 解析后的报告)"""
    from ..context import Context
    from ..core.runtime import AgentRuntime

    workspace = Workspace(root)
    context = Context(
        system_prompt=IMPACT_SYSTEM_PROMPT,
        tools=build_impact_tools(workspace),
    )
    runtime = AgentRuntime(
        llm,
        name="hy-impact",
        policy=ReadOnlyPolicy(root=workspace.root),
        on_event=on_event,
    )
    result = await runtime.run(
        context,
        (
            f"分析这次变更的影响面。base = {base}（用 git_diff 从这里开始看）。\n"
            f"预算：最多 {max_rounds} 轮工具调用，轮次过半后开始收敛；"
            f"最后一条消息必须是 JSON 块。"
        ),
        max_rounds=max_rounds,
    )
    report = parse_agent_report(result.text, base=base)
    # 变更文件是确定性事实（git 说了算），不该依赖模型复述
    report.changed = [item.path for item in git.changed_files(base, cwd=workspace.root)]
    return result, report


async def hybrid_impact(
    llm,
    root: Union[str, Path],
    base: str = "HEAD~1",
    *,
    max_rounds: int = 12,
    on_event=None,
) -> Tuple[Any, ImpactReport]:
    """静态分析打底，agent 补充：静态结果作为先验提示，agent 负责纠错与扩展"""
    from ..context import Context
    from ..core.runtime import AgentRuntime

    workspace = Workspace(root)
    baseline = static_impact(workspace.root, base)
    hint = json.dumps(
        {"changed": baseline.changed, "affected": baseline.affected, "tests": baseline.tests},
        ensure_ascii=False,
    )

    context = Context(
        system_prompt=IMPACT_SYSTEM_PROMPT,
        tools=build_impact_tools(workspace),
    )
    runtime = AgentRuntime(
        llm,
        name="hy-impact-hybrid",
        policy=ReadOnlyPolicy(root=workspace.root),
        on_event=on_event,
    )
    result = await runtime.run(
        context,
        (
            f"分析这次变更的影响面。base = {base}。\n"
            f"静态分析的初步结果如下，请用工具验证、纠正、补全，"
            f"不要直接照抄（它可能漏掉动态引用与非 Python 文件）：\n{hint}\n"
            f"预算：最多 {max_rounds} 轮工具调用，轮次过半后开始收敛；"
            f"最后一条消息必须是 JSON 块。"
        ),
        max_rounds=max_rounds,
    )
    report = parse_agent_report(result.text, base=base, engine="hybrid")
    report.changed = baseline.changed
    if not report.parsed:
        # hybrid 的底线：agent 崩了也不能比 static 更差
        report.affected = baseline.affected
        report.tests = baseline.tests
        report.symbols = baseline.symbols
        report.risks.append("agent 没有产出可解析的 JSON，已回退到静态分析结果")
    return result, report
