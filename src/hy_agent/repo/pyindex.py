"""Python 静态索引：模块 / 符号 / 反向依赖

只用标准库 `ast`，不做类型推断、不做跨语言。
定位很清楚：**它是最便宜的基线**，用来和「agent + 工具」的效果做对照；
agent 版能超过它，说明工具调用带来了静态分析之外的价值。
"""
from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Union

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "build", "dist", ".tox", ".idea", ".vscode",
}


@dataclass(frozen=True)
class Symbol:
    """一个可定位的代码符号（函数 / 类 / 方法）"""

    name: str
    qualname: str
    kind: str          # function | class | method
    path: str          # 仓库相对路径
    lineno: int
    end_lineno: int

    def to_dict(self) -> dict:
        return {
            "qualname": self.qualname,
            "kind": self.kind,
            "path": self.path,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
        }


@dataclass
class ModuleInfo:
    """单个 .py 文件的解析结果"""

    path: str                       # 仓库相对路径
    module: str                     # 点分模块名（无法推断时为空串）
    imports: List[str] = field(default_factory=list)
    symbols: List[Symbol] = field(default_factory=list)
    is_test: bool = False
    error: Optional[str] = None     # 语法错误等，不中断整次索引


class PyIndex:
    """仓库级 Python 索引（惰性构建，构建一次复用）"""

    def __init__(self, root: Union[str, Path], skip_dirs: Optional[Set[str]] = None):
        self.root = Path(root).resolve()
        self.skip_dirs = set(skip_dirs or SKIP_DIRS)
        self._modules: Optional[Dict[str, ModuleInfo]] = None

    # ---------------- 构建 ----------------

    @property
    def modules(self) -> Dict[str, ModuleInfo]:
        if self._modules is None:
            self._modules = self._scan()
        return self._modules

    def _scan(self) -> Dict[str, ModuleInfo]:
        found: Dict[str, ModuleInfo] = {}
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in self.skip_dirs]
            for filename in filenames:
                if not filename.endswith(".py"):
                    continue
                full = Path(dirpath) / filename
                rel = str(full.relative_to(self.root))
                found[rel] = self._parse(full, rel)
        return found

    def _parse(self, full: Path, rel: str) -> ModuleInfo:
        info = ModuleInfo(path=rel, module=self._module_name(rel), is_test=_is_test_path(rel))
        try:
            source = full.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source)
        except (OSError, SyntaxError) as e:
            info.error = f"{type(e).__name__}: {e}"
            return info

        info.imports = _collect_imports(tree, info.module)
        info.symbols = _collect_symbols(tree, rel)
        return info

    def _module_name(self, rel: str) -> str:
        """由路径推断点分模块名

        兼容 `src/` 布局：`src/hy_agent/core/llm.py` -> `hy_agent.core.llm`。
        推断不出来（比如脚本目录下的单文件）就返回空串。
        """
        parts = list(Path(rel).with_suffix("").parts)
        if parts and parts[0] in ("src", "lib"):
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)

    # ---------------- 查询 ----------------

    def normalize(self, path: Union[str, Path]) -> str:
        """统一成仓库相对路径（`./a/b.py`、绝对路径都能吃）"""
        raw = Path(path)
        full = raw if raw.is_absolute() else self.root / raw
        try:
            return str(full.resolve().relative_to(self.root))
        except ValueError:
            return str(raw)

    def symbols_of(self, path: Union[str, Path]) -> List[Symbol]:
        info = self.modules.get(self.normalize(path))
        return info.symbols if info else []

    def symbol_at(self, path: Union[str, Path], lineno: int) -> Optional[Symbol]:
        """某一行落在哪个符号里（取最内层）"""
        best: Optional[Symbol] = None
        for symbol in self.symbols_of(path):
            if symbol.lineno <= lineno <= symbol.end_lineno:
                if best is None or (symbol.end_lineno - symbol.lineno) < (
                    best.end_lineno - best.lineno
                ):
                    best = symbol
        return best

    def search(self, query: str, limit: int = 30) -> List[Symbol]:
        """按名字模糊搜索符号（大小写不敏感）"""
        needle = (query or "").strip().lower()
        if not needle:
            return []
        hits: List[Symbol] = []
        for info in self.modules.values():
            for symbol in info.symbols:
                if needle in symbol.qualname.lower():
                    hits.append(symbol)
                    if len(hits) >= limit:
                        return hits
        return hits

    def dependents(self, target: Union[str, Path]) -> List[str]:
        """谁 import 了 target（直接依赖，不含传递闭包）

        target 可以是相对路径，也可以是点分模块名（含包名）。
        判断偏宽松：导入祖先包或子模块都算命中，因为 Python 里两者都可能
        真实使用到目标符号——影响分析宁可多报，也不能漏报。
        """
        name = self._as_module(target)
        if not name:
            return []
        hits: List[str] = []
        for path, info in self.modules.items():
            if path == self.normalize(target):
                continue
            if any(_imports_target(dep, name) for dep in info.imports):
                hits.append(path)
        return sorted(hits)

    def tests_for(self, targets: Iterable[Union[str, Path]]) -> List[str]:
        """该跑哪些测试（静态基线版）

        两个来源：显式 import 了被测模块的测试文件，以及 `test_<模块名>.py`
        的命名约定。这是"最省事但会漏"的基线，正好用来和 agent 版对照。
        """
        selected: Set[str] = set()
        for target in targets:
            for dependent in self.dependents(target):
                if self.modules[dependent].is_test:
                    selected.add(dependent)
            stem = Path(self.normalize(target)).stem
            if stem and stem != "__init__":
                for path, info in self.modules.items():
                    if info.is_test and Path(path).stem == f"test_{stem}":
                        selected.add(path)
        return sorted(selected)

    def _as_module(self, target: Union[str, Path]) -> str:
        text = str(target)
        if text.endswith(".py"):
            info = self.modules.get(self.normalize(text))
            return info.module if info else ""
        return text

    # ---------------- 概览 ----------------

    def stats(self) -> dict:
        kinds: Dict[str, int] = {"function": 0, "class": 0, "method": 0}
        for info in self.modules.values():
            for symbol in info.symbols:
                kinds[symbol.kind] = kinds.get(symbol.kind, 0) + 1
        return {
            "files": len(self.modules),
            "errors": sum(1 for i in self.modules.values() if i.error),
            **kinds,
        }

    def __repr__(self) -> str:
        return f"PyIndex(root={self.root}, files={len(self.modules)})"


