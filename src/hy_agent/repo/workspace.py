"""工作区路径解析：所有工具的文件访问都必须经过它

目的只有一个：把「模型给的路径」限制在仓库内，禁止 `../../etc/passwd`
一类的越界读取。v0.1 是只读 agent，但越界读同样是信任边界问题。
"""
from __future__ import annotations

from pathlib import Path
from typing import Union


class PathEscapeError(ValueError):
    """请求的路径跑出了工作区"""


class Workspace:
    """仓库根目录 + 安全的路径解析"""

    def __init__(self, root: Union[str, Path]):
        self.root = Path(root).resolve()

    def resolve(self, path: Union[str, Path, None] = ".") -> Path:
        """把相对路径解析成绝对路径；越界直接报错"""
        raw = Path(path or ".")
        target = (self.root / raw).resolve() if not raw.is_absolute() else raw.resolve()

        if target != self.root and self.root not in target.parents:
            raise PathEscapeError(f"路径 {path} 超出工作区 {self.root}")
        return target

    def relative(self, path: Union[str, Path]) -> str:
        """转成仓库相对路径（用于报告与引用）"""
        try:
            return str(Path(path).resolve().relative_to(self.root))
        except ValueError:
            return str(path)

    def exists(self, path: Union[str, Path]) -> bool:
        try:
            return self.resolve(path).exists()
        except PathEscapeError:
            return False

    def __repr__(self) -> str:
        return f"Workspace(root={self.root})"
