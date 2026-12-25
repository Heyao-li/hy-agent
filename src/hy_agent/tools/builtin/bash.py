"""受限 bash：coding agent 的逃生舱

为什么保留 bash：`git log -S`、`pytest --collect-only`、`wc -l`、`find` 这类
探索动作永远封不完，每漏一个就要改一次代码。给它一个口子，比不断加专用工具划算。

代价是它唯一能真正破坏工作区，所以这里做两层防护：
1. 工具内部先过 `ReadOnlyPolicy.check_bash`（即使运行时忘了挂策略也不会执行危险命令）；
2. 运行时再挂一次策略，拒绝记录进 trace，用于评测"误拦/漏拦"。
"""
from __future__ import annotations

import asyncio
from typing import Any, Optional

from ...repo.workspace import Workspace
from ...security.policy import ReadOnlyPolicy
from ..base import Tool


class BashTool(Tool):
    def __init__(self, workspace: Workspace, timeout: float = 30.0, max_chars: int = 8000):
        super().__init__(
            name="bash",
            description=(
                "执行一条只读 shell 命令（不能重定向、管道或串联）。"
                "适合 git 查询、统计行数、收集测试用例。写操作会被拒绝。"
            ),
            parameters={
                "cmd": {"type": "string", "description": "要执行的单条命令", "required": True},
                "timeout": {"type": "integer", "description": "超时秒数（默认 30，最大 120）"},
            },
        )
        self.workspace = workspace
        self.timeout = timeout
        self.max_chars = max_chars
        self.policy = ReadOnlyPolicy(root=workspace.root)

    async def execute(self, cmd: str, timeout: Optional[int] = None, **_: Any) -> str:
        command = (cmd or "").strip()
        decision = self.policy.check_bash(command)
        if not decision.allow:
            # 不抛异常：让模型看到"为什么被拒 + 应该怎么做"，才能自我修正
            return f"命令被拒绝执行：{decision.reason}"

        limit = min(float(timeout or self.timeout), 120.0)
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(self.workspace.root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=limit)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError(f"命令超时(>{limit:g}s)：{command}") from None

        out = (stdout or b"").decode("utf-8", errors="replace").strip()
        exit_code = proc.returncode
        text = f"$ {command}\nexit={exit_code}\n{out or '(无输出)'}"
        if len(text) <= self.max_chars:
            return text
        return (
            text[: self.max_chars]
            + f"\n…[输出被截断 {len(text) - self.max_chars} 字符，请加 -n 或缩小范围]"
        )
