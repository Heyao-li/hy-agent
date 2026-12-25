"""工具权限策略（v0.1 的最小版本）

为什么 v0.1 就要有它：`bash` 是 coding agent 不可省略的逃生舱，
但它也是唯一能真正破坏工作区的工具。没有策略层，就不敢把 bash 交给模型。

当前只实现「只读」一档：读文件、查 git、跑测试可以；写文件、改配置、联网
一律拒绝。拒绝原因会作为工具结果回填给模型，让它换只读方式重试——这比
直接抛异常有用得多。
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# 只读工具白名单：v0.1 允许模型调用的一切
READ_ONLY_TOOLS = {
    "read_file",
    "list_dir",
    "grep",
    "git_diff",
    "git_log",
    "git_show",
    "git_blame",
    "py_index",
    "run_tests",
    "bash",
}

# 明确拒绝的写操作（命中时给出更有用的提示，而不是笼统的"未知工具"）
WRITE_HINTS = {
    "write_file": "v0.1 只读，写文件属于 v0.5",
    "edit_file": "v0.1 只读，改代码属于 v0.5",
    "apply_patch": "v0.1 只读，打补丁属于 v0.5",
}

# 允许在 bash 里出现的可执行文件（第一个 token）
BASH_ALLOWED = {
    "git", "ls", "cat", "head", "tail", "wc", "grep", "rg", "find",
    "file", "du", "sort", "uniq", "cut", "dirname", "basename", "realpath",
    "python", "python3", "pytest", "uv", "pip", "which", "tree", "pwd", "echo",
}

# 所有能写文件或串联命令的 shell 语法，一律拒绝
SHELL_METACHARS = (">", ">>", "|", ";", "&&", "||", "$(", "`", "<", "&")

# git 里只读的子命令；其余（config/add/commit/push/checkout...）全部拒绝
GIT_READ_ONLY = {
    "log", "diff", "show", "blame", "status", "ls-files", "ls-tree",
    "rev-parse", "describe", "shortlog", "show-ref", "cat-file", "grep",
    "reflog", "help", "version",
}


@dataclass
class Decision:
    """一次权限判定的结果"""

    allow: bool
    reason: str = ""

    def to_dict(self) -> dict:
        return {"allow": self.allow, "reason": self.reason}


class AllowAll:
    """不做任何限制（离线单测、受信脚本用）"""

    def check(self, tool_name: str, arguments: Optional[dict] = None) -> Decision:
        return Decision(True)


class ReadOnlyPolicy:
    """v0.1 只读策略

    - 工具级：只允许 READ_ONLY_TOOLS
    - 参数级：bash / run_tests 的命令要过白名单与元字符检查
    """

    def __init__(self, root: Optional[Path] = None, allow_unknown: bool = False):
        self.root = Path(root).resolve() if root else None
        self.allow_unknown = allow_unknown

    def check(self, tool_name: str, arguments: Optional[dict] = None) -> Decision:
        args = arguments or {}

        if tool_name in WRITE_HINTS:
            return Decision(False, f"{tool_name} 被拒绝：{WRITE_HINTS[tool_name]}")
        if tool_name not in READ_ONLY_TOOLS:
            if self.allow_unknown:
                return Decision(True)
            return Decision(False, f"未知工具 {tool_name}：v0.1 只开放只读工具")

        if tool_name == "bash":
            return self.check_bash(str(args.get("cmd") or args.get("command") or ""))
        if tool_name == "run_tests":
            return self.check_tests(args.get("targets") or args.get("target") or "")
        return Decision(True)

    # ---------------- 命令级检查 ----------------

    def check_bash(self, command: str) -> Decision:
        command = (command or "").strip()
        if not command:
            return Decision(False, "命令为空")

        for meta in SHELL_METACHARS:
            if meta in command:
                return Decision(
                    False,
                    f"命令包含 shell 元字符 {meta!r}：v0.1 只允许单条只读命令，"
                    "请拆成多次调用（不能重定向、不能管道、不能串联）",
                )

        try:
            argv = shlex.split(command)
        except ValueError as e:
            return Decision(False, f"命令无法解析: {e}")
        if not argv:
            return Decision(False, "命令为空")

        program = Path(argv[0]).name
        if program not in BASH_ALLOWED:
            return Decision(
                False,
                f"命令 {program} 不在只读白名单内（允许：git/ls/grep/cat/head/tail/wc/"
                "find/sort/python/pytest/uv 等），请改用专用工具",
            )

        if program == "git":
            return self._check_git(argv[1:])
        if program in ("python", "python3", "uv", "pytest", "pip"):
            return self._check_python(argv)
        if program == "find":
            for arg in argv[1:]:
                if arg in ("-delete", "-exec", "-execdir", "-ok"):
                    return Decision(False, f"find {arg} 会修改文件，v0.1 不允许")
        return self._check_args(argv[1:])

    def _check_git(self, rest) -> Decision:
        if not rest:
            return Decision(False, "git 后面要跟子命令，例如 git log --oneline -5")
        sub = rest[0]
        if sub not in GIT_READ_ONLY:
            return Decision(
                False,
                f"git {sub} 不是只读子命令（允许：{', '.join(sorted(GIT_READ_ONLY))}）",
            )
        return self._check_args(rest[1:])

    def _check_python(self, argv) -> Decision:
        joined = " ".join(argv[1:])
        # 只允许"跑测试 / 看版本 / 查模块"这类不落地写入的用法
        allowed = (
            "-m pytest" in joined
            or "-m pip show" in joined
            or "--version" in joined
            or "-V" in argv[1:]
        )
        if not allowed:
            return Decision(
                False,
                "python/uv 只允许 `-m pytest`、`pip show`、`--version`，"
                "其他用法请走 run_tests 工具",
            )
        return self._check_args(argv[1:])

    def _check_args(self, args) -> Decision:
        """拒绝绝对路径越界、拒绝 -o / --output 一类写文件参数"""
        for arg in args:
            if arg in ("-o", "--output", "--out", "-O"):
                return Decision(False, f"参数 {arg} 会写文件，v0.1 不允许")
            if arg.startswith("/") and self.root is not None:
                target = Path(arg).resolve()
                if target != self.root and self.root not in target.parents:
                    return Decision(False, f"路径 {arg} 超出工作区 {self.root}")
        return Decision(True)

    def check_tests(self, targets) -> Decision:
        """run_tests 只接受仓库内的相对路径 / 节点 id"""
        if isinstance(targets, str):
            items = [targets] if targets else []
        else:
            items = [str(t) for t in (targets or [])]

        for item in items:
            if item.startswith("/") or ".." in Path(item).parts:
                return Decision(False, f"测试目标 {item} 必须位于工作区内")
            for meta in SHELL_METACHARS:
                if meta in item:
                    return Decision(False, f"测试目标 {item} 包含非法字符 {meta!r}")
        return Decision(True)
