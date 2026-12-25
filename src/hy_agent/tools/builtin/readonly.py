"""只读工具集：coding agent 的"读"能力

设计原则：
- 每个工具都能自己回答"我读的是仓库哪一部分"，输出带 `path:line`；
- 输出有上限，超限时明确告诉模型"还有多少没看到、怎么缩小范围"；
- 参数校验失败/路径越界一律抛异常，由运行时回填给模型修正（错误是输入，不是崩溃）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Iterable, List, Optional

from ...repo.pyindex import SKIP_DIRS, PyIndex
from ...repo.workspace import Workspace
from ..base import Tool

MAX_OUTPUT_CHARS = 20000


class _WorkspaceTool(Tool):
    """所有只读工具的共同底座：持有工作区、统一截断"""

    def __init__(self, workspace: Workspace, name: str, description: str, parameters: dict):
        super().__init__(name=name, description=description, parameters=parameters)
        self.workspace = workspace

    def _rel(self, path: Path) -> str:
        return self.workspace.relative(path)

    def _clip(self, text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
        if len(text) <= limit:
            return text
        return (
            text[:limit]
            + f"\n…[输出被截断：还有 {len(text) - limit} 字符未显示，请缩小范围后重试]"
        )


class ReadFileTool(_WorkspaceTool):
    """按行区间读文件（默认最多 400 行，避免一次吃掉整个上下文）"""

    def __init__(self, workspace: Workspace, max_lines: int = 400):
        super().__init__(
            workspace,
            name="read_file",
            description=(
                "读取仓库内某个文件的内容，返回带行号的文本。"
                "处理大文件时用 start/end 只读相关片段。"
            ),
            parameters={
                "path": {"type": "string", "description": "文件路径（仓库相对）", "required": True},
                "start": {"type": "integer", "description": "起始行（从 1 开始，默认 1）"},
                "end": {"type": "integer", "description": "结束行（含；默认到文件末尾）"},
            },
        )
        self.max_lines = max_lines

    async def execute(
        self, path: str, start: Optional[int] = None, end: Optional[int] = None, **_: Any
    ) -> str:
        target = self.workspace.resolve(path)
        if not target.is_file():
            raise ValueError(f"{path} 不是文件（可用 list_dir 查看目录结构）")

        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        first = max(1, int(start or 1))
        last = int(end) if end else len(lines)
        last = min(last, len(lines))
        if first > last:
            raise ValueError(f"行区间非法：start={first} > end={last}（文件共 {len(lines)} 行）")

        window = lines[first - 1 : last]
        clipped = False
        if len(window) > self.max_lines:
            window = window[: self.max_lines]
            clipped = True

        width = len(str(first + len(window) - 1))
        body = "\n".join(
            f"{first + i:>{width}}| {line}" for i, line in enumerate(window)
        )
        header = f"{self._rel(target)} 行 {first}-{first + len(window) - 1} / {len(lines)}"
        if clipped:
            body += (
                f"\n…[本次只显示 {self.max_lines} 行，还有 "
                f"{last - (first + self.max_lines - 1)} 行未显示]"
            )
        return self._clip(f"{header}\n{body}")


class ListDirTool(_WorkspaceTool):
    """列目录结构（跳过 .git / .venv / __pycache__ 等）"""

    def __init__(self, workspace: Workspace):
        super().__init__(
            workspace,
            name="list_dir",
            description="列出目录结构，用于建立仓库布局的整体印象。",
            parameters={
                "path": {"type": "string", "description": "目录路径（默认仓库根）"},
                "depth": {"type": "integer", "description": "递归深度（默认 1，最大 3）"},
            },
        )

    async def execute(self, path: str = ".", depth: int = 1, **_: Any) -> str:
        root = self.workspace.resolve(path)
        if not root.exists():
            raise ValueError(f"目录 {path} 不存在")
        if root.is_file():
            raise ValueError(f"{path} 是文件，不是目录（用 read_file 读取）")

        depth = max(1, min(int(depth or 1), 3))
        lines: List[str] = []

        def walk(node: Path, level: int) -> None:
            entries = sorted(
                (p for p in node.iterdir() if p.name not in SKIP_DIRS),
                key=lambda p: (p.is_file(), p.name),
            )
            for entry in entries:
                marker = "/" if entry.is_dir() else ""
                lines.append(f"{'  ' * (level - 1)}{entry.name}{marker}")
                if entry.is_dir() and level < depth:
                    walk(entry, level + 1)

        walk(root, 1)
        if not lines:
            return f"{self._rel(root)} 为空目录"
        header = f"{self._rel(root)}（depth={depth}，共 {len(lines)} 项）"
        return self._clip(f"{header}\n" + "\n".join(lines))


class GrepTool(_WorkspaceTool):
    """正则搜索（Python 实现，不依赖 rg，保证任何环境都能跑）"""

    def __init__(self, workspace: Workspace, max_results: int = 50):
        super().__init__(
            workspace,
            name="grep",
            description=(
                "在仓库内按正则搜索文本，返回 `文件:行号: 内容`。"
                "定位符号、找引用、找 TODO 都靠它。"
            ),
            parameters={
                "pattern": {"type": "string", "description": "Python 正则表达式", "required": True},
                "path": {"type": "string", "description": "搜索范围（文件或目录，默认仓库根）"},
                "glob": {"type": "string", "description": "文件名过滤，如 *.py 或 **/*.md"},
                "ignore_case": {"type": "boolean", "description": "是否忽略大小写"},
            },
        )
        self.max_results = max_results

    async def execute(
        self,
        pattern: str,
        path: str = ".",
        glob: str = "",
        ignore_case: bool = False,
        **_: Any,
    ) -> str:
        try:
            regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as e:
            raise ValueError(f"正则表达式非法: {e}") from e

        root = self.workspace.resolve(path)
        files = self._iter_files(root, glob)
        hits: List[str] = []
        truncated = False

        for file in files:
            try:
                content = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for lineno, line in enumerate(content.splitlines(), start=1):
                if not regex.search(line):
                    continue
                hits.append(f"{self._rel(file)}:{lineno}: {line.strip()[:300]}")
                if len(hits) >= self.max_results:
                    truncated = True
                    break
            if truncated:
                break

        if not hits:
            return f"未匹配到 {pattern!r}（搜索范围 {self._rel(root)}，glob={glob or '*'}）"
        header = f"匹配 {len(hits)}{'+' if truncated else ''} 条（pattern={pattern!r}）"
        body = "\n".join(hits)
        if truncated:
            body += (
                f"\n…[已达 {self.max_results} 条上限：请加 glob 限制文件类型，"
                "或用更精确的正则、指定 path]"
            )
        return self._clip(f"{header}\n{body}")

    def _iter_files(self, root: Path, glob: str) -> Iterable[Path]:
        if root.is_file():
            return [root]
        pattern = glob or "*.py"
        return (
            p
            for p in sorted(root.rglob(pattern))
            if p.is_file() and not any(part in SKIP_DIRS for part in p.parts)
        )


class RunTestsTool(_WorkspaceTool):
    """跑测试（v0.1 只支持 pytest；collect_only 用来验证"选中的测试存在"）"""

    def __init__(self, workspace: Workspace, default_timeout: float = 120.0):
        super().__init__(
            workspace,
            name="run_tests",
            description=(
                "用 pytest 运行测试，用于验证影响分析选出的测试是否通过。"
                "collect_only=true 时只收集用例不执行，用来确认路径有效。"
            ),
            parameters={
                "targets": {
                    "type": "array",
                    "description": "测试文件或节点 id 列表（仓库相对路径）",
                    "items": {"type": "string"},
                },
                "collect_only": {"type": "boolean", "description": "只收集用例，不执行"},
                "timeout": {"type": "integer", "description": "超时秒数（默认 120，最大 600）"},
            },
        )
        self.default_timeout = default_timeout

    async def execute(
        self,
        targets: Any = None,
        collect_only: bool = False,
        timeout: Optional[int] = None,
        **_: Any,
    ) -> str:
        import asyncio

        items = [targets] if isinstance(targets, str) else list(targets or [])
        args = [sys.executable, "-m", "pytest", "-q"]
        if collect_only:
            args.append("--collect-only")
        args.extend(items)

        limit = min(float(timeout or self.default_timeout), 600.0)
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(self.workspace.root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=limit)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError(f"pytest 超时(>{limit:g}s)：请缩小 targets 范围") from None

        exit_code = proc.returncode
        output = (stdout or b"").decode("utf-8", errors="replace").strip()
        return self._clip(f"pytest {' '.join(args[3:])} -> exit={exit_code}\n{output}")


class PyIndexTool(_WorkspaceTool):
    """静态索引查询：反向依赖 / 符号 / 建议测试

    这是"静态基线"暴露给 agent 的接口。agent 可以直接用它，
    也可以自己 grep 交叉验证——两种路径的价值差正好是评测要测的东西。
    """

    def __init__(self, workspace: Workspace, index: Optional[PyIndex] = None):
        super().__init__(
            workspace,
            name="py_index",
            description=(
                "查询 Python 静态索引：dependents=谁 import 了它，"
                "symbols=按名字找函数/类，tests=建议跑哪些测试。"
                "只对 Python 有效，跨语言请用 grep。"
            ),
            parameters={
                "query": {
                    "type": "string",
                    "description": "dependents | symbols | tests | stats",
                    "required": True,
                },
                "target": {
                    "type": "string",
                    "description": "文件路径或模块名（dependents/tests 必填）",
                },
                "limit": {"type": "integer", "description": "最多返回条数（默认 30）"},
            },
        )
        self._index = index
        self._indexed_at: Optional[float] = None

    @property
    def index(self) -> PyIndex:
        """索引按需构建；仓库改动后调用 refresh() 失效"""
        if self._index is None:
            self._index = PyIndex(self.workspace.root)
        return self._index

    def refresh(self) -> None:
        self._index = None

    async def execute(
        self, query: str, target: str = "", limit: int = 30, **_: Any
    ) -> str:
        query = (query or "").strip().lower()
        limit = max(1, min(int(limit or 30), 200))

        if query == "stats":
            return str(self.index.stats())
        if not target:
            raise ValueError(f"query={query} 需要 target（文件路径或模块名）")

        if query == "dependents":
            hits = self.index.dependents(target)
            if not hits:
                return f"{target} 没有被任何 Python 模块 import（可能是入口或被动态加载）"
            return self._clip(f"import 了 {target} 的模块 {len(hits)} 个:\n" + "\n".join(hits[:limit]))

        if query == "symbols":
            hits = self.index.search(target, limit=limit)
            if not hits:
                return f"没有名字匹配 {target!r} 的符号"
            return self._clip(
                "\n".join(
                    f"{s.path}:{s.lineno} {s.kind} {s.qualname}" for s in hits
                )
            )

        if query == "tests":
            hits = self.index.tests_for([target])
            if not hits:
                return f"静态索引没找到与 {target} 相关的测试（可能没有直接 import）"
            return self._clip(f"静态建议的测试 {len(hits)} 个:\n" + "\n".join(hits[:limit]))

        raise ValueError(f"未知 query={query!r}（可选 dependents / symbols / tests / stats）")


def build_readonly_tools(workspace: Workspace) -> List[Tool]:
    """v0.1 默认只读工具集（不含 bash，bash 单独装配）"""
    return [
        ReadFileTool(workspace),
        ListDirTool(workspace),
        GrepTool(workspace),
        RunTestsTool(workspace),
        PyIndexTool(workspace),
    ]
