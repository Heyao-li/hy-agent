"""`affected` 初稿：只做机械部分，判断留给仓库主人

为什么 `affected` 不能像 `tests` 那样全自动：
- 「diff 里直接改的文件」是事实；
- 「失败测试覆盖到的源文件」是实测（和 tests 同源）；
- 但「哪些文档/入口需要同步更新」「传递依赖该不该算」是产品口径，只有人能给。

所以这里只把**事实**摆出来：每个候选文件为什么在候选里。人只需要做两件事：
删掉不认同的、补上机械规则看不见的（通常是"描述了被改行为但这次没改的文档"）。

用法：
    uv run python evals/draft_affected.py            # 写 docs/annotation/draft-affected.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "src"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

DEFAULT_TASKS = ROOT / "evals" / "impact" / "tasks.json"
DEFAULT_OUT = ROOT / "docs" / "annotation" / "draft-affected.md"


def source_imports(test_file: str, root: Path) -> List[str]:
    """失败测试文件导入了哪些源文件（只认仓库里真实存在的 .py）"""
    from hy_agent.repo.pyindex import PyIndex

    index = PyIndex(root)
    info = index.modules.get(test_file)
    if info is None:
        return []

    found: List[str] = []
    for name in info.imports:
        module = name.replace(".", "/")
        for suffix in (".py", "/__init__.py"):
            candidate = f"src/{module}{suffix}"
            if (root / candidate).exists() and candidate not in found:
                found.append(candidate)
    return found


def draft_task(task: dict, root: Path, number: int) -> str:
    labels = task.get("labels") or {}
    probe = task.get("labels_probe") or {}
    changed = list(task.get("hint_changed") or [])
    changed_set = set(changed)

    empirical: Dict[str, List[str]] = {}
    for test_file in probe.get("failed") or []:
        for src in source_imports(test_file, root):
            if src in changed_set:
                continue
            empirical.setdefault(src, []).append(test_file)

    lines = [
        f"## {number}. {task.get('name') or task['base']}",
        "",
        f"- 区间：`{task['base']}`",
        f"- 实测挂掉的测试：{', '.join(f'`{t}`' for t in probe.get('failed') or []) or '（无）'}",
        "",
        "### 候选（按规范：直接改过的无条件算；实测覆盖到的算；文档只算被改到的那篇）",
        "",
        "| 文件 | 依据 |",
        "|---|---|",
    ]
    for path in changed:
        kind = "文档" if Path(path).suffix in (".md", ".rst", ".txt") else "diff 直接改动"
        lines.append(f"| `{path}` | {kind} |")
    for path, tests in empirical.items():
        lines.append(f"| `{path}` | 被失败测试覆盖：{', '.join(f'`{t}`' for t in tests)} |")

    if not empirical:
        lines.append("| （无额外文件） | 实测没有暴露出「未改动但受影响」的源文件 |")

    lines += [
        "",
        "### 你要补的两类（机械规则看不见）",
        "",
        "1. **描述了被改行为、但这次没改的文档**（例如章节索引、README 的用法段）；",
        "2. **注册表/入口**（`__init__.py` 导出、CLI 注册、插件表），如果改了符号却没改它们。",
        "",
        f"### 现状：tests（实测） = {json.dumps(labels.get('tests'), ensure_ascii=False)}",
        "",
        "### 我的判定（删/补之后把 affected 填这里）",
        "",
        "affected:",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 affected 初稿（机械部分 + 待人工确认项）")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    tasks = [t for t in payload.get("tasks") or [] if t.get("labels_probe")]
    root = Path(args.root).resolve()

    parts = [
        "# affected 初稿（机械事实 + 待你确认）",
        "",
        f"> 生成自 `evals/draft_affected.py` · {len(tasks)} 条任务 · "
        "判定口径见 `docs/annotation.md`",
        "",
        "怎么用：每条只需两件事——**删掉不认同的候选**、**补上机械规则看不见的**（见每节末尾）。",
        "",
    ]
    for index, task in enumerate(tasks, 1):
        parts.append(draft_task(task, root, index))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"已写入 {out}（{len(tasks)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
