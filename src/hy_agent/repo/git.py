"""Git 只读访问

全部走 `git` 命令行，不引入额外依赖，也不自己解析 .git 目录。
设计约束：
- 只读：只封装 rev-parse / diff / log / show / blame 一类命令；
- 不抛自然语言异常给模型：统一 `GitError`，由运行时回填给模型修正。
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple, Union

from .pyindex import PyIndex


class GitError(RuntimeError):
    """git 命令失败（非仓库、rev 不存在等）"""


def run_git(
    args: List[str],
    cwd: Optional[Union[str, Path]] = None,
    timeout: float = 30.0,
) -> str:
    """执行一条 git 命令，返回 stdout"""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as e:  # 没有 git 二进制
        raise GitError("找不到 git 可执行文件") from e
    except subprocess.TimeoutExpired as e:
        raise GitError(f"git {' '.join(args)} 超时(>{timeout:g}s)") from e

    if proc.returncode != 0:
        raise GitError((proc.stderr or proc.stdout).strip() or f"git {' '.join(args)} 失败")
    return proc.stdout


def repo_root(path: Union[str, Path] = ".") -> Path:
    """仓库根目录（绝对路径）"""
    return Path(run_git(["rev-parse", "--show-toplevel"], cwd=path).strip())


@dataclass
class ChangedFile:
    """一次 diff 里的单个文件"""

    path: str
    added: int = 0
    deleted: int = 0

    @property
    def churn(self) -> int:
        return self.added + self.deleted

    def to_dict(self) -> dict:
        return {"path": self.path, "added": self.added, "deleted": self.deleted}


def changed_files(
    base: str = "HEAD~1",
    cwd: Optional[Union[str, Path]] = None,
) -> List[ChangedFile]:
    """`base..工作区` 之间发生变化的文件

    使用 --no-renames：重命名会拆成「删除 + 新增」两条，
    对影响分析来说反而更直白（旧路径与被改的新路径都出现在结果里）。
    """
    out = run_git(["diff", "--numstat", "--no-renames", base], cwd=cwd)
    files: List[ChangedFile] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        files.append(
            ChangedFile(
                path=path,
                added=_to_int(added),
                deleted=_to_int(deleted),
            )
        )
    return files


def _to_int(value: str) -> int:
    """二进制文件在 numstat 里是 `-`，按 0 处理"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def changed_line_ranges(
    base: str = "HEAD~1",
    path: Optional[str] = None,
    cwd: Optional[Union[str, Path]] = None,
) -> List[Tuple[int, int]]:
    """新增/修改过的行区间（以新文件的行号为准）

    纯删除的 hunk 记成 (行号, 行号)，用来定位「被删掉的代码原本在哪」。
    """
    args = ["diff", "-U0", "--no-renames", base]
    if path:
        args += ["--", path]
    out = run_git(args, cwd=cwd)

    ranges: List[Tuple[int, int]] = []
    for line in out.splitlines():
        if not line.startswith("@@"):
            continue
        match = re.search(r"\+(\d+)(?:,(\d+))?", line)
        if not match:
            continue
        start = int(match.group(1))
        count = int(match.group(2) or 1)
        ranges.append((start, start + max(count, 1) - 1))
    return ranges


def changed_symbols(
    base: str,
    index: PyIndex,
    cwd: Optional[Union[str, Path]] = None,
) -> dict:
    """变更涉及到的符号：{文件相对路径: [qualname, ...]}

    做法：拿 diff 的新行区间去和 AST 里每个符号的行号区间求交。
    比"整文件都算受影响"精确，比"语义分析"便宜得多。

    注意：如果 base 是 `A..B` 区间，符号按 **B 那个版本的文件内容**解析，
    否则拿今天的工作区去对历史行号，会把函数名对错——评测集全是历史 commit，
    这一步不能省。
    """
    head = _range_head(base)
    result: dict = {}
    for item in changed_files(base, cwd=cwd):
        path = index.normalize(item.path)
        symbols = _symbols_at(head, path, index, cwd)
        if not symbols:
            continue
        hit: List[str] = []
        for start, end in changed_line_ranges(base, item.path, cwd=cwd):
            for symbol in symbols:
                if symbol.lineno <= end and start <= symbol.end_lineno:
                    if symbol.qualname not in hit:
                        hit.append(symbol.qualname)
        if hit:
            result[item.path] = hit
    return result