# ---------------- 解析细节 ----------------


def parse_symbols(source: str, rel: str = "") -> List[Symbol]:
    """从源码文本解析符号（不落盘、不依赖当前工作区）

    历史 commit 的符号定位必须用它：拿今天的工作区去对旧行号会把函数名对错。
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    return _collect_symbols(tree, rel)


def _is_test_path(rel: str) -> bool:
    parts = Path(rel).parts
    return any(part in ("tests", "test", "testing") for part in parts[:-1]) or (
        parts and parts[-1].startswith("test_")
    )


def _collect_imports(tree: ast.AST, module: str) -> List[str]:
    """收集 import 目标（尽量还原成绝对模块名）"""
    imports: List[str] = []
    package = module.rsplit(".", 1)[0] if module and "." in module else ""

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = _resolve_relative(package, node.level, base)
            if base:
                imports.append(base)
            for alias in node.names:
                if base and alias.name != "*":
                    imports.append(f"{base}.{alias.name}")
    return sorted(set(imports))


def _resolve_relative(package: str, level: int, module: str) -> str:
    """`from ..a.b import c` 的 level=2 -> 去掉 package 末尾一层"""
    parts = package.split(".") if package else []
    if level > 1:
        parts = parts[: -(level - 1)] if len(parts) >= level - 1 else []
    return ".".join([p for p in (*parts, module) if p])


def _imports_target(dep: str, target: str) -> bool:
    """dep 是否覆盖 target（祖先包或子模块都算）"""
    return dep == target or dep.startswith(target + ".") or target.startswith(dep + ".")


def _collect_symbols(tree: ast.AST, rel: str) -> List[Symbol]:
    """收集函数 / 类 / 方法，qualname 用点号串起来"""
    symbols: List[Symbol] = []

    def visit(node: ast.AST, prefix: str, in_class: bool = False) -> None:
        for child in getattr(node, "body", []):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                symbols.append(
                    Symbol(
                        name=child.name,
                        qualname=qualname,
                        kind="method" if in_class else "function",
                        path=rel,
                        lineno=child.lineno,
                        end_lineno=getattr(child, "end_lineno", child.lineno),
                    )
                )
                # 函数里的嵌套函数仍是函数，不是方法
                visit(child, f"{qualname}.", in_class=False)
            elif isinstance(child, ast.ClassDef):
                qualname = f"{prefix}{child.name}"
                symbols.append(
                    Symbol(
                        name=child.name,
                        qualname=qualname,
                        kind="class",
                        path=rel,
                        lineno=child.lineno,
                        end_lineno=getattr(child, "end_lineno", child.lineno),
                    )
                )
                visit(child, f"{qualname}.", in_class=True)

    visit(tree, "")
    return symbols
