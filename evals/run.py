"""`hy impact` 评测：在人工标注的历史 commit 上跑分

为什么必须有人工标注：模型给自己打分永远接近满分。这张表的意义在于
「同一个 base，不同引擎的差异」——static 是基线，agent 是候选，
hybrid 是折中。差异大于噪声，才说明这个机制值得留。

用法：
    uv run python evals/run.py --engine static
    uv run python evals/run.py --engine agent --tasks evals/impact/tasks.json
    uv run python evals/run.py --engine hybrid --json --out evals/impact/results-hybrid.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "src"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from evals.metrics import aggregate, evaluate_task, format_table  # noqa: E402
from hy_agent.tasks.impact import (  # noqa: E402
    agent_impact,
    hybrid_impact,
    static_impact,
)

DEFAULT_TASKS = ROOT / "evals" / "impact" / "tasks.json"


def load_tasks(path: Path) -> List[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = payload.get("tasks", payload if isinstance(payload, list) else [])
    return [t for t in tasks if t.get("base")]


def run_static(task: dict, root: Path) -> dict:
    report = static_impact(root, task["base"])
    return {**report.to_dict(), "usage": {}, "rounds": 0, "steps": 0}


async def run_agent(task: dict, root: Path, engine: str) -> dict:
    from hy_agent.core.llm import LLM

    llm = LLM()
    runner = agent_impact if engine == "agent" else hybrid_impact
    result, report = await runner(llm, root, task["base"])
    return {
        **report.to_dict(),
        "usage": result.usage,
        "rounds": result.rounds,
        "steps": len(result.steps),
        "stop_reason": result.stop_reason.value,
    }


async def main_async(args) -> int:
    tasks = load_tasks(Path(args.tasks))
    if not tasks:
        print(
            f"{args.tasks} 里没有任务。先跑 `uv run python evals/gen_tasks.py --count 10` "
            "生成候选，然后人工补全 labels.affected / labels.tests。",
            file=sys.stderr,
        )
        return 2

    root = Path(args.root).resolve()
    if args.limit:
        tasks = tasks[: args.limit]

    rows: List[dict] = []
    for task in tasks:
        if args.engine == "static":
            report = run_static(task, root)
        else:
            report = await run_agent(task, root, args.engine)

        scored = evaluate_task(report, task.get("labels") or {})
        rows.append({"name": task.get("name") or task["base"], "score": scored, "report": report})
        labels = task.get("labels") or {}
        # labels 是 {"affected": [], "tests": []} 也truthy，得看里面有没有东西
        labelled = bool(labels.get("affected") or labels.get("tests"))
        mark = "" if labelled else "（未标注）"
        print(f"[{args.engine}] {task.get('name') or task['base']} {mark}", file=sys.stderr)

    labels_present = [r for r in rows if r["score"].get("files") or r["score"].get("tests")]
    summary = aggregate(labels_present)

    print(format_table(rows, args.engine))
    print()
    print("| 汇总 | 值 |")
    print("|---|---|")
    for key, value in summary.items():
        print(f"| {key} | {value} |")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps({"engine": args.engine, "summary": summary, "rows": rows},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n已写入 {out}", file=sys.stderr)

    if args.json:
        print(json.dumps({"engine": args.engine, "summary": summary, "rows": rows},
                         ensure_ascii=False, indent=2))
    return 0 if labels_present else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="hy impact 评测")
    parser.add_argument("--engine", default="static", choices=("static", "agent", "hybrid"))
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--root", default=str(ROOT), help="被测仓库根目录")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（0=全部）")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None, help="把结果写进 json 文件")
    args = parser.parse_args(argv)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