def _symbols_at(
    head: Optional[str],
    path: str,
    index: PyIndex,
    cwd: Optional[Union[str, Path]],
) -> List:
    """按 head 版本解析符号；没有 head（工作区对比）时退回当前索引"""
    if head:
        source = file_at(head, path, cwd=cwd)
        if source is None:
            return []
        from .pyindex import parse_symbols

        return parse_symbols(source, path)
    return index.symbols_of(path)


def _range_head(base: str) -> Optional[str]:
    """`A..B` -> B；单点 base 表示"和当前工作区比"，返回 None"""
    if ".." in base:
        head = base.split("..", 1)[1].strip()
        return head or None
    return None


def file_at(
    rev: str,
    path: str,
    cwd: Optional[Union[str, Path]] = None,
) -> Optional[str]:
    """某个版本中某个文件的内容（不存在返回 None）"""
    try:
        return run_git(["show", f"{rev}:{path}"], cwd=cwd)
    except GitError:
        return None


def files_at(rev: str, cwd: Optional[Union[str, Path]] = None) -> set:
    """某个版本里存在的全部文件（用于剔除"当时还不存在"的依赖方）"""
    out = run_git(["ls-tree", "-r", "--name-only", rev], cwd=cwd)
    return {line for line in out.splitlines() if line.strip()}



def diff_text(
    base: str = "HEAD~1",
    path: Optional[str] = None,
    cwd: Optional[Union[str, Path]] = None,
    max_chars: int = 20000,
) -> str:
    """diff 原文（带长度上限，超出部分明确标注）"""
    args = ["diff", "--no-renames", base]
    if path:
        args += ["--", path]
    out = run_git(args, cwd=cwd)
    mb = run_git(["diff", "--numstat", "--no-renames", base] + (["--", path] if path else []), cwd=cwd)
    files = len([l for l in mb.splitlines() if l.strip()])
    return _clip(out, max_chars, files=files)


def log(
    limit: int = 10,
    path: Optional[str] = None,
    cwd: Optional[Union[str, Path]] = None,
    max_chars: int = 8000,
) -> str:
    """最近提交（one-line + 日期），可按文件过滤"""
    args = ["log", f"-n{max(1, min(limit, 100))}", "--date=short", "--pretty=%h %ad %an %s"]
    if path:
        args += ["--", path]
    return _clip(run_git(args, cwd=cwd), max_chars)


def show(
    rev: str = "HEAD",
    path: Optional[str] = None,
    cwd: Optional[Union[str, Path]] = None,
    max_chars: int = 20000,
) -> str:
    """某个提交的内容，可按文件过滤"""
    args = ["show", rev]
    if path:
        args += ["--", path]
    return _clip(run_git(args, cwd=cwd), max_chars)


def blame(
    path: str,
    start: Optional[int] = None,
    end: Optional[int] = None,
    cwd: Optional[Union[str, Path]] = None,
    max_chars: int = 8000,
) -> str:
    """逐行责任追溯（定位「这行为什么这么写」的最短路径）"""
    if start and end:
        args = ["blame", "-L", f"{start},{end}", "--date=short", "--", path]
    else:
        args = ["blame", "--date=short", "--", path]
    return _clip(run_git(args, cwd=cwd), max_chars)


def _clip(text: str, max_chars: int, files: int = 0) -> str:
    """截断并说明省略了多少内容（模型据此决定是否缩小范围）"""
    if len(text) <= max_chars:
        return text
    head = text[:max_chars]
    scope = f"，共 {files} 个文件" if files else ""
    return (
        head
        + f"\n…[输出被截断{scope}：已显示前 {max_chars} 字符，"
        f"省略 {len(text) - max_chars} 字符。请指定单个 path 或缩小 rev 范围]"
    )
