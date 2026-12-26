"""从 git 历史生成评测候选任务（标注仍需人工完成）

这个脚本只做重复劳动：挑 commit、算出变更文件、给出 base 区间。
`labels` 留空是**故意的**——评测集必须由人定，否则等于模型给自己打分。

用法：
    uv run python evals/gen_tasks.py --count 10
    uv run python evals/gen_tasks.py --count 10 --force   # 覆盖已有文件
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "evals" / "impact" / "tasks.json"

# 太小的改动没有分析价值，太大的改动人工标注成本过高
# 上限放到 25：本仓库历史浅（9 个非 merge commit），严格卡 15 会让评测集只剩 4 条
MIN_FILES = 1
MAX_FILES = 25


def git(args: List[str]) -> str:
    proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(proc.stderr.strip() or f"git {' '.join(args)} 失败")
    return proc.stdout


def recent_commits(count: int) -> List[tuple]:
    out = git(["log", "--no-merges", f"-n{count * 4}", "--pretty=%h%x09%ad%x09%s", "--date=short"])
    commits = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            commits.append(tuple(parts))
    return commits


def changed_in_commit(sha: str) -> List[dict]:
    out = git(["diff", "--numstat", "--no-renames", f"{sha}~1..{sha}"])
    files = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        files.append({"path": path, "added": added, "deleted": deleted})
    return files


def build_task(sha: str, date: str, subject: str, files: List[dict]) -> dict:
    return {
        "name": f"{sha} {subject}",
        "base": f"{sha}~1..{sha}",
        "hint_changed": [f["path"] for f in files],
        # None = 未标注；[] = 已标注为「没有」。两者不能混
        "labels": {"affected": None, "tests": None},
        "note": (
            "人工标注：按 docs/annotation.md 判定 affected / tests，"
            "用 `uv run python evals/annotate.py` 逐条标（hint_changed 只是 diff 里直接改过的文件，"
            "不等于受影响集合）。"
        ),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 hy impact 评测候选任务")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--force", action="store_true", help="覆盖已存在的任务文件")
    parser.add_argument(
        "--append",
        action="store_true",
        help="在已有任务文件后追加（保留已标注的条目，按 base 去重）",
    )
    args = parser.parse_args(argv)

    out = Path(args.out)
    if out.exists() and not (args.force or args.append):
        print(f"{out} 已存在。加 --force 覆盖、--append 追加，或直接手工编辑。", file=sys.stderr)
        return 2

    tasks = []
    if args.append and out.exists():
        try:
            existing = json.loads(out.read_text(encoding="utf-8"))
            tasks = [t for t in (existing.get("tasks") or []) if isinstance(t, dict)]
        except (OSError, json.JSONDecodeError):
            tasks = []
    seen = {t.get("base") for t in tasks}

    for sha, date, subject in recent_commits(args.count + len(seen)):
        base = f"{sha}~1..{sha}"
        if base in seen:
            continue
        try:
            files = changed_in_commit(sha)
        except SystemExit:
            # 根提交没有父版本，凑不出 `A..B` 区间，直接跳过
            continue
        if not (MIN_FILES <= len(files) <= MAX_FILES):
            continue
        tasks.append(build_task(sha, date, subject, files))
        seen.add(base)
        if len(tasks) >= args.count:
            break

    payload = {
        "note": "评测集：base 用 `A..B` 形式的 git range；labels 必须人工标注后才计入分数。",
        "tasks": tasks,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {out}，共 {len(tasks)} 条待标注任务")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
