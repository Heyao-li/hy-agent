"""Git 只读工具：diff / log / show / blame

为什么这些必须是独立工具而不是只给 bash：
模型对 git 的调用是高频动作，参数形状固定，做成工具能让 schema 自己说话，
省掉「模型拼错命令 → 读报错 → 重试」的往返（这正是 s08 要测的东西）。
"""
from __future__ import annotations

from typing import Any, Optional

from ...repo import git
from ...repo.workspace import Workspace
from ..base import Tool


class GitDiffTool(Tool):
    def __init__(self, workspace: Workspace, max_chars: int = 20000):
        super().__init__(
            name="git_diff",
            description="查看某次变更的 diff 原文，可按文件过滤。",
            parameters={
                "base": {
                    "type": "string",
                    "description": "对比基准，如 HEAD~1、main、某个 sha（默认 HEAD~1）",
                },
                "path": {"type": "string", "description": "只看这个文件（可选）"},
            },
        )
        self.workspace = workspace
        self.max_chars = max_chars

    async def execute(self, base: str = "HEAD~1", path: Optional[str] = None, **_: Any) -> str:
        try:
            return git.diff_text(
                base or "HEAD~1", path=path, cwd=self.workspace.root, max_chars=self.max_chars
            )
        except git.GitError as e:
            raise ValueError(f"git diff 失败: {e}") from e


class GitLogTool(Tool):
    def __init__(self, workspace: Workspace):
        super().__init__(
            name="git_log",
            description="查看最近提交（含日期与作者），可按文件过滤，用于理解「为什么这么写」。",
            parameters={
                "limit": {"type": "integer", "description": "条数（默认 10，最大 100）"},
                "path": {"type": "string", "description": "只看这个文件的历史（可选）"},
            },
        )
        self.workspace = workspace

    async def execute(self, limit: int = 10, path: Optional[str] = None, **_: Any) -> str:
        try:
            return git.log(limit=int(limit or 10), path=path, cwd=self.workspace.root)
        except git.GitError as e:
            raise ValueError(f"git log 失败: {e}") from e


class GitShowTool(Tool):
    def __init__(self, workspace: Workspace, max_chars: int = 20000):
        super().__init__(
            name="git_show",
            description="查看某个提交的完整内容（可按文件过滤），用于确认历史实现细节。",
            parameters={
                "rev": {"type": "string", "description": "提交 sha / 引用（默认 HEAD）"},
                "path": {"type": "string", "description": "只看这个文件（可选）"},
            },
        )
        self.workspace = workspace
        self.max_chars = max_chars

    async def execute(self, rev: str = "HEAD", path: Optional[str] = None, **_: Any) -> str:
        try:
            return git.show(rev or "HEAD", path=path, cwd=self.workspace.root, max_chars=self.max_chars)
        except git.GitError as e:
            raise ValueError(f"git show 失败: {e}") from e


class GitBlameTool(Tool):
    def __init__(self, workspace: Workspace):
        super().__init__(
            name="git_blame",
            description="逐行追溯某段代码的提交与作者，用于回答「这行为什么是这样」。",
            parameters={
                "path": {"type": "string", "description": "文件路径（仓库相对）", "required": True},
                "start": {"type": "integer", "description": "起始行（可选）"},
                "end": {"type": "integer", "description": "结束行（可选）"},
            },
        )
        self.workspace = workspace

    async def execute(
        self,
        path: str,
        start: Optional[int] = None,
        end: Optional[int] = None,
        **_: Any,
    ) -> str:
        try:
            return git.blame(
                path,
                start=int(start) if start else None,
                end=int(end) if end else None,
                cwd=self.workspace.root,
            )
        except git.GitError as e:
            raise ValueError(f"git blame 失败: {e}") from e


def build_git_tools(workspace: Workspace) -> list:
    return [
        GitDiffTool(workspace),
        GitLogTool(workspace),
        GitShowTool(workspace),
        GitBlameTool(workspace),
    ]
