"""pytest 全局配置与公共 fixture"""
import os
import sys
from pathlib import Path

# 必须在导入 hy_agent 之前设置：单测不写日志文件，避免在仓库/cwd 生成 logs/
os.environ["LOG_SAVE_FILE"] = "false"
os.environ.setdefault("LOG_LEVEL", "WARNING")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
# 开发期兜底：即使还没 uv sync（未 editable 安装）也能直接跑测试
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest  # noqa: E402

from hy_agent.tools.builtin.calcutor import CalculatorTool  # noqa: E402


@pytest.fixture
def calc_tool() -> CalculatorTool:
    return CalculatorTool()


@pytest.fixture
def repo_root() -> Path:
    return ROOT
