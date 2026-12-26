"""交互式标注器：把「读 diff + 想依赖」压缩成「扫一眼 + 回 y/n」

它只做减负，不做判断：
- 候选来自静态引擎（变更文件、依赖方、测试），只用来提醒你「仓库里还有这些文件」；
- 判定标准写死在 `docs/annotation.md`，脚本不替你决定；
- 每条都能 `s` 跳过、`+ path` 手动补静态引擎漏掉的文件（非 Python、文档）。

为什么必须先有规范再标注：10 条标注如果判定松紧不一，算出来的 recall 是噪声。

用法：
    uv run python evals/gen_tasks.py --count 10
    uv run python evals/annotate.py                 # 逐条标注
    uv run python evals/annotate.py --only-unlabelled --max 3
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "src"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from hy_agent.repo import PyIndex, git  # noqa: E402
from hy_agent.repo.workspace import Workspace  # noqa: E402
from hy_agent.tasks.impact import static_impact  # noqa: E402

DEFAULT_TASKS = ROOT / "evals" / "impact" / "tasks.json"
PREVIEW_LINES = 24

Ask = Callable[[str], str]
Show = Callable[..., None]


def load_payload(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        payload = {"tasks": payload}
    payload.setdefault("tasks", [])
    return payload


def save_payload(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def is_labelled(task: dict) -> bool:
    labels = task.get("labels") or {}
    return bool(labels.get("affected"))


def build_candidates(task: dict, root: Path) -> Tuple[List[str], List[str], List[str]]:
    """静态候选：直接改过的文件 / 依赖方 / 测试

    依赖方和测试只是「可能」，需要人判；直接改过的文件算无条件包含。
    """
    index = PyIndex(root)
    report = static_impact(root, task["base"], index=index)

    changed = list(dict.fromkeys(task.get("hint_changed") or report.changed))
    dependents = [p for p in report.affected if p not in changed]
    return changed, dependents, list(report.tests)


def diff_preview(root: Path, base: str, path: str, lines: int = PREVIEW_LINES) -> str:
    """单个文件的 diff 预览（过长就截断，标注不需要看全）"""
    try:
        text = git.diff_text(base, path=path, cwd=root, max_chars=4000)
    except git.GitError:
        return "（读不到 diff）"
    body = [line for line in text.splitlines() if line.startswith(("+", "-", "@@"))]
    return "\n".join(body[:lines]) or "（没有文本差异：可能是二进制或纯重命名）"


def import_evidence(root: Path, path: str, names=None, limit: int = 4) -> str:
    """为什么这个文件是候选：优先亮出与被改模块相关的 import 行"""
    try:
        content = (Workspace(root).resolve(path)).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    lines = [
        f"  {lineno}: {line.strip()}"
        for lineno, line in enumerate(content.splitlines(), start=1)
        if line.lstrip().startswith(("import ", "from "))
    ]
    if names:
        needles = [name for name in names if name]
        related = [line for line in lines if any(n in line for n in needles)]
        others = [line for line in lines if line not in related]
        lines = related + others
    return "\n".join(lines[:limit])


def test_names(root: Path, path: str, limit: int = 8) -> str:
    """测试文件里有哪些用例（让「该跑吗」变成可判断的问题）"""
    index = PyIndex(root)
    names = [s.name for s in index.symbols_of(path) if s.name.startswith("test")]
    if not names:
        return "  （没解析到 test_ 开头的用例）"
    return "\n".join(f"  - {name}" for name in names[:limit])


def _fence(text: str, lang: str = "text", indent: str = "") -> List[str]:
    """包一段代码块；内容自带 ``` 时用更长的围栏，避免格式被撑破"""
    fence = "````" if "```" in text else "```"
    body = "\n".join(indent + line for line in text.splitlines())
    return [f"{indent}{fence}{lang}", body, f"{indent}{fence}"]


def worksheet(task: dict, root: Path, number: int) -> str:
    """把一条任务摊成 Markdown：只给事实（diff + 候选），判定留给人

    交互式标注适合坐在终端里的场景；工作单适合"先读一遍再整体判断"，
    或者把标注交给另一个人时，让对方不用装环境也能看到全部依据。
    """
    changed, dependents, tests = build_candidates(task, root)
    # 改了测试文件本身时，静态引擎不会把它算进「建议测试」——这是它的盲点，
    # 工作单要主动提示，否则标注会漏（v0.1 首次跑 agent 时正是这条差异）
    changed_tests = [p for p in changed if Path(p).name.startswith("test_")]
    lines: List[str] = [
        f"## {number}. {task.get('name') or task['base']}",
        "",
        f"- 区间：`{task['base']}`",
        f"- 直接改过 {len(changed)} 个文件 · 依赖方候选 {len(dependents)} 个 · "
        f"测试候选 {len(tests)} 个（另有 {len(changed_tests)} 个测试文件就在 diff 里）",
        "",
        "### 一、diff 里直接改过的文件（按规范：无条件算 affected）",
    ]
    for path in changed:
        lines += ["", f"#### `{path}`", ""]
        lines += _fence(diff_preview(root, task["base"], path), "diff")

    if dependents:
        lines += [
            "",
            "### 二、静态候选：依赖方（逐个判断：导入失败？行为变？描述过期？）",
        ]
        for path in dependents:
            lines += ["", f"- `{path}`"]
            evidence = import_evidence(root, path)
            if evidence:
                lines += _fence(evidence, "text", indent="  ")

    if tests or changed_tests:
        lines += ["", "### 三、静态候选：测试（跑它能发现这次改动的错误吗）"]
        for path in changed_tests:
            lines += [
                "",
                f"- `{path}` ← **它本身就在 diff 里**（规范 §4：改了测试就得跑它，"
                "静态引擎不会把它列进候选）",
                test_names(root, path),
            ]
        for path in tests:
            lines += ["", f"- `{path}`", test_names(root, path)]

    lines += ["", "### 四、我的判定（一行一个路径，空格分隔；没有就留空）", "", "affected:", "", "tests:", ""]
    return "\n".join(lines)


def annotate_task(
    task: dict,
    root: Path,
    ask: Ask = input,
    show: Show = print,
) -> Optional[dict]:
    """标注一条任务；返回改好的 task，用户跳过时返回 None"""
    changed, dependents, tests = build_candidates(task, root)

    show("")
    show("=" * 72)
    show(f"任务：{task.get('name') or task['base']}")
    show(f"区间：{task['base']}")
    show("=" * 72)
    show(f"\n[无条件受影响] 直接改过的文件（{len(changed)}）")
    for path in changed:
        show(f"  · {path}")
        preview = diff_preview(root, task["base"], path)
        show("    " + preview.replace("\n", "\n    "))

    affected: List[str] = list(changed)
    changed_names = {
        Path(path).stem for path in changed if path.endswith(".py")
    } - {"__init__"}

    if dependents:
        show(f"\n[待判] 依赖方候选（{len(dependents)}）—— 判定标准见 docs/annotation.md")
        for path in dependents:
            show(f"\n  ? {path}")
            evidence = import_evidence(root, path, names=changed_names)
            if evidence:
                show(evidence)
            answer = ask("    算受影响吗？[y/n/a=其余全算/s=跳过这条] ").strip().lower()
            if answer == "s":
                return None
            if answer == "a":
                affected.extend(p for p in dependents if p not in affected)
                break
            if answer in ("y", "yes", ""):
                affected.append(path)

    selected_tests: List[str] = []
    if tests:
        show(f"\n[待判] 测试候选（{len(tests)}）")
        for path in tests:
            show(f"\n  ? {path}")
            show(test_names(root, path))
            answer = ask("    该跑它吗？[y/n/a=其余全跑] ").strip().lower()
            if answer == "a":
                selected_tests.extend(p for p in tests if p not in selected_tests)
                break
            if answer in ("y", "yes", ""):
                selected_tests.append(path)

    extra = ask("\n还要手动补哪些文件？空格分隔（非 Python / 文档 / 配置），回车结束：").strip()
    for path in extra.split():
        if path not in affected:
            affected.append(path)

    if not affected:
        show("  affected 为空——按规范这几乎总是漏标，本条不计入")
        return None

    task["labels"] = {"affected": affected, "tests": selected_tests}
    task["labelled_at"] = date.today().isoformat()
    task["annotator"] = "me"
    show(f"\n已记录：affected {len(affected)} 个，tests {len(selected_tests)} 个")
    return task


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="hy impact 评测集标注器")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--max", type=int, default=0, help="最多标几条（0=全部）")
    parser.add_argument("--only-unlabelled", action="store_true")
    parser.add_argument(
        "--worksheet", default=None, help="只生成 Markdown 工作单（给人工读），不进入交互"
    )
    args = parser.parse_args(argv)

    path = Path(args.tasks)
    if not path.exists():
        print(f"{path} 不存在。先跑 `uv run python evals/gen_tasks.py --count 10`。", file=sys.stderr)
        return 2

    payload = load_payload(path)
    root = Path(args.root).resolve()

    pending = [
        task
        for task in payload["tasks"]
        if not (args.only_unlabelled and is_labelled(task))
    ]
    if args.max:
        pending = pending[: args.max]
    if not pending:
        print("没有待标注的任务。", file=sys.stderr)
        return 0

    if args.worksheet:
        target = Path(args.worksheet)
        parts = [
            "# 标注工作单",
            "",
            f"> 待标 {len(pending)} 条 · 判定标准 `docs/annotation.md` · "
            "本文件只列事实（diff + 静态候选），判定由人完成",
            "",
            "怎么交卷：把每条的「四、我的判定」填好发回，"
            "或直接在对话里回「第 1 条 affected=... tests=...」，由人转录进 tasks.json。",
            "",
        ]
        for index, task in enumerate(pending, 1):
            parts += [worksheet(task, root, index)]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(parts) + "\n", encoding="utf-8")
        print(f"已写入 {target}（{len(pending)} 条待标注，含 diff 与候选）")
        return 0

    done = 0
    try:
        for task in pending:
            updated = annotate_task(task, root)
            if updated is not None:
                done += 1
                save_payload(path, payload)  # 每标一条就落盘，中断不丢
    except (KeyboardInterrupt, EOFError):
        print("\n已中断，已标注的条目已保存。", file=sys.stderr)

    total = len(payload["tasks"])
    labelled = sum(1 for task in payload["tasks"] if is_labelled(task))
    print(f"\n本次标注 {done} 条；总计 {labelled}/{total} 条已标注 → {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
