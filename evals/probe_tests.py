"""回滚实测：哪些测试能发现这次改动（客观真值，不用人判断）

做法（不建分支、不改工作区，只在 /tmp 里开临时 worktree）：

1. 在临时 worktree 检出 commit B；
2. 只把 B 的**非测试文件**回退到 A（`B~1`）的版本，测试保持 B 的样子；
3. `PYTHONPATH` 指向这个 worktree 的 `src` 跑 pytest；
4. 挂掉的测试文件 = 「跑它能发现这次改动的错误」——这就是 `labels.tests` 的实测真值。

两个关键设计：

- **为什么不用 `git revert`**：后续提交常与 revert 冲突（同一行被改过多次）；
  直接 checkout 父版本不会冲突，语义也更清楚——只回滚实现，不回滚测试。
- **为什么测试留 B 的版本**：测试是随改动一起来的，回滚它就没法证明「它能发现错误」。
  改过的测试文件本身也算「该跑」（记在 `changed_tests` 里，与实测结果分开存）。

用法：
    uv run python evals/probe_tests.py --only-unlabelled
    uv run python evals/probe_tests.py --base '2f7fa1e~1..2f7fa1e' --keep   # 留着 worktree 排查
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TASKS = ROOT / "evals" / "impact" / "tasks.json"
PYTHON = sys.executable
FAILED_LINE = re.compile(r"^(?:FAILED|ERROR) (\S+)")
TEST_FILE = re.compile(r"^(?:.*/)?(?:test_[^/]*|[^/]*_test)\.py$")


# ---------------- git 辅助 ----------------


def git(args: List[str], cwd: Path, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} 失败")
    return proc.stdout


def split_base(base: str) -> Tuple[str, str]:
    """`A..B` → (A, B)；只给了 B 时用 B~1"""
    if ".." in base:
        left, right = base.split("..", 1)
        return left.strip(), (right.strip() or "HEAD")
    return f"{base}~1", base


def is_test_path(path: str) -> bool:
    """测试文件/测试基础设施：回滚时不动它们"""
    parts = Path(path).parts
    name = Path(path).name
    return (
        "tests" in parts
        or name.startswith("test_")
        or name == "conftest.py"
    )


def is_test_file(path: str) -> bool:
    """真正能"跑"的测试文件（`tests/e2e_mcp_server.py` 这类辅助脚本不算）"""
    return bool(TEST_FILE.match(path))


# ---------------- worktree ----------------


def add_worktree(root: Path, commit: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix=f"hy-probe-{commit[:8]}-", dir="/tmp/opencode"))
    shutil.rmtree(target)  # worktree add 要求目标目录不存在
    git(["worktree", "add", "--detach", str(target), commit], cwd=root)
    return target


def remove_worktree(root: Path, target: Path) -> None:
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(target)],
        cwd=root,
        capture_output=True,
        text=True,
    )
    shutil.rmtree(target, ignore_errors=True)


def rollback_implementation(root: Path, worktree: Path, base_a: str, base_b: str) -> List[str]:
    """把 worktree 里 commit 的非测试改动回退到父版本，返回被回退的文件"""
    out = git(["diff", "--name-status", "--no-renames", base_a, base_b], cwd=root)
    rolled: List[str] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        status, path = parts
        if is_test_path(path):
            continue
        rolled.append(path)
        target = worktree / path
        if status == "A":
            # commit 新增的文件：回滚就是删掉它
            target.unlink(missing_ok=True)
        else:
            # M / D：取父版本的副本（D 会把它恢复回来）
            subprocess.run(
                ["git", "checkout", base_a, "--", path],
                cwd=worktree,
                capture_output=True,
                text=True,
            )
    return rolled


def run_pytest(worktree: Path, extra_paths: List[str]) -> Dict[str, object]:
    """在 worktree 里跑测试，返回失败的测试文件"""
    targets: List[str] = []
    if (worktree / "tests").is_dir():
        targets.append("tests")
    targets += [p for p in extra_paths if (worktree / p).exists()]
    if not targets:
        return {"status": "no-tests", "failed": [], "tail": "该版本没有测试"}

    env = {
        **os.environ,
        "PYTHONPATH": str(worktree / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    # 有些版本的 settings 在 import 期就要求凭据；把本地 .env 带进 worktree（不提交）
    dotenv = ROOT / ".env"
    if dotenv.exists() and not (worktree / ".env").exists():
        shutil.copy2(dotenv, worktree / ".env")
    proc = subprocess.run(
        [
            PYTHON, "-m", "pytest", *targets,
            "-q", "--tb=no", "-p", "no:cacheprovider",
            "--continue-on-collection-errors",
            "-o", "asyncio_mode=auto", "-o", "addopts=",
        ],
        cwd=worktree,
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )

    output = proc.stdout + proc.stderr
    failed: List[str] = []
    for line in output.splitlines():
        match = FAILED_LINE.match(line.strip())
        if match:
            path = match.group(1).split("::", 1)[0]
            if path not in failed:
                failed.append(path)

    # 一条都没收集到 / pytest 自己崩了，都不能当成"全绿"；
    # 但收集错误本身也是证据（模块被回滚删掉 → 测试收集不到 = 这条测试发现了改动）
    if proc.returncode == 0 or failed:
        return {"status": "ok", "failed": failed, "tail": output.strip().splitlines()[-1]}
    return {"status": "error", "failed": failed, "tail": output[-600:]}


# ---------------- 单条任务 ----------------


def probe(base: str, root: Path, keep: bool = False) -> Dict[str, object]:
    base_a, base_b = split_base(base)
    worktree = add_worktree(root, base_b)
    try:
        rolled = rollback_implementation(root, worktree, base_a, base_b)
        changed_tests = [
            line.split("\t")[1]
            for line in git(
                ["diff", "--name-status", "--no-renames", base_a, base_b], cwd=root
            ).splitlines()
            if len(line.split("\t")) == 2 and is_test_file(line.split("\t")[1])
        ]
        outcome = run_pytest(worktree, changed_tests)
        outcome.update(
            {
                "base": base,
                "rolled_back": rolled,
                "changed_tests": changed_tests,
                "worktree": str(worktree) if keep else "",
            }
        )
        return outcome
    finally:
        if not keep:
            remove_worktree(root, worktree)


def merge_labels(task: dict, outcome: Dict[str, object]) -> None:
    """把实测结果写回任务：tests = 挂掉的 ∪ 本次改过的测试文件"""
    failed = list(outcome.get("failed") or [])
    changed_tests = list(outcome.get("changed_tests") or [])
    tests: List[str] = []
    for path in [*failed, *changed_tests]:
        if path not in tests:
            tests.append(path)

    task["labels_probe"] = {
        "status": outcome.get("status"),
        "failed": failed,
        "changed_tests": changed_tests,
        "rolled_back": outcome.get("rolled_back") or [],
        "at": date.today().isoformat(),
        "note": outcome.get("tail"),
    }
    labels = task.setdefault("labels", {})
    labels.setdefault("affected", None)
    labels["tests"] = tests
    task["tests_source"] = "revert-probe"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="回滚实测：算出 labels.tests 的客观真值")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--base", default=None, help="只测这一条（A..B 或单个 commit）")
    parser.add_argument("--only-unlabelled", action="store_true", help="只测还没实测过的任务")
    parser.add_argument("--max", type=int, default=0)
    parser.add_argument("--keep", action="store_true", help="保留 worktree 便于排查")
    args = parser.parse_args(argv)

    path = Path(args.tasks)
    payload = json.loads(path.read_text(encoding="utf-8"))
    root = Path(args.root).resolve()

    tasks = list(payload.get("tasks") or [])
    if args.base:
        tasks = [t for t in tasks if t.get("base") == args.base] or [
            {"base": args.base, "name": args.base}
        ]
    elif args.only_unlabelled:
        tasks = [t for t in tasks if not t.get("labels_probe")]
    if args.max:
        tasks = tasks[: args.max]
    if not tasks:
        print("没有要实测的任务。", file=sys.stderr)
        return 0

    for task in tasks:
        print(f"[probe] {task.get('base')}", file=sys.stderr)
        try:
            outcome = probe(task["base"], root, keep=args.keep)
        except Exception as exc:  # 单条失败不该中断整批
            print(f"  失败：{exc}", file=sys.stderr)
            continue
        merge_labels(task, outcome)
        print(
            f"  {outcome.get('status')} · 回滚 {len(outcome.get('rolled_back') or [])} 个文件 · "
            f"挂掉 {len(outcome.get('failed') or [])} 个测试文件",
            file=sys.stderr,
        )
        for name in outcome.get("failed") or []:
            print(f"    FAILED {name}", file=sys.stderr)

    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写回 {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
