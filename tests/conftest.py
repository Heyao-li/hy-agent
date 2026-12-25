"""pytest 全局配置与公共 fixture"""
import os
import subprocess
import sys
from pathlib import Path

# 必须在导入 hy_agent 之前设置：单测不写日志文件，避免在仓库/cwd 生成 logs/
os.environ["LOG_SAVE_FILE"] = "false"
os.environ.setdefault("LOG_LEVEL", "WARNING")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
# 开发期兜底：即使还没 uv sync（未 editable 安装）也能直接跑测试
for candidate in (SRC, ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import pytest  # noqa: E402

from hy_agent.tools.builtin.calcutor import CalculatorTool  # noqa: E402


@pytest.fixture
def calc_tool() -> CalculatorTool:
    return CalculatorTool()


@pytest.fixture
def repo_root() -> Path:
    return ROOT


class GitRepo:
    """临时 git 仓库构造器：让「变更 → 影响分析」的测试不依赖本仓库历史"""

    def __init__(self, root: Path):
        self.root = root

    def run(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, text=True
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} 失败")
        return proc.stdout

    def write(self, rel: str, content: str) -> Path:
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def commit(self, message: str = "commit") -> str:
        self.run("add", "-A")
        self.run("commit", "-q", "-m", message)
        return self.run("rev-parse", "HEAD").strip()


@pytest.fixture
def git_repo(tmp_path) -> GitRepo:
    repo = GitRepo(tmp_path)
    repo.run("init", "-q")
    repo.run("config", "user.email", "test@example.com")
    repo.run("config", "user.name", "tester")
    repo.run("config", "commit.gpgsign", "false")
    return repo
