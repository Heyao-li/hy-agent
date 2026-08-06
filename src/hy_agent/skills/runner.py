"""Skill script runner - 在受限环境下执行技能脚本"""
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


class ScriptError(Exception):
    """脚本执行相关错误"""


class SkillScriptRunner:
    """子进程方式执行技能 scripts/ 目录下的脚本

    安全约束：
    - 只能执行位于技能目录 scripts/ 下的文件（由调用方校验）
    - 使用系统 Python 解释器执行
    - 设置 cwd 为技能目录，限制脚本工作目录
    - 强制超时，超时后 kill 子进程
    - 参数通过 command line 传递（sys.argv），手动传入的 dict args 走 --k=v 形式
    """

    def __init__(self, timeout: int = 60):
        self.timeout = timeout

    @staticmethod
    def _build_argv(
        script_path: Path,
        positional: Optional[List[Any]] = None,
        kwargs: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        argv = [sys.executable, str(script_path)]
        for pos in positional or []:
            argv.append(str(pos))
        for key, value in (kwargs or {}).items():
            argv.append(f"--{key}={value}")
        return argv

    async def run(
        self,
        script_path: Path,
        positional: Optional[List[Any]] = None,
        kwargs: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        """执行脚本并返回结果

        Returns:
            {"success", "returncode", "stdout", "stderr"}
        """
        timeout = timeout or self.timeout
        cwd = str(script_path.parent)

        try:
            proc = await asyncio.create_subprocess_exec(
                *self._build_argv(script_path, positional, kwargs),
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except (OSError, ValueError) as e:
            return {
                "success": False,
                "returncode": None,
                "stdout": "",
                "stderr": f"无法启动脚本: {e}",
            }

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            try:
                await proc.communicate()
            except Exception:
                pass
            return {
                "success": False,
                "returncode": None,
                "stdout": "",
                "stderr": f"脚本执行超时（{timeout}s）被终止",
            }

        return {
            "success": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
        }

    async def run_with_args(
        self, script_path: Path, args: Optional[Dict[str, Any]] = None, timeout: Optional[int] = None
    ) -> Dict[str, Any]:
        """兼容 OpenAI function calling 的 args dict 形式

        args 支持:
          {"positional": [...], "k1": v1, "k2": v2}
        """
        args = args or {}
        positional = args.get("positional")
        if positional is not None and not isinstance(positional, list):
            positional = [positional]
        kwargs = {k: v for k, v in args.items() if k != "positional"}
        return await self.run(script_path, positional=positional, kwargs=kwargs, timeout=timeout)