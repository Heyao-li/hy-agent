"""配置与打包相关回归用例

对应历史问题：
- 缺失 .env 时 import hy_agent 直接抛 ValidationError（配置在模块级实例化）
- 项目未安装，只有 sys.path hack 才能导入
"""
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def _clean_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLM_")}
    # 防止仓库内 .env 兜底注入
    env["PYTHONPATH"] = str(SRC)
    env["LOG_SAVE_FILE"] = "false"
    return env


def test_import_package_without_credentials(tmp_path):
    code = (
        "import hy_agent\n"
        "from hy_agent import SimpleAgent, Context, LLM\n"
        "print('IMPORT_OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,  # 远离仓库根目录，读不到 .env
        env=_clean_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "IMPORT_OK" in proc.stdout


def test_llm_requires_credentials(tmp_path):
    code = (
        "from hy_agent import LLM\n"
        "try:\n"
        "    LLM()\n"
        "except ValueError as e:\n"
        "    print('VALUE_ERROR', e)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=_clean_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "VALUE_ERROR" in proc.stdout


def test_lazy_settings_read_env(monkeypatch):
    from hy_agent.config.llm_settings import LLMSettings

    settings = LLMSettings(_env_file=None)
    assert settings.API_KEY == ""
    assert settings.TIMEOUT == 60

    monkeypatch.setenv("LLM_MODEL_NAME", "demo-model")
    monkeypatch.setenv("LLM_TIMEOUT", "5")
    settings = LLMSettings(_env_file=None)
    assert settings.MODEL_NAME == "demo-model"
    assert settings.TIMEOUT == 5
