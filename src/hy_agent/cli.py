"""`hy` 命令行入口

v0.1 只有一个子命令：`hy impact`。
其余命令（ask / nightly）在后续版本按产品路线加入，不提前挖空壳。

用法：
    uv run hy impact --base HEAD~1
    uv run hy impact --base HEAD~1 --engine agent
    uv run hy impact --base HEAD~1 --json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import List, Optional

from .repo import GitError, repo_root

ENGINES = ("static", "agent", "hybrid")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hy",
        description="hy —— 只读的代码影响分析 agent",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    impact = sub.add_parser("impact", help="分析一次变更的影响面、建议测试与风险")
    impact.add_argument(
        "--base", default="HEAD~1", help="对比基准（默认 HEAD~1，也可传 sha 或分支）"
    )
    impact.add_argument(
        "--root", default=None, help="仓库路径（默认自动向上找 git 根目录）"
    )
    impact.add_argument(
        "--engine",
        default="static",
        choices=ENGINES,
        help="static=纯静态基线，agent=只读 agent，hybrid=静态打底+agent 校验",
    )
    impact.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    impact.add_argument(
        "--trace", default=None, help="把 agent 事件流写到这个 jsonl 文件（同时写同名 .md 对话记录）"
    )
    impact.add_argument("--max-rounds", type=int, default=12, help="agent 最大工具轮次")

    trace = sub.add_parser(
        "trace", help="聚合 jsonl 事件流：成本 / 延迟 / 工具质量 / 上下文归因"
    )
    trace.add_argument("path", help="事件流文件（hy impact --trace 产出的 jsonl）")
    trace.add_argument(
        "--events", action="store_true", help="按时间线展开每一轮（模型说了什么、调了什么）"
    )
    trace.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    trace.add_argument(
        "--price-in", type=float, default=0.0, help="输入 token 单价（每百万），用于估算成本"
    )
    trace.add_argument(
        "--price-out", type=float, default=0.0, help="输出 token 单价（每百万），用于估算成本"
    )
    return parser


def _resolve_root(raw: Optional[str]) -> Path:
    try:
        return repo_root(raw or ".")
    except GitError as e:
        raise SystemExit(f"不是 git 仓库或无法读取：{e}") from e


def _make_trace_writer(path: str):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = target.open("w", encoding="utf-8")

    def write(event: dict) -> None:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        handle.flush()

    return write, handle


def _write_transcript(result, path: Path, *, title: str) -> None:
    """把完整对话落成 Markdown：system / user / assistant / tool 一条不落

    没有它就只能看聚合数字，"模型当时看到了什么"无从查证。
    """
    lines = [
        f"# {title}",
        "",
        f"- stop_reason: `{result.stop_reason.value}`",
        f"- 轮次: {result.rounds} · 工具调用: {len(result.steps)} · "
        f"token: {result.usage.get('total_tokens', 0)}",
        "",
    ]
    for index, message in enumerate(result.messages, 1):
        role = message.get("role") or "?"
        lines += [f"## {index}. {role}", ""]
        content = message.get("content")
        if content:
            fence = "````" if "```" in str(content) else "```"
            lines += [f"{fence}text", str(content), fence]
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            lines.append(f"- 调用 `{function.get('name')}`：`{function.get('arguments')}`")
        if not content and not message.get("tool_calls"):
            lines.append("（空）")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _run_impact(args) -> int:
    root = _resolve_root(args.root)
    engine = args.engine

    if engine in ("agent", "hybrid"):
        from .core.llm import LLM

        try:
            llm = LLM()
        except ValueError as e:
            print(f"[hy] 缺少模型配置，自动降级为 static 引擎：{e}", file=sys.stderr)
            engine = "static"
        else:
            return asyncio.run(_run_agent_impact(args, root, llm, engine))

    from .tasks.impact import static_impact

    report = static_impact(root, args.base)
    _print_report(report, as_json=args.json)
    return 0


async def _run_agent_impact(args, root: Path, llm, engine: str) -> int:
    from .tasks.impact import agent_impact, hybrid_impact

    write, handle = (None, None)
    if args.trace:
        write, handle = _make_trace_writer(args.trace)

    try:
        runner = agent_impact if engine == "agent" else hybrid_impact
        result, report = await runner(
            llm, root, args.base, max_rounds=args.max_rounds, on_event=write
        )
    finally:
        if handle is not None:
            handle.close()

    if args.trace:
        print(f"[hy] 事件流已写入 {args.trace}", file=sys.stderr)
        transcript = Path(args.trace).with_suffix(".md")
        _write_transcript(
            result, transcript, title=f"hy impact · engine={engine} · base={args.base}"
        )
        print(f"[hy] 对话记录（完整 messages）已写入 {transcript}", file=sys.stderr)
    print(
        f"[hy] stop={result.stop_reason.value} rounds={result.rounds} "
        f"tools={len(result.steps)} tokens={result.usage.get('total_tokens', 0)}",
        file=sys.stderr,
    )
    _print_report(report, as_json=args.json)
    return 0 if report.affected or report.tests else 1


def _print_report(report, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(report.to_markdown())


def _run_trace(args) -> int:
    from .trace import format_timeline, load_events, summarize

    path = Path(args.path)
    if not path.exists():
        print(f"[hy] 找不到事件流文件：{path}", file=sys.stderr)
        return 2

    events = load_events(path)
    if not events:
        print(f"[hy] {path} 里没有可解析的事件", file=sys.stderr)
        return 2

    if args.events:
        print(format_timeline(events))
        return 0

    summary = summarize(events)
    if args.json:
        print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(summary.to_markdown(price_in=args.price_in, price_out=args.price_out))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "impact":
        return _run_impact(args)
    if args.command == "trace":
        return _run_trace(args)

    parser.error(f"未知命令 {args.command}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
