"""仓库分析层：git 读取、Python 静态索引、工作区路径约束

这一层是 `hy impact` 的"判"的部分：不调用模型，纯确定性计算。
它的输出既可以直接给用户，也可以作为 agent 版评测的基线。
"""
from .git import (
    ChangedFile,
    GitError,
    blame,
    changed_files,
    changed_line_ranges,
    changed_symbols,
    diff_text,
    file_at,
    files_at,
    log,
    repo_root,
    run_git,
    show,
)
from .pyindex import ModuleInfo, PyIndex, Symbol, parse_symbols
from .workspace import PathEscapeError, Workspace

__all__ = [
    "ChangedFile",
    "GitError",
    "blame",
    "changed_files",
    "changed_line_ranges",
    "changed_symbols",
    "diff_text",
    "file_at",
    "files_at",
    "log",
    "repo_root",
    "run_git",
    "show",
    "ModuleInfo",
    "PyIndex",
    "Symbol",
    "parse_symbols",
    "PathEscapeError",
    "Workspace",
]
